import functools
import math
import os
import signal
import sys
from dataclasses import dataclass
from enum import Enum
from typing import cast

from PyQt6.QtCore import *
from PyQt6.QtGui import *
from PyQt6.QtWidgets import *

from widgets.ImageViewerWidget import ImageViewerWidget
from utils import read_json_file, write_json_file, show_mbox
from widgets.TimelineWidget import DrawContext, MouseEventContext

signal.signal(signal.SIGINT, signal.SIG_DFL)

from ui.Ui_MainWindow import Ui_MainWindow

script_dir = os.path.dirname(os.path.realpath(__file__))

key_map = {
    Qt.Key.Key_0: 0,
    Qt.Key.Key_1: 1,
    Qt.Key.Key_2: 2,
    Qt.Key.Key_3: 3,
    Qt.Key.Key_4: 4,
    Qt.Key.Key_5: 5,
    Qt.Key.Key_6: 6,
    Qt.Key.Key_7: 7,
    Qt.Key.Key_8: 8,
    Qt.Key.Key_9: 9,
}


class ModeEnum(Enum):
    Browsing = "Browsing"
    AddingLabel = "AddingLabel"
    RemovingLabels = "RemovingLabels"


def iter_range(start: int, end: int):
    range_ends = [start, end]
    for num in range(min(*range_ends), max(*range_ends) + 1):
        yield num


@dataclass
class ImagesRange:
    start_image_index: int
    end_image_index: int

    @property
    def count(self):
        return self.end_image_index - self.start_image_index + 1


class LabelInstance:
    def __init__(self, num: int, label: str):
        self.num = num
        self.label = label

        self.color: QColor | None = None
        self.is_visible = True
        self.list_row: QTreeWidgetItem = None
        self.images_ranges: list[ImagesRange] = []

    def __str__(self):
        return f"<Label: {self.label}>"


@dataclass
class LabelsImagesRange:
    start_image_index: int
    end_image_index: int
    labels: list[LabelInstance]

    @property
    def count(self):
        return self.end_image_index - self.start_image_index + 1


class ImageInstance:
    def __init__(self, image_path: str):
        self.image_path = image_path

        self.basename = os.path.basename(self.image_path)

        self.labels: set[LabelInstance] = set()

        self.not_labelled_after = 0
        self.not_labelled_before = 0


class NonEditableDelegate(QStyledItemDelegate):
    def createEditor(self, _parent, _option, _index):
        return None


class MainWindow(QMainWindow, Ui_MainWindow):
    def __init__(self):
        super().__init__()
        self.setupUi(self)

        args = QApplication.instance().arguments()
        self.images_dir = args[1]

        self.labels = [LabelInstance(i, "") for i in range(10)]
        self.images = [ImageInstance(os.path.join(self.images_dir, x)) for x in sorted(os.listdir(self.images_dir))
                       if x.endswith((".png", ".webp", ".jpg", ".jpeg", ".bmp"))]
        self.current_image_index = 0
        self.total_images = len(self.images)
        self.labels_images_ranges: list[LabelsImagesRange] = []
        self._labelled_total = 0
        self._not_labelled_total = 0

        self.modified = False

        # status bar
        self.lb_image_info = QLabel("Status:", self)
        self.statusBar().addWidget(self.lb_image_info, True)

        self.pb_save.clicked.connect(self.save)

        self.timeline.draw_fn = self.timeline_draw
        self.timeline.mouse_fn = self.timeline_handle_mouse
        self.timeline.drag_fn = self.timeline_drag

        self.mode = ModeEnum.Browsing
        self.current_label: LabelInstance | None = None
        self.current_label_start_image = None

        self.load_from_mapping_file()

        self._setup_labels_list()
        self._setup_labels_ranges_list()

        self.update_ranges()
        self.update_ui()

        self.load_window_geometry()

        self.setFocus()

    def keyPressEvent(self, event: QKeyEvent):
        focused_widget = self.focusWidget()
        if isinstance(focused_widget, (QLineEdit, QTextEdit)):
            return

        if event.key() == Qt.Key.Key_Left:
            self.lb_current_image.setFocus()
            self.seek(-1, event.modifiers())

        elif event.key() == Qt.Key.Key_Right:
            self.lb_current_image.setFocus()
            self.seek(1, event.modifiers())

        elif event.key() == Qt.Key.Key_Escape:
            self.mode = ModeEnum.Browsing
            self.update_ui_full()

        elif event.key() == Qt.Key.Key_D:
            if self.mode == ModeEnum.Browsing:
                self.current_label_start_image = self.current_image_index
                self.mode = ModeEnum.RemovingLabels
                self.tv_labels.clearSelection()
                self.update_ui()
                self.update_labels_list()
            elif self.mode == ModeEnum.RemovingLabels:
                for num in iter_range(self.current_image_index, self.current_label_start_image):
                    self.images[num].labels.clear()
                self.mode = ModeEnum.Browsing
                self.mark_modified()
                self.update_ranges()
                self.update_ui_full()
            else:
                show_mbox(f"invalid mode: {self.mode.name}")

        elif event.key() in key_map:
            self.on_label_key_pressed(key_map[event.key()])
            self.update_ui_full()

    def on_label_key_pressed(self, label_num: int):
        max_label_num = len(self.labels) - 1
        if label_num > max_label_num:
            return

        label = [x for x in self.labels if x.num == label_num][0]

        if self.mode == ModeEnum.Browsing:
            self.current_label = label
            self.current_label_start_image = self.current_image_index

            self.mode = ModeEnum.AddingLabel
        elif self.mode == ModeEnum.AddingLabel:
            if label == self.current_label:
                self.mode = ModeEnum.Browsing

                for num in iter_range(self.current_image_index, self.current_label_start_image):
                    self.images[num].labels.add(self.current_label)

                self.update_ranges()
                self.mark_modified()
            else:
                self.statusbar.showMessage("Invalid label key pressed", 2000)
        elif self.mode == ModeEnum.RemovingLabels:
            self.mode = ModeEnum.Browsing

            for num in iter_range(self.current_image_index, self.current_label_start_image):
                self.images[num].labels.discard(label)

            self.update_ranges()
            self.mark_modified()
        else:
            show_mbox(f"invalid mode: {self.mode.name}")

        self.tv_labels.clearSelection()
        self.update_ui_full()

    # Navigation
    def goto(self, num: int, center_timeline: bool):
        num = min(len(self.images) - 1, max(0, num))

        self.current_image_index = num

        if center_timeline:
            r = self.current_image_index / (len(self.images) - 1)
            off_x = int(r * self.timeline.width() * self.timeline.scale) - self.timeline.width() / 2
            self.timeline.set_offset(-off_x)

        self.update_image()
        self.timeline.update()

    def seek(self, step: int, modifiers: Qt.KeyboardModifier | None = None):
        if modifiers is not None:
            if Qt.KeyboardModifier.ShiftModifier in modifiers:
                if Qt.KeyboardModifier.ControlModifier in modifiers and Qt.KeyboardModifier.AltModifier in modifiers:
                    step *= 100
                elif Qt.KeyboardModifier.ControlModifier in modifiers:
                    step *= 20
                else:
                    step *= 5

        self.goto(self.current_image_index + step, center_timeline=True)

    def wheelEvent(self, event: QWheelEvent):
        delta = event.angleDelta().y()
        if delta == 0:
            delta = event.angleDelta().x()

        if delta > 0:
            self.seek(1, event.modifiers())
        else:
            self.seek(-1, event.modifiers())

    # Labels list handling
    def _setup_labels_list(self):
        self.tv_labels.clear()

        for label_instance in self.sorted_labels():
            num, label = label_instance.num, label_instance.label

            item = QTreeWidgetItem(None, [str(num), label])
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsEditable)

            self.tv_labels.addTopLevelItem(item)

            label_instance.list_row = item
            item.setData(0, Qt.ItemDataRole.UserRole, label_instance)

            item.setTextAlignment(0, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight)

            widget = QWidget()
            layout = QHBoxLayout(widget)
            layout.setContentsMargins(0, 2, 0, 2)
            cb_visible = QCheckBox()
            cb_visible.setChecked(label_instance.is_visible)

            def on_check_state(label_instance_: LabelInstance, x):
                label_instance_.is_visible = x == Qt.CheckState.Checked
                self.update_ui()
                self.update_labels_ranges_list()

            cb_visible.checkStateChanged.connect(functools.partial(on_check_state, label_instance))
            layout.addWidget(cb_visible)
            layout.setAlignment(cb_visible, Qt.AlignmentFlag.AlignHCenter)
            self.tv_labels.setItemWidget(item, 2, widget)

        non_editable_delegate = NonEditableDelegate()
        self.tv_labels.setItemDelegateForColumn(0, non_editable_delegate)
        self.tv_labels.setItemDelegateForColumn(3, non_editable_delegate)

        self.tv_labels.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.tv_labels.customContextMenuRequested.connect(self.labels_list_open_context_menu)

        self.tv_labels.itemChanged.connect(self.labels_list_on_edit)

        self.update_labels_list()

    def update_labels_list(self):
        for label_instance in self.labels:
            label_instance.list_row.setText(3, str(sum(x.count for x in label_instance.images_ranges)))

            row_color = QBrush()
            if self.mode == ModeEnum.AddingLabel:
                if self.current_label == label_instance:
                    row_color = QColor(0, 255, 0)
            elif self.mode == ModeEnum.RemovingLabels:
                row_color = QColor(255, 0, 0)

            column_count = self.tv_labels.columnCount()
            for col in range(column_count):
                label_instance.list_row.setBackground(col, row_color)

                if col == column_count - 1:
                    label_instance.list_row.setBackground(col, label_instance.color or QColor())

        for col in range(self.tv_labels.columnCount()):
            self.tv_labels.resizeColumnToContents(col)

    def labels_list_open_context_menu(self, position: QPoint):
        if len(self.tv_labels.selectedItems()) == 0:
            return

        selected_label = cast(LabelInstance, self.tv_labels.selectedItems()[0].data(0, Qt.ItemDataRole.UserRole))

        action_to_fun = {}

        context_menu = QMenu(self)
        m = context_menu.addMenu("Swap with")
        for target_label in self.sorted_labels():
            action = m.addAction(f"({target_label.num}) {target_label.label}")

            def fn(target_label_):
                selected_label.num, target_label_.num = target_label_.num, selected_label.num
                self.mark_modified()
                self._setup_labels_list()

            action_to_fun[action] = functools.partial(fn, target_label)

        action = context_menu.addAction(f"Set color")

        def set_color():
            c = QColorDialog.getColor(initial=selected_label.color or QColor())
            if c != QColor():
                selected_label.color = c
                self.mark_modified()
                self._setup_labels_list()
                self.update_ui_full()

        action_to_fun[action] = functools.partial(set_color)

        action = context_menu.exec(self.tv_labels.viewport().mapToGlobal(position))
        if action is not None:
            action_to_fun[action]()

    def labels_list_on_edit(self, item, column):
        if column == 1:
            new_label = item.text(column)

            selected_label = cast(LabelInstance, item.data(0, Qt.ItemDataRole.UserRole))

            if new_label != selected_label.label:
                selected_label.label = new_label
                self.mark_modified()

    # Labels ranges list handling
    def _setup_labels_ranges_list(self):
        self.model = QStandardItemModel(0, 2)
        self.tv_labels_ranges.setModel(self.model)
        self.tv_labels_ranges.header().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.tv_labels_ranges.doubleClicked.connect(self.labels_ranges_on_double_click)
        self.tv_labels_ranges.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.tv_labels_ranges.customContextMenuRequested.connect(self.labels_ranges_list_open_context_menu)

    def labels_ranges_on_double_click(self, index: QModelIndex):
        row_data = self.model.item(index.row(), 0).data()
        start_image = row_data["start_image"]

        self.goto(start_image, center_timeline=True)

    def labels_ranges_list_open_context_menu(self, position: QPoint):
        index = self.tv_labels_ranges.indexAt(position)
        if not index.isValid():
            return

        row_data = self.model.item(index.row(), 0).data()
        start_image = row_data["start_image"]
        end_image = row_data["end_image"]
        label = row_data["label"]

        context_menu = QMenu(self)
        go_to_first_action = context_menu.addAction("Go to first")
        go_to_last_action = context_menu.addAction("Go to last")
        delete_action = context_menu.addAction("Delete")
        delete_to_start_action = context_menu.addAction("Delete from current to start")
        delete_to_end_action = context_menu.addAction("Delete from current to end")
        action = context_menu.exec(self.tv_labels_ranges.viewport().mapToGlobal(position))

        if action == go_to_first_action:
            self.goto(start_image, center_timeline=True)
        elif action == go_to_last_action:
            self.goto(end_image, center_timeline=True)
        elif action == delete_to_start_action:
            for idx in iter_range(self.current_image_index, end_image):
                self.images[idx].labels.remove(label)
            self.update_ranges()
            self.update_ui()
            self.mark_modified()
        elif action == delete_to_end_action:
            for idx in iter_range(start_image, self.current_image_index):
                self.images[idx].labels.remove(label)
            self.update_ranges()
            self.update_ui()
            self.mark_modified()
        elif action == delete_action:
            for idx in iter_range(start_image, end_image):
                self.images[idx].labels.remove(label)
            self.update_ranges()
            self.update_ui()
            self.mark_modified()

    def update_labels_ranges_list(self):
        visible_labels = {x for x in self.labels if x.is_visible}
        ranges_t = [(y.start_image_index, y.end_image_index, x) for x in visible_labels for y in x.images_ranges]

        self.model.clear()
        for (start_image, end_image, label) in sorted(ranges_t, key=lambda r: r[0]):
            item1 = QStandardItem(f"{start_image + 1}..{end_image + 1}")
            item1.setData({
                "start_image": start_image,
                "end_image": end_image,
                "label": label,
            })
            item2 = QStandardItem(label.label)
            self.model.appendRow([item1, item2])
        self.tv_labels_ranges.setColumnWidth(0, 100)

    # Timeline
    def timeline_draw(self, ctx: DrawContext):
        painter = ctx.painter

        part1_h = self.timeline.height() // 2 - 5

        part2_y = part1_h + 5
        part2_h = self.timeline.height() // 2 - 5

        painter.fillRect(QRect(0, 0, self.timeline.width(), part1_h), QColor(255, 255, 255))
        painter.fillRect(QRect(0, part2_y, self.timeline.width(), part2_h), QColor(255, 255, 255))

        # prepare colors
        auto_color = QColor.fromString("#b4b4b4")
        labels_colors = [auto_color.darker(120) for x in range(len(self.labels))]
        for label in self.labels:
            labels_colors[label.num] = label.color or labels_colors[label.num]

        # part1
        def highlight_range(start_image_index: int, end_image_index: int, color: QColor, sy: int, h: int):
            start_x = self._image_index_to_widget_x(start_image_index, self.timeline.width())
            end_x = self._image_index_to_widget_x(end_image_index, self.timeline.width())

            w = end_x - start_x

            painter.fillRect(QRect(ctx.to_timeline(start_x), sy, math.ceil(w * ctx.scale), h), color)

        for label_image_range in self.labels_images_ranges:
            labels_cnt = sum(1 for x in label_image_range.labels if x.is_visible)
            if labels_cnt == 0:
                continue
            rh = part1_h // labels_cnt

            idx = 0
            h_sum = 0
            for label in label_image_range.labels:
                if not label.is_visible:
                    continue

                highlight_range(label_image_range.start_image_index, label_image_range.end_image_index + 1,
                                color=labels_colors[label.num],
                                sy=h_sum,
                                h=rh if idx < len(label_image_range.labels) - 1 else part1_h - h_sum)
                idx += 1
                h_sum += rh

        if self.mode == ModeEnum.AddingLabel:
            selection_color = QColor.fromString("#b48d56")
            selection_color.setAlpha(160)
            highlight_range(self.current_label_start_image, self.current_image_index, selection_color, sy=0, h=part1_h)
        elif self.mode == ModeEnum.RemovingLabels:
            selection_color = QColor.fromString("#b43d24")
            selection_color.setAlpha(160)
            highlight_range(self.current_label_start_image, self.current_image_index, selection_color, sy=0, h=part1_h)

        x1 = self._image_index_to_widget_x(self.current_image_index + 0, self.timeline.width())
        x2 = self._image_index_to_widget_x(self.current_image_index + 1, self.timeline.width())
        c = QColor.fromString("#008c06")
        painter.setPen(QPen(c, 1))
        painter.fillRect(QRect(ctx.to_timeline(x1), 0, max(3, math.ceil(ctx.scaled(x2 - x1))), part1_h), c)

        # part2
        def highlight_range2(start_image_index: int, end_image_index: int, color: QColor, sy: int, h: int):
            start_x = self._image_index_to_widget_x(start_image_index, self.timeline.width())
            end_x = self._image_index_to_widget_x(end_image_index, self.timeline.width())

            w = end_x - start_x

            painter.fillRect(QRect(int(start_x), part2_y + sy, math.ceil(w), h), color)

        for label_image_range in self.labels_images_ranges:
            labels_cnt = sum(1 for x in label_image_range.labels if x.is_visible)
            if labels_cnt == 0:
                continue
            rh = part1_h // labels_cnt

            idx = 0
            h_sum = 0
            for label in label_image_range.labels:
                if not label.is_visible:
                    continue

                highlight_range2(label_image_range.start_image_index, label_image_range.end_image_index + 1,
                                 color=labels_colors[label.num],
                                 sy=h_sum,
                                 h=rh if idx < len(label_image_range.labels) - 1 else part1_h - h_sum)
                idx += 1
                h_sum += rh

        x1 = self._image_index_to_widget_x(self.current_image_index + 0, self.timeline.width())
        x2 = self._image_index_to_widget_x(self.current_image_index + 1, self.timeline.width())
        painter.setPen(QPen(QColor.fromString("#008c06"), 3))
        painter.drawLine(QPoint(int((x1 + x2) / 2), part2_y), QPoint(int((x1 + x2) / 2), part2_y + part2_h))

    def timeline_handle_mouse(self, ctx: MouseEventContext):
        if ctx.start_widget_y < self.timeline.height() // 2:
            image_idx = self._widget_x_to_image_index(ctx.scaled_x, self.timeline.width())
        else:
            image_idx = self._widget_x_to_image_index(ctx.widget_x, self.timeline.width())

            r = ctx.widget_x / self.timeline.width()
            off_x = int(r * self.timeline.width() * self.timeline.scale) - self.timeline.width() / 2
            self.timeline.set_offset(-off_x)

        self.goto(image_idx, center_timeline=False)

    def timeline_drag(self, diff: int):
        pass

    def _widget_x_to_image_index(self, widget_x: float, widget_width: int) -> int:
        max_index = len(self.images) - 1
        return max(0, min(math.floor(widget_x / widget_width * max_index), max_index))

    def _image_index_to_widget_x(self, image_idx: int, widget_width: int) -> float:
        ratio = image_idx / (len(self.images) - 1)
        return max(0.0, min(ratio * widget_width, widget_width))

    # UI
    def update_ui(self):
        self.update_image()
        self.update_status()
        self.timeline.update()

    def update_ui_full(self):
        self.update_labels_list()
        self.update_labels_ranges_list()
        self.update_ui()

    def update_status(self):
        if self.mode == ModeEnum.AddingLabel:
            self.lb_image_info.setText(
                f"Labelling - {self.current_label.label} - start image: {self.current_label_start_image}, press {self.current_label.num} to apply, ESC to cancel.")
        elif self.mode == ModeEnum.RemovingLabels:
            self.lb_image_info.setText(
                f"Removing labels - start image: {self.current_label_start_image}, press 0-9 to apply to specific label, press D to apply to all labels, ESC to cancel.")
        else:
            self.lb_image_info.setText("Press 0-9 to start labelling, D to start deleting labels. Seek images with left/right or wheel, speed up with S, C-S or C-S-A.")

        current_image = self.images[self.current_image_index]

        info_str = ""
        info_str += f"Images: {len(self.images)}\n"
        info_str += f"Labelled: {self._labelled_total}\n"
        info_str += f"Not labelled: {self._not_labelled_total}\n"
        info_str += f"Not labelled before current: {current_image.not_labelled_before}\n"
        info_str += f"Not labelled after current: {current_image.not_labelled_after}\n"

        self.lb_info.setText(info_str)

    def _set_image(self, image_el: ImageViewerWidget, image_status_el: QLabel | None, lb_current_image_info: QLabel | None, num: int | None):
        if num is not None and 0 <= num <= self.total_images - 1:
            image_el.setPixmap(QPixmap(self.images[num].image_path))

            if image_status_el is not None:
                image_status_el.setText(", ".join((x.label for x in self.images[num].labels)))

            if lb_current_image_info is not None:
                pos_info = f"{self.current_image_index + 1} / {self.total_images}"
                lb_current_image_info.setText(self.images[num].basename + "\n" + pos_info)
        else:
            image_el.setPixmap(QPixmap())

            if image_status_el is not None:
                image_status_el.setText("")

            if lb_current_image_info is not None:
                lb_current_image_info.setText("")

    def update_image(self):
        if self.total_images == 0:
            return

        self._set_image(self.lb_prev_image, self.lb_prev_image_labels, None, self.current_image_index - 1)
        self._set_image(self.lb_current_image, self.lb_current_image_labels, self.lb_current_image_info, self.current_image_index)
        self._set_image(self.lb_next_image, self.lb_next_image_labels, None, self.current_image_index + 1)

        if self.mode in (ModeEnum.AddingLabel, ModeEnum.RemovingLabels):
            self._set_image(self.lb_first_labelling_image, None, None, self.current_label_start_image)
        else:
            self._set_image(self.lb_first_labelling_image, None, None, None)

        self.update_status()

    def update_ranges(self):
        for label in self.labels:
            ranges: list[ImagesRange] = []

            label_start = None
            for i in range(self.total_images):
                has_label = label in self.images[i].labels

                if has_label and label_start is None:
                    label_start = i
                if not has_label and label_start is not None:
                    ranges.append(ImagesRange(label_start, i - 1))
                    label_start = None

            if label_start is not None:
                ranges.append(ImagesRange(label_start, self.total_images - 1))

            label.images_ranges = ranges

        self.labels_images_ranges = []
        cur_labels = set()
        start_img = 0
        for i in range(self.total_images):
            image_labels = self.images[i].labels

            if cur_labels != image_labels:
                if len(cur_labels) > 0:
                    self.labels_images_ranges.append(LabelsImagesRange(start_img, i - 1, list(sorted(cur_labels, key=lambda x: x.num))))
                cur_labels = image_labels
                start_img = i
        if len(cur_labels) > 0:
            self.labels_images_ranges.append(LabelsImagesRange(start_img, self.total_images - 1, list(sorted(cur_labels, key=lambda x: x.num))))

        self.update_labels_list()
        self.update_labels_ranges_list()

        not_labelled_f = 0
        not_labelled_r = 0
        self._labelled_total = 0
        self._not_labelled_total = 0
        for image_f, image_r in zip(self.images, reversed(self.images)):
            image_f.not_labelled_before = not_labelled_f
            image_r.not_labelled_after = not_labelled_r
            if len(image_f.labels) == 0:
                not_labelled_f += 1
                self._not_labelled_total += 1
            else:
                self._labelled_total += 1

            if len(image_r.labels) == 0:
                not_labelled_r += 1

    # Load/Save
    def load_from_mapping_file(self):
        data_file_path = os.path.join(self.images_dir, "mapping.json")
        if not os.path.exists(data_file_path):
            return

        data = read_json_file(data_file_path)

        img_to_num = {x.image_path: i for i, x in enumerate(self.images)}

        for num, label_obj in enumerate(data["labels"]):
            self.labels[num].label = label_obj["label"]
            self.labels[num].color = QColor.fromString(label_obj["color"]) if label_obj["color"] is not None else None

        by_num = {x.num: x for x in self.labels}

        for img in data["images"]:
            idx = img_to_num.get(os.path.join(self.images_dir, img["name"]))
            if idx is not None:
                self.images[idx].labels = {by_num[x] for x in img["labels"]}

    def mark_modified(self):
        self.modified = True

    def save(self):
        data_file_path = os.path.join(self.images_dir, "mapping.json")

        data = {
            "images_dir": self.images_dir,
            "labels": [{
                "label": x.label,
                "color": x.color.name() if x.color is not None else None,
            } for x in self.sorted_labels()],
            "images": [
                {
                    "name": os.path.relpath(image_instance.image_path, self.images_dir),
                    "labels": [x.num for x in image_instance.labels],
                }
                for image_instance in self.images
                if len(image_instance.labels) > 0
            ]
        }

        write_json_file(data_file_path, data, indent=True)
        self.modified = False

        self.statusbar.showMessage("Saved", 2000)

    def closeEvent(self, event):
        self.save_window_geometry()

        if not self.modified:
            return

        reply = QMessageBox.question(
            self,
            'Confirm Exit',
            "You have unsaved changes. Save before exiting?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Cancel)

        if reply == QMessageBox.StandardButton.Yes:
            self.save()
            event.accept()
        elif reply == QMessageBox.StandardButton.No:
            event.accept()
        else:
            event.ignore()

    def load_window_geometry(self):
        settings = QSettings("KD", "annotation")
        geometry = settings.value("geometry")
        if geometry:
            self.restoreGeometry(geometry)

    def save_window_geometry(self):
        settings = QSettings("KD", "annotation")
        settings.setValue("geometry", self.saveGeometry())

    def sorted_labels(self):
        return sorted(self.labels, key=lambda x: x.num)


app = QApplication(sys.argv)
main_window = MainWindow()
main_window.show()
sys.exit(app.exec())
