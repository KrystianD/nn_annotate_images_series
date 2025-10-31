from PyQt6.QtCore import *
from PyQt6.QtGui import *
from PyQt6.QtWidgets import *

from typing import Callable


class DrawingWidget(QFrame):
    def __init__(self, parent):
        super().__init__(parent)

        self.draw_fn: Callable[[QPainter], None] = lambda _: None
        self.mouse_fn: Callable[[QMouseEvent], None] = lambda _: None

    def setDrawFn(self, draw_fn: Callable[[QPainter], None]):
        self.draw_fn = draw_fn

    def setMouseFn(self, mouse_fn: Callable[[QMouseEvent], None]):
        self.mouse_fn = mouse_fn

    def paintEvent(self, event):
        painter = QPainter(self)

        pen = QPen(QColor(0, 0, 0), 1)
        painter.setPen(pen)

        self.draw_fn(painter)

    def mousePressEvent(self, event):
        self.mouse_fn(event)

    def mouseMoveEvent(self, event):
        self.mouse_fn(event)
