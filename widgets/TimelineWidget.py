from PyQt6.QtCore import *
from PyQt6.QtGui import *
from PyQt6.QtWidgets import *

from typing import Callable

from dataclasses import dataclass


@dataclass
class DrawContext:
    painter: QPainter
    scale: float
    offset: float

    def to_timeline(self, x: float) -> int:
        return int(x * self.scale + self.offset)

    def scaled(self, x: float) -> float:
        return x * self.scale


@dataclass
class MouseEventContext:
    widget_x: float
    widget_y: float
    scaled_x: float
    start_widget_x: float
    start_widget_y: float


class TimelineWidget(QWidget):
    def __init__(self, parent):
        super().__init__(parent)

        self.draw_fn: Callable[[DrawContext], None] = lambda _: None
        self.mouse_fn: Callable[[MouseEventContext], None] = lambda _: None
        self.drag_fn: Callable[[int], None] = lambda _: None

        self.scale = 1
        self.offset = 0

        self.is_dragging = False
        self.drag_start = None

        self.start_mouse_x = 0
        self.start_mouse_y = 0

    def resizeEvent(self, event: QResizeEvent):
        if event.oldSize().width() == -1:
            return

        scale_diff = event.size().width() / event.oldSize().width()

        self.offset *= scale_diff

    def paintEvent(self, event):
        painter = QPainter(self)

        pen = QPen(QColor(0, 0, 0), 1)
        painter.setPen(pen)

        ctx = DrawContext(painter, self.scale, self.offset)

        self.draw_fn(ctx)

    def mousePressEvent(self, event: QMouseEvent):
        if (event.modifiers() & Qt.KeyboardModifier.ControlModifier) == Qt.KeyboardModifier.ControlModifier:
            self.is_dragging = True
            self.drag_start = event.pos().x()
        else:
            mouse_x = event.pos().x()
            mouse_y = event.pos().y()
            self.start_mouse_x = event.pos().x()
            self.start_mouse_y = event.pos().y()
            scaled_mouse_x = (event.pos().x() - self.offset) / self.scale
            self.mouse_fn(MouseEventContext(mouse_x, mouse_y, scaled_mouse_x, mouse_x, mouse_y))

    def mouseReleaseEvent(self, event: QMouseEvent):
        self.is_dragging = False

    def mouseMoveEvent(self, event: QMouseEvent):
        mouse_x = event.pos().x()
        mouse_y = event.pos().y()

        if self.is_dragging:
            diff = event.pos().x() - self.drag_start
            self.drag_start = event.pos().x()

            self.set_offset(self.offset + diff)
        else:
            scaled_mouse_x = (event.pos().x() - self.offset) / self.scale
            self.mouse_fn(MouseEventContext(mouse_x, mouse_y, scaled_mouse_x, self.start_mouse_x, self.start_mouse_y))
        self.update()

    def wheelEvent(self, event: QWheelEvent):
        if event.angleDelta().y() > 0:
            new_scale = self.scale * 1.1
        else:
            new_scale = self.scale / 1.1

        mouse_x = event.position().x()

        self.change_scale(new_scale, mouse_x)
        self.update()

    def change_scale(self, new_scale: float, around: float):
        new_scale = max(1.0, new_scale)

        change_ratio = new_scale / self.scale

        diff = around - self.offset
        new_diff = diff * change_ratio
        new_offset = around - new_diff

        self.scale = new_scale
        self.set_offset(new_offset)

    def set_offset(self, offset: float):
        new_width = self.width() * self.scale
        new_max_diff = self.width() - new_width
        self.offset = offset
        self.offset = min(0.0, max(self.offset, new_max_diff))
