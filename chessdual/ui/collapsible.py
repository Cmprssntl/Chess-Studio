"""A compact collapsible section used by the right-hand panel."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QFrame, QSizePolicy, QToolButton, QVBoxLayout, QWidget


class CollapsibleSection(QFrame):
    toggled = Signal(bool)

    def __init__(self, title: str, *, expanded: bool = True, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("Section")
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        self.header = QToolButton()
        self.header.setObjectName("SectionHeader")
        self.header.setText(title)
        self.header.setCheckable(True)
        self.header.setChecked(expanded)
        self.header.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.header.setCursor(Qt.CursorShape.PointingHandCursor)
        self.header.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed
        )
        self.header.clicked.connect(self._on_clicked)
        outer.addWidget(self.header)

        self.content = QWidget()
        self.content.setObjectName("SectionContent")
        self.body = QVBoxLayout(self.content)
        self.body.setContentsMargins(12, 8, 12, 12)
        self.body.setSpacing(8)
        outer.addWidget(self.content)
        self._update_arrow()

    def _on_clicked(self) -> None:
        self.set_expanded(self.header.isChecked())

    def set_expanded(self, expanded: bool) -> None:
        self.header.setChecked(expanded)
        self.content.setVisible(expanded)
        self._update_arrow()
        self.toggled.emit(expanded)

    def is_expanded(self) -> bool:
        return self.header.isChecked()

    def set_title(self, title: str) -> None:
        self.header.setText(title)

    def _update_arrow(self) -> None:
        self.header.setArrowType(
            Qt.ArrowType.DownArrow if self.header.isChecked() else Qt.ArrowType.RightArrow
        )
