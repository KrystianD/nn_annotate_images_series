from PyQt6.QtCore import *
from PyQt6.QtGui import *
from PyQt6.QtWidgets import *


def resize_with_aspect(orig_width: int, orig_height: int, rect_width: int, rect_height: int):
    if rect_width is None:
        rect_width = 99999
    if rect_height is None:
        rect_height = 99999
    aspect = orig_width / orig_height

    if rect_width < orig_width or rect_height < orig_height:
        if rect_width / rect_height > aspect:
            new_width = rect_height * aspect
            new_height = rect_height
        else:
            new_width = rect_width
            new_height = rect_width / aspect
    else:
        new_width = orig_width
        new_height = orig_height
    return int(new_width), int(new_height)


class ImageViewerWidget(QLabel):
    def __init__(self, parent):
        super().__init__(parent)

    def resizeEvent(self, event):
        new_size = event.size()

        newpx = self.pixmap()

        if newpx.isNull():
            return

        new_w, new_h = resize_with_aspect(newpx.width(), newpx.height(), new_size.width(), newpx.height())
        self.setMaximumHeight(new_h)

        super().resizeEvent(event)

    def paintEvent(self, event):
        painter = QPainter(self)

        newpx = self.pixmap()

        if newpx.isNull():
            return

        new_w, new_h = resize_with_aspect(newpx.width(), newpx.height(), self.width(), self.height())

        x = (self.width() - new_w) / 2
        painter.drawPixmap(QRectF(x, 0, new_w, new_h), newpx,
                           QRectF(0, 0, self.pixmap().width(), self.pixmap().height()))

    def setPixmap(self, pixmap):
        super().setPixmap(pixmap)
