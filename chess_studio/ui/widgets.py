"""Small custom widgets used by the main window."""

from __future__ import annotations

import math

from PySide6.QtGui import QColor, QPainter, QPaintEvent, QPen
from PySide6.QtWidgets import QWidget

from ..i18n import tr


class EvalBar(QWidget):
    """A vertical Lichess-style evaluation bar (White's advantage is white)."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setFixedWidth(18)
        self.setMinimumHeight(200)
        self._cp: int | None = 0
        self._mate: int | None = None
        self._white_at_bottom = True
        self.setToolTip(tr("common.eval"))

    def set_eval(self, cp: int | None, mate: int | None = None) -> None:
        self._cp = cp
        self._mate = mate
        self.update()

    def clear(self) -> None:
        self._cp = None
        self._mate = None
        self.update()

    def set_flipped(self, flipped: bool) -> None:
        self._white_at_bottom = not flipped
        self.update()

    def _white_ratio(self) -> float:
        if self._mate is not None:
            return 1.0 if self._mate > 0 else 0.0
        if self._cp is None:
            return 0.5
        # Logistic win-probability curve; 400 cp ~= 90% for the stronger side.
        return 1.0 / (1.0 + math.exp(-self._cp / 400.0))

    def paintEvent(self, event: QPaintEvent) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = self.rect().adjusted(0, 0, -1, -1)
        painter.fillRect(rect, QColor("#0b0c10"))

        ratio = max(0.03, min(0.97, self._white_ratio()))
        height = rect.height() * ratio
        if self._white_at_bottom:
            white_rect = rect.adjusted(0, rect.height() - int(height), 0, 0)
        else:
            white_rect = rect.adjusted(0, 0, 0, -(rect.height() - int(height)))
        painter.fillRect(white_rect, QColor("#e9ebf2"))

        painter.setPen(QPen(QColor("#2a2f3a"), 1))
        painter.drawRect(rect)
        painter.end()
