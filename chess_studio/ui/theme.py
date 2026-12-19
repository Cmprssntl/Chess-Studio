"""Dark, Lichess-inspired Qt stylesheet."""

from __future__ import annotations

APP_STYLE = """
* {
    font-family: "Inter", "Noto Sans CJK SC", "Source Han Sans SC", "Segoe UI", sans-serif;
    font-size: 13px;
    color: #e7e9ee;
}
QMainWindow, QWidget {
    background-color: #16181d;
}
QWidget#SidePanel, QScrollArea {
    background-color: #1c1f26;
}
QFrame#Card {
    background-color: #1c1f26;
    border: 1px solid #2a2f3a;
    border-radius: 10px;
}
QLabel#Title {
    font-size: 22px;
    font-weight: 700;
    color: #f4f6fb;
}
QLabel#Subtitle {
    color: #8b93a5;
}
QLabel#SectionTitle {
    font-weight: 700;
    color: #cfd4df;
    padding-top: 2px;
}
QLabel#EvalLabel {
    font-family: "JetBrains Mono", "DejaVu Sans Mono", monospace;
    font-size: 15px;
    font-weight: 700;
    color: #f2d06b;
}
QGroupBox {
    border: 1px solid #2a2f3a;
    border-radius: 10px;
    margin-top: 14px;
    padding: 12px 10px 10px 10px;
    background-color: #1c1f26;
}
QGroupBox::title {
    subcontrol-origin: margin;
    left: 12px;
    padding: 0 5px;
    color: #aeb6c7;
    font-weight: 700;
}
QPushButton {
    background-color: #2a303c;
    border: 1px solid #363d4c;
    border-radius: 7px;
    padding: 7px 12px;
    color: #e7e9ee;
}
QPushButton:hover {
    background-color: #343b49;
    border-color: #4a5366;
}
QPushButton:pressed {
    background-color: #242a34;
}
QPushButton:disabled {
    color: #6b7281;
    background-color: #22262f;
    border-color: #2b303b;
}
QPushButton#Primary {
    background-color: #2f9e7f;
    border-color: #36b391;
    color: #ffffff;
    font-weight: 700;
}
QPushButton#Primary:hover {
    background-color: #36b391;
}
QPushButton#Danger {
    background-color: #78323a;
    border-color: #94404a;
}
QPushButton#Danger:hover {
    background-color: #94404a;
}
QComboBox, QSpinBox, QDoubleSpinBox, QLineEdit {
    background-color: #12141a;
    border: 1px solid #343b4a;
    border-radius: 6px;
    padding: 6px 8px;
    selection-background-color: #2f9e7f;
}
QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus, QLineEdit:focus {
    border-color: #2f9e7f;
}
QComboBox:disabled, QSpinBox:disabled, QDoubleSpinBox:disabled, QLineEdit:disabled {
    color: #5f6674;
    background-color: #15171c;
    border-color: #242933;
}
QComboBox::drop-down {
    border: none;
    width: 20px;
}
QComboBox QAbstractItemView {
    background-color: #1c1f26;
    border: 1px solid #343b4a;
    selection-background-color: #2f9e7f;
}
QListWidget, QTextBrowser, QTextEdit, QTableWidget {
    background-color: #12141a;
    border: 1px solid #2a2f3a;
    border-radius: 8px;
    padding: 4px;
}
QListWidget::item {
    padding: 5px 7px;
    border-radius: 5px;
}
QListWidget::item:selected {
    background-color: #2f9e7f;
    color: #ffffff;
}
QTableWidget {
    gridline-color: transparent;
    outline: 0;
}
QTableWidget::item {
    padding: 2px 8px;
    border: none;
}
QTableWidget::item:selected {
    background-color: #2f9e7f;
    color: #ffffff;
}
QHeaderView::section {
    background-color: #232833;
    border: none;
    padding: 6px;
    color: #aeb6c7;
}
QCheckBox::indicator {
    width: 16px;
    height: 16px;
    border-radius: 4px;
    border: 1px solid #3c4455;
    background: #12141a;
}
QCheckBox::indicator:checked {
    background: #2f9e7f;
    border-color: #2f9e7f;
}
QSlider::groove:horizontal {
    height: 4px;
    background: #2a303c;
    border-radius: 2px;
}
QSlider::handle:horizontal {
    width: 14px;
    margin: -5px 0;
    border-radius: 7px;
    background: #2f9e7f;
}
QStatusBar {
    background: #12141a;
    color: #8b93a5;
}
QScrollArea {
    border: none;
    background: transparent;
}
QFrame#Section {
    background-color: #1c1f26;
    border: 1px solid #2a2f3a;
    border-radius: 10px;
}
QToolButton#SectionHeader {
    background-color: #232833;
    color: #dfe4ee;
    border: none;
    border-top-left-radius: 9px;
    border-top-right-radius: 9px;
    padding: 9px 12px;
    font-weight: 700;
    text-align: left;
}
QToolButton#SectionHeader:hover {
    background-color: #2a303c;
}
QWidget#SectionContent {
    background-color: #1c1f26;
}
QLineEdit[readOnly="true"] {
    background-color: #0f1116;
    color: #b8c0d0;
}
QDialog {
    background-color: #16181d;
}
QToolTip {
    background-color: #232833;
    color: #e7e9ee;
    border: 1px solid #3c4455;
    padding: 4px;
}
QSplitter::handle {
    background: #16181d;
    width: 6px;
}
QFrame#ClockFace {
    background-color: #151a21;
    border: 1px solid #2a2f3a;
    border-radius: 10px;
}
QFrame#ClockFace[active="true"] {
    border: 1px solid #3d8b72;
    background-color: #16221f;
}
QPushButton#PromotionButton {
    background-color: #232833;
    border: 1px solid #343b4a;
    border-radius: 26px;
    padding: 10px 22px;
    font-size: 26px;
    min-height: 52px;
    text-align: left;
    color: #e7e9ee;
}
QPushButton#PromotionButton:hover {
    background-color: #2f9e7f;
    border-color: #2f9e7f;
    color: #ffffff;
}
QPushButton#PromotionButton:pressed {
    background-color: #267f67;
}
"""
