"""New-game setup dialog: sides, board, clock and engine parameters.

The dialog is the only place where a running game's configuration can be
changed; the values are copied into :class:`AppSettings` and locked in until
the next game starts.
"""

from __future__ import annotations

import chess
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QDoubleSpinBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from ..config import AppSettings
from ..engines.registry import engine_options
from ..game.setup import (
    TIME_MODES,
    GameSetup,
    apply_preset,
    preset_for_setup,
    valid_fen,
)
from ..i18n import tr
from .theme import APP_STYLE

PRESET_KEYS = (
    "standard",
    "blitz",
    "rapid",
    "odds",
    "custom",
)


class GameSetupDialog(QDialog):
    def __init__(self, settings: AppSettings, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.settings = settings
        self._applying_preset = False
        self.setWindowTitle(tr("setup.title"))
        self.resize(560, 600)
        self.setStyleSheet(APP_STYLE)
        self._build()
        self._load(settings)

    # ------------------------------------------------------------------ UI
    def _build(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(16, 14, 16, 14)
        root.setSpacing(10)

        form = QFormLayout()
        form.setLabelAlignment(Qt.AlignmentFlag.AlignRight)
        form.setVerticalSpacing(8)

        self.preset_combo = QComboBox()
        for key in PRESET_KEYS:
            self.preset_combo.addItem(tr(f"setup.preset.{key}"), key)
        self.preset_combo.currentIndexChanged.connect(self._on_preset_changed)
        form.addRow(tr("label.setup_preset"), self.preset_combo)

        self.white_combo = QComboBox()
        self.black_combo = QComboBox()
        for option in engine_options(self.settings):
            self.white_combo.addItem(option.name, option.id)
            self.black_combo.addItem(option.name, option.id)
        form.addRow(tr("label.white"), self.white_combo)
        form.addRow(tr("label.black"), self.black_combo)

        self.fen_edit = QLineEdit()
        self.fen_edit.setPlaceholderText(tr("setup.fen_hint"))
        self.fen_edit.textChanged.connect(self._on_field_changed)
        fen_row = QHBoxLayout()
        fen_row.addWidget(self.fen_edit, 1)
        reset_fen = QPushButton(tr("setup.standard_position"))
        reset_fen.clicked.connect(self._reset_fen)
        fen_row.addWidget(reset_fen)
        form.addRow(tr("label.start_position"), fen_row)

        self.time_mode_combo = QComboBox()
        for mode in TIME_MODES:
            self.time_mode_combo.addItem(tr(f"time_mode.{mode}"), mode)
        self.time_mode_combo.setToolTip(tr("tooltip.time_mode"))
        self.time_mode_combo.currentIndexChanged.connect(self._on_time_mode_changed)
        form.addRow(tr("label.time_mode"), self.time_mode_combo)

        self.clock_spin = QDoubleSpinBox()
        self.clock_spin.setRange(0.0, 180.0)
        self.clock_spin.setSingleStep(1.0)
        self.clock_spin.setDecimals(1)
        self.clock_spin.setSpecialValueText(tr("setup.no_clock"))
        self.clock_spin.setSuffix(f" {tr('common.minutes')}")
        self.clock_spin.valueChanged.connect(self._on_field_changed)
        form.addRow(tr("label.clock_minutes"), self.clock_spin)

        self.increment_spin = QDoubleSpinBox()
        self.increment_spin.setRange(0.0, 60.0)
        self.increment_spin.setSingleStep(1.0)
        self.increment_spin.setDecimals(0)
        self.increment_spin.setSuffix(f" {tr('common.seconds')}")
        self.increment_spin.valueChanged.connect(self._on_field_changed)
        form.addRow(tr("label.clock_increment"), self.increment_spin)

        self.reminder_spin = QDoubleSpinBox()
        self.reminder_spin.setRange(0.0, 600.0)
        self.reminder_spin.setSingleStep(5.0)
        self.reminder_spin.setDecimals(0)
        self.reminder_spin.setSpecialValueText(tr("setup.no_reminder"))
        self.reminder_spin.setSuffix(f" {tr('common.seconds')}")
        form.addRow(tr("label.move_reminder"), self.reminder_spin)

        self.skill_spin = QSpinBox()
        self.skill_spin.setRange(0, 20)
        self.skill_spin.setToolTip(tr("tooltip.skill_override"))
        form.addRow(tr("label.skill"), self.skill_spin)

        self.time_spin = QDoubleSpinBox()
        self.time_spin.setRange(0.05, 30.0)
        self.time_spin.setSingleStep(0.1)
        self.time_spin.setDecimals(2)
        self.time_spin.setSuffix(f" {tr('common.seconds')}")
        self.time_spin.setToolTip(tr("tooltip.time_override"))
        form.addRow(tr("label.time_per_move"), self.time_spin)

        root.addLayout(form)

        self.rules_note = QLabel("")
        self.rules_note.setWordWrap(True)
        self.rules_note.setStyleSheet("color:#8b93a5;")
        root.addWidget(self.rules_note)

        self.lock_note = QLabel(tr("setup.lock_note"))
        self.lock_note.setWordWrap(True)
        self.lock_note.setStyleSheet("color:#6f7788; font-size:12px;")
        root.addWidget(self.lock_note)
        root.addStretch(1)

        buttons = QHBoxLayout()
        buttons.addStretch(1)
        cancel = QPushButton(tr("common.cancel"))
        cancel.clicked.connect(self.reject)
        start = QPushButton(tr("button.start_game"))
        start.setObjectName("Primary")
        start.clicked.connect(self._start)
        buttons.addWidget(cancel)
        buttons.addWidget(start)
        root.addLayout(buttons)

    # ----------------------------------------------------------------- data
    def _load(self, settings: AppSettings) -> None:
        self._applying_preset = True
        try:
            self.white_combo.setCurrentIndex(
                max(0, self.white_combo.findData(settings.white_engine))
            )
            self.black_combo.setCurrentIndex(
                max(0, self.black_combo.findData(settings.black_engine))
            )
            self.fen_edit.setText(settings.start_fen)
            mode = settings.time_mode if settings.time_mode in TIME_MODES else "correspondence"
            mode_index = self.time_mode_combo.findData(mode)
            self.time_mode_combo.setCurrentIndex(max(0, mode_index))
            if mode == "correspondence":
                self.clock_spin.setValue(0.0)
                self.increment_spin.setValue(0.0)
            else:
                self.clock_spin.setValue(settings.clock_minutes)
                self.increment_spin.setValue(settings.clock_increment)
            self.reminder_spin.setValue(settings.move_reminder)
            self.skill_spin.setValue(settings.skill_override)
            self.time_spin.setValue(settings.time_limit)
        finally:
            self._applying_preset = False
        self._update_time_mode_widgets()
        preset = preset_for_setup(self._current_setup())
        index = self.preset_combo.findData(preset)
        if index >= 0:
            self.preset_combo.setCurrentIndex(index)
        self._update_rules_note()

    def _current_setup(self) -> GameSetup:
        mode = self.time_mode_combo.currentData() or "correspondence"
        if mode == "correspondence":
            clock_minutes = 0.0
            clock_increment = 0.0
        else:
            clock_minutes = self.clock_spin.value()
            clock_increment = self.increment_spin.value()
        return GameSetup(
            white_engine=self.white_combo.currentData() or "human",
            black_engine=self.black_combo.currentData() or "human",
            time_limit=self.time_spin.value(),
            time_mode=str(mode),
            clock_minutes=clock_minutes,
            clock_increment=clock_increment,
            move_reminder=self.reminder_spin.value(),
            start_fen=self.fen_edit.text().strip(),
            override_skill=self.skill_spin.value(),
            override_time=self.time_spin.value(),
        )

    def setup(self) -> GameSetup:
        return self._current_setup()

    # --------------------------------------------------------------- events
    def _on_preset_changed(self, _index: int) -> None:
        if self._applying_preset:
            return
        key = self.preset_combo.currentData() or "custom"
        if key == "custom":
            return
        current = self._current_setup()
        updated = apply_preset(str(key), current)
        self._applying_preset = True
        try:
            self.fen_edit.setText(updated.start_fen)
            mode_index = self.time_mode_combo.findData(updated.time_mode)
            if mode_index >= 0:
                self.time_mode_combo.setCurrentIndex(mode_index)
            self.clock_spin.setValue(updated.clock_minutes)
            self.increment_spin.setValue(updated.clock_increment)
        finally:
            self._applying_preset = False
        self._update_time_mode_widgets()
        self._update_rules_note()

    def _on_time_mode_changed(self, _index: int) -> None:
        if self._applying_preset:
            return
        mode = self.time_mode_combo.currentData() or "correspondence"
        if mode == "correspondence":
            self._applying_preset = True
            try:
                self.clock_spin.setValue(0.0)
                self.increment_spin.setValue(0.0)
            finally:
                self._applying_preset = False
        elif self.clock_spin.value() <= 0:
            self._applying_preset = True
            try:
                self.clock_spin.setValue(10.0)
            finally:
                self._applying_preset = False
        self._update_time_mode_widgets()
        self._on_field_changed()

    def _update_time_mode_widgets(self) -> None:
        mode = self.time_mode_combo.currentData() or "correspondence"
        timed = mode != "correspondence"
        self.clock_spin.setEnabled(timed)
        self.increment_spin.setEnabled(timed)

    def _on_field_changed(self, *_args: object) -> None:
        if self._applying_preset:
            return
        preset = preset_for_setup(self._current_setup())
        index = self.preset_combo.findData(preset)
        if index >= 0 and index != self.preset_combo.currentIndex():
            self._applying_preset = True
            try:
                self.preset_combo.setCurrentIndex(index)
            finally:
                self._applying_preset = False
        self._update_rules_note()

    def _reset_fen(self) -> None:
        self.fen_edit.setText("")
        self._on_field_changed()

    def _update_rules_note(self) -> None:
        self.rules_note.setStyleSheet("color:#8b93a5;")
        fen = self.fen_edit.text().strip()
        if not fen or fen == chess.STARTING_FEN:
            rules = tr("setup.rules_standard")
        else:
            rules = tr("setup.rules_custom")
        mode = self.time_mode_combo.currentData() or "correspondence"
        if mode == "correspondence":
            time_note = tr("setup.time_correspondence")
        else:
            time_note = tr(
                "setup.time_clock",
                minutes=f"{self.clock_spin.value():g}",
                increment=f"{self.increment_spin.value():g}",
            )
        self.rules_note.setText(
            tr("setup.rules_note", rules=rules, time=time_note)
        )

    def _show_error(self, message: str) -> None:
        self.rules_note.setText(message)
        self.rules_note.setStyleSheet("color:#fca5a5;")

    def _start(self) -> None:
        if not valid_fen(self.fen_edit.text()):
            self._show_error(tr("setup.invalid_fen"))
            return
        mode = self.time_mode_combo.currentData() or "correspondence"
        if mode != "correspondence" and self.clock_spin.value() <= 0:
            self._show_error(tr("setup.invalid_clock"))
            return
        self.accept()
