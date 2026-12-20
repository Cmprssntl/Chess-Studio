"""Prominent, self-dismissing toast banner drawn above the board."""

from __future__ import annotations

from PySide6.QtCore import QPoint, Qt, QTimer
from PySide6.QtWidgets import QLabel, QWidget

# kind -> (background, border, text)
_PALETTE = {
    "info": ("rgba(20, 32, 48, 248)", "#38bdf8", "#e0f2fe"),
    "success": ("rgba(20, 60, 43, 248)", "#34d399", "#dcfce7"),
    "warning": ("rgba(92, 39, 16, 250)", "#fb923c", "#ffedd5"),
}


class ToastBanner(QLabel):
    """A modal-looking banner anchored near the top of a widget.

    It never blocks interaction (mouse events pass through) and hides itself
    after the requested duration.
    """

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setWordWrap(True)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self._anchor: QWidget | None = None
        self._offset_y = 14
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self.hide)
        self.hide()

    def show_message(
        self,
        text: str,
        *,
        duration_ms: int = 3000,
        kind: str = "info",
        anchor: QWidget | None = None,
        offset_y: int = 14,
    ) -> None:
        background, border, color = _PALETTE.get(kind, _PALETTE["info"])
        self.setStyleSheet(
            "QLabel {"
            f" background-color: {background}; color: {color};"
            f" border: 2px solid {border}; border-radius: 12px;"
            " padding: 12px 22px; font-size: 18px; font-weight: 800;"
            " }"
        )
        self._anchor = anchor or self.parentWidget()
        self._offset_y = offset_y
        self.setText(text)
        self.show()
        self.reposition()
        self.raise_()
        self._timer.start(max(1, int(duration_ms)))

    def reposition(self) -> None:
        if not self.isVisible():
            return
        parent = self.parentWidget()
        anchor = self._anchor or parent
        if parent is None or anchor is None:
            return
        top_left = anchor.mapTo(parent, QPoint(0, 0))
        anchor_width = anchor.width() if anchor.width() > 0 else parent.width()
        width = min(620, max(240, anchor_width - 24))
        self.setFixedWidth(width)
        self.adjustSize()
        height = self.heightForWidth(width)
        if height > 0:
            self.setFixedHeight(height)
        x = top_left.x() + (anchor.width() - width) // 2
        y = top_left.y() + self._offset_y
        self.move(max(0, x), max(0, y))
