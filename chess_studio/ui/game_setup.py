"""New-game setup dialog in a Lichess-inspired layout.

The dialog collects sides, board rule/FEN, time control, clock and engine
parameters.  Time controls follow Lichess' categories: bullet, blitz, rapid
and classical.  The values are copied into :class:`AppSettings` and locked in
until the next game starts.
"""

from __future__ import annotations

import chess
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QButtonGroup,
    QComboBox,
    QDialog,
    QDoubleSpinBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QSlider,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from ..config import AppSettings
from ..engines.registry import engine_options
from ..game.setup import (
    TIME_CONTROLS,
    TIME_MODES,
    GameSetup,
    skill_to_strength,
    strength_to_skill,
    time_category,
    time_control_text,
    time_preset_key,
    valid_fen,
)
from ..i18n import tr
from .theme import APP_STYLE

_SETUP_QSS = """
QDialog#GameSetupDialog {
    background-color: #1b1a18;
}
QWidget#SetupContent {
    background-color: #1b1a18;
}
QScrollArea {
    background-color: #1b1a18;
    border: none;
}
QComboBox#LichessCombo {
    background-color: #2b2a28;
    border: 1px solid #3b3a37;
    border-radius: 6px;
    padding: 9px 12px;
    font-size: 14px;
    font-weight: 600;
}
QComboBox#LichessCombo:hover {
    border-color: #7fa650;
}
QPushButton#TimeTab {
    background: transparent;
    border: none;
    border-bottom: 3px solid transparent;
    border-radius: 0;
    padding: 9px 8px 8px 8px;
    color: #9f9d98;
    font-size: 14px;
    font-weight: 700;
}
QPushButton#TimeTab:hover {
    color: #e6e4df;
}
QPushButton#TimeTab:checked {
    color: #e6e4df;
    border-bottom: 3px solid #7fa650;
}
QFrame#TimeTabBar {
    background: transparent;
    border: none;
    border-bottom: 1px solid #353432;
}
QDoubleSpinBox#LichessTimeSpin {
    background-color: #2b2a28;
    border: 1px solid #3b3a37;
    border-radius: 5px;
    padding: 6px 4px;
    font-size: 20px;
    font-weight: 700;
    color: #ffffff;
    min-width: 58px;
}
QDoubleSpinBox#LichessTimeSpin:focus {
    border-color: #7fa650;
}
QDoubleSpinBox#LichessTimeSpin:disabled {
    color: #6f6d68;
    background-color: #232220;
}
QSlider::groove:horizontal {
    height: 6px;
    background: #4a4946;
    border-radius: 3px;
}
QSlider::sub-page:horizontal {
    background: #7fa650;
    border-radius: 3px;
}
QSlider::handle:horizontal {
    background: #e6e4df;
    border: 1px solid #1b1a18;
    width: 14px;
    margin: -5px 0;
    border-radius: 7px;
}
QPushButton#PresetTile {
    background-color: #2e2d2b;
    border: 1px solid #3a3936;
    border-radius: 5px;
    padding: 5px 8px;
    color: #d7d5d0;
    font-size: 14px;
    font-weight: 600;
    min-height: 50px;
}
QPushButton#PresetTile:hover {
    background-color: #3a3936;
}
QPushButton#PresetTile:checked {
    background-color: #7fa650;
    border-color: #93bb63;
    color: #ffffff;
}
QPushButton#StrengthButton {
    background-color: #2b2a28;
    border: none;
    border-radius: 4px;
    padding: 6px 4px;
    color: #cfcdc8;
    font-size: 14px;
    font-weight: 700;
    min-height: 20px;
}
QPushButton#StrengthButton:hover {
    background-color: #3a3936;
}
QPushButton#StrengthButton:checked {
    background-color: #7fa650;
    color: #ffffff;
}
QFrame#SideCard {
    background-color: #2b2a28;
    border: 1px solid #3a3936;
    border-radius: 6px;
}
QLabel#SetupSection {
    color: #cfcdc8;
    font-size: 14px;
    font-weight: 700;
}
QLabel#SetupMuted {
    color: #9f9d98;
    font-size: 12px;
}
QLabel#SetupCategory {
    color: #8fbc5f;
    font-size: 13px;
    font-weight: 700;
}
QPushButton#PresetReset {
    min-height: 28px;
    padding: 4px 10px;
}
"""


class GameSetupDialog(QDialog):
    def __init__(self, settings: AppSettings, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.settings = settings
        self._applying_state = False
        self._time_mode = "unlimited"
        self.setObjectName("GameSetupDialog")
        self.setWindowTitle(tr("setup.title"))
        self.resize(720, 900)
        self.setStyleSheet(APP_STYLE + _SETUP_QSS)
        self._build()
        self._load(settings)

    # ------------------------------------------------------------------ UI
    def _build(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(16, 14, 16, 14)
        root.setSpacing(10)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        content = QWidget()
        content.setObjectName("SetupContent")
        layout = QVBoxLayout(content)
        layout.setContentsMargins(4, 2, 8, 4)
        layout.setSpacing(8)
        scroll.setWidget(content)
        root.addWidget(scroll, 1)

        # ---------------------------------------------------------- rule/FEN
        self.rule_combo = QComboBox()
        self.rule_combo.setObjectName("LichessCombo")
        self.rule_combo.addItem(tr("setup.rule.standard"), "standard")
        self.rule_combo.addItem(tr("setup.rule.custom"), "custom")
        self.rule_combo.currentIndexChanged.connect(self._on_rule_changed)
        layout.addWidget(self.rule_combo)

        self.fen_row = QWidget()
        fen_layout = QHBoxLayout(self.fen_row)
        fen_layout.setContentsMargins(0, 0, 0, 0)
        fen_layout.setSpacing(8)
        self.fen_edit = QLineEdit()
        self.fen_edit.setPlaceholderText(tr("setup.fen_hint"))
        self.fen_edit.textChanged.connect(self._on_fen_changed)
        fen_layout.addWidget(self.fen_edit, 1)
        reset_fen = QPushButton(tr("setup.standard_position"))
        reset_fen.setObjectName("PresetReset")
        reset_fen.clicked.connect(self._reset_fen)
        fen_layout.addWidget(reset_fen)
        layout.addWidget(self.fen_row)

        # ---------------------------------------------------------- time tabs
        tab_bar = QFrame()
        tab_bar.setObjectName("TimeTabBar")
        tabs = QHBoxLayout(tab_bar)
        tabs.setContentsMargins(0, 0, 0, 0)
        tabs.setSpacing(0)
        self.time_tab_group = QButtonGroup(self)
        self.time_tab_group.setExclusive(True)
        self.time_tabs: dict[str, QPushButton] = {}
        for mode in TIME_MODES:
            button = QPushButton(tr(f"time_mode.{mode}"))
            button.setObjectName("TimeTab")
            button.setCheckable(True)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.clicked.connect(
                lambda _checked=False, m=mode: self._on_time_mode_changed(m)
            )
            self.time_tab_group.addButton(button)
            self.time_tabs[mode] = button
            tabs.addWidget(button, 1)
        layout.addWidget(tab_bar)

        # ------------------------------------------------ realtime controls
        self.realtime_panel = QWidget()
        realtime_layout = QVBoxLayout(self.realtime_panel)
        realtime_layout.setContentsMargins(0, 2, 0, 0)
        realtime_layout.setSpacing(8)

        time_row = QHBoxLayout()
        time_row.setSpacing(8)
        time_row.addStretch(1)
        time_row.addWidget(QLabel(tr("setup.clock_minutes")))
        self.clock_spin = QDoubleSpinBox()
        self.clock_spin.setObjectName("LichessTimeSpin")
        self.clock_spin.setRange(0.0, 180.0)
        self.clock_spin.setSingleStep(1.0)
        self.clock_spin.setDecimals(1)
        self.clock_spin.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.clock_spin.valueChanged.connect(self._on_clock_value_changed)
        time_row.addWidget(self.clock_spin)
        plus = QLabel("+")
        plus.setStyleSheet("font-size:22px; font-weight:700; color:#cfcdc8;")
        time_row.addWidget(plus)
        self.increment_spin = QDoubleSpinBox()
        self.increment_spin.setObjectName("LichessTimeSpin")
        self.increment_spin.setRange(0.0, 60.0)
        self.increment_spin.setSingleStep(1.0)
        self.increment_spin.setDecimals(0)
        self.increment_spin.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.increment_spin.valueChanged.connect(self._on_clock_value_changed)
        time_row.addWidget(self.increment_spin)
        time_row.addWidget(QLabel(tr("setup.clock_increment")))
        time_row.addStretch(1)
        realtime_layout.addLayout(time_row)

        slider_row = QHBoxLayout()
        slider_row.setSpacing(14)
        self.minutes_slider = QSlider(Qt.Orientation.Horizontal)
        self.minutes_slider.setRange(0, 60)
        self.minutes_slider.valueChanged.connect(self._on_minutes_slider)
        self.increment_slider = QSlider(Qt.Orientation.Horizontal)
        self.increment_slider.setRange(0, 30)
        self.increment_slider.valueChanged.connect(self._on_increment_slider)
        slider_row.addWidget(self.minutes_slider, 1)
        slider_row.addWidget(self.increment_slider, 1)
        realtime_layout.addLayout(slider_row)

        self.time_category_label = QLabel("")
        self.time_category_label.setObjectName("SetupCategory")
        self.time_category_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        realtime_layout.addWidget(self.time_category_label)

        self.preset_grid = QGridLayout()
        self.preset_grid.setContentsMargins(0, 0, 0, 0)
        self.preset_grid.setHorizontalSpacing(6)
        self.preset_grid.setVerticalSpacing(6)
        self.preset_buttons: dict[str, QPushButton] = {}
        entries: list[tuple[float, float] | None] = list(TIME_CONTROLS) + [None]
        for index, entry in enumerate(entries):
            button = QPushButton()
            button.setObjectName("PresetTile")
            button.setCheckable(True)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            if entry is None:
                key = "custom"
                button.setText(tr("time_preset.custom"))
                button.clicked.connect(
                    lambda _checked=False: self._on_preset_clicked("custom")
                )
            else:
                minutes, increment = entry
                key = time_preset_key(minutes, increment)
                category = time_category(minutes, increment)
                button.setText(
                    f"{time_control_text(minutes, increment)}\n"
                    f"{tr(f'time_category.{category}')}"
                )
                button.clicked.connect(
                    lambda _checked=False, m=minutes, i=increment: self._on_preset_clicked(
                        (m, i)
                    )
                )
            self.preset_buttons[key] = button
            self.preset_grid.addWidget(button, index // 3, index % 3)
        realtime_layout.addLayout(self.preset_grid)
        layout.addWidget(self.realtime_panel)

        # ----------------------------------------------------- untimed panel
        self.untimed_panel = QWidget()
        untimed_layout = QVBoxLayout(self.untimed_panel)
        untimed_layout.setContentsMargins(0, 16, 0, 16)
        self.untimed_note = QLabel("")
        self.untimed_note.setObjectName("SetupMuted")
        self.untimed_note.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.untimed_note.setWordWrap(True)
        untimed_layout.addWidget(self.untimed_note)
        layout.addWidget(self.untimed_panel)

        # --------------------------------------------------------- strength
        strength_title = QLabel(tr("setup.strength"))
        strength_title.setObjectName("SetupSection")
        strength_title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(strength_title)

        strength_row = QHBoxLayout()
        strength_row.setSpacing(0)
        self.strength_group = QButtonGroup(self)
        self.strength_group.setExclusive(True)
        self.strength_buttons: dict[int, QPushButton] = {}
        for level in range(1, 9):
            button = QPushButton(str(level))
            button.setObjectName("StrengthButton")
            button.setCheckable(True)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.clicked.connect(
                lambda _checked=False, lv=level: self._on_strength_clicked(lv)
            )
            self.strength_group.addButton(button)
            self.strength_buttons[level] = button
            strength_row.addWidget(button, 1)
        layout.addLayout(strength_row)

        params_row = QHBoxLayout()
        params_row.setSpacing(8)
        params_label = QLabel(tr("setup.engine_params"))
        params_label.setObjectName("SetupMuted")
        params_row.addWidget(params_label)
        params_row.addStretch(1)
        params_row.addWidget(QLabel(tr("label.skill")))
        self.skill_spin = QSpinBox()
        self.skill_spin.setRange(0, 20)
        self.skill_spin.setToolTip(tr("tooltip.skill_override"))
        self.skill_spin.valueChanged.connect(self._on_skill_changed)
        params_row.addWidget(self.skill_spin)
        params_row.addSpacing(8)
        params_row.addWidget(QLabel(tr("label.time_per_move")))
        self.time_spin = QDoubleSpinBox()
        self.time_spin.setRange(0.05, 30.0)
        self.time_spin.setSingleStep(0.1)
        self.time_spin.setDecimals(2)
        self.time_spin.setSuffix(f" {tr('common.seconds')}")
        self.time_spin.setToolTip(tr("tooltip.time_override"))
        params_row.addWidget(self.time_spin)
        layout.addLayout(params_row)

        # ------------------------------------------------------------- sides
        sides_title = QLabel(tr("setup.sides"))
        sides_title.setObjectName("SetupSection")
        sides_title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(sides_title)
        sides_row = QHBoxLayout()
        sides_row.setSpacing(8)
        self.white_combo = QComboBox()
        self.black_combo = QComboBox()
        for option in engine_options(self.settings):
            self.white_combo.addItem(option.name, option.id)
            self.black_combo.addItem(option.name, option.id)
        sides_row.addWidget(
            self._make_side_card("♔", tr("side.white"), self.white_combo), 1
        )
        sides_row.addWidget(
            self._make_side_card("♚", tr("side.black"), self.black_combo), 1
        )
        layout.addLayout(sides_row)

        # ---------------------------------------------------------- reminder
        reminder_row = QHBoxLayout()
        reminder_row.addWidget(QLabel(tr("label.move_reminder")))
        reminder_row.addStretch(1)
        self.reminder_spin = QDoubleSpinBox()
        self.reminder_spin.setRange(0.0, 600.0)
        self.reminder_spin.setSingleStep(5.0)
        self.reminder_spin.setDecimals(0)
        self.reminder_spin.setSpecialValueText(tr("setup.no_reminder"))
        self.reminder_spin.setSuffix(f" {tr('common.seconds')}")
        reminder_row.addWidget(self.reminder_spin)
        layout.addLayout(reminder_row)

        self.rules_note = QLabel("")
        self.rules_note.setObjectName("SetupMuted")
        self.rules_note.setWordWrap(True)
        layout.addWidget(self.rules_note)

        self.lock_note = QLabel(tr("setup.lock_note"))
        self.lock_note.setObjectName("SetupMuted")
        self.lock_note.setWordWrap(True)
        layout.addWidget(self.lock_note)
        layout.addStretch(1)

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

    @staticmethod
    def _make_side_card(glyph: str, label: str, combo: QComboBox) -> QFrame:
        card = QFrame()
        card.setObjectName("SideCard")
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(10, 8, 10, 10)
        card_layout.setSpacing(4)
        title = QLabel(f"{glyph}  {label}")
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        title.setStyleSheet("color:#cfcdc8; font-weight:700; font-size:14px;")
        card_layout.addWidget(title)
        combo.setObjectName("LichessCombo")
        card_layout.addWidget(combo)
        return card

    # ----------------------------------------------------------------- data
    def _load(self, settings: AppSettings) -> None:
        self._applying_state = True
        try:
            self.white_combo.setCurrentIndex(
                max(0, self.white_combo.findData(settings.white_engine))
            )
            self.black_combo.setCurrentIndex(
                max(0, self.black_combo.findData(settings.black_engine))
            )
            custom_fen = bool(
                settings.start_fen.strip()
                and settings.start_fen.strip() != chess.STARTING_FEN
            )
            rule = "custom" if custom_fen else "standard"
            self.rule_combo.setCurrentIndex(
                max(0, self.rule_combo.findData(rule))
            )
            self.fen_edit.setText(settings.start_fen.strip() if custom_fen else "")
            self.reminder_spin.setValue(settings.move_reminder)
            self.skill_spin.setValue(settings.skill_override)
            self.time_spin.setValue(settings.time_limit)
            self.clock_spin.setValue(settings.clock_minutes)
            self.increment_spin.setValue(settings.clock_increment)
        finally:
            self._applying_state = False
        self._sync_sliders_from_spins()
        self._sync_strength()
        self._sync_fen_row()
        mode = (
            settings.time_mode
            if settings.time_mode in TIME_MODES
            else "unlimited"
        )
        self._apply_time_mode(mode)
        self._update_time_controls()
        self._update_rules_note()

    def _current_setup(self) -> GameSetup:
        mode = self._time_mode
        if mode == "realtime":
            clock_minutes = self.clock_spin.value()
            clock_increment = self.increment_spin.value()
        else:
            clock_minutes = 0.0
            clock_increment = 0.0
        return GameSetup(
            white_engine=self.white_combo.currentData() or "human",
            black_engine=self.black_combo.currentData() or "human",
            time_limit=self.time_spin.value(),
            time_mode=mode,
            clock_minutes=clock_minutes,
            clock_increment=clock_increment,
            move_reminder=self.reminder_spin.value(),
            start_fen=self.fen_edit.text().strip()
            if self.rule_combo.currentData() == "custom"
            else "",
            override_skill=self.skill_spin.value(),
            override_time=self.time_spin.value(),
        )

    def setup(self) -> GameSetup:
        return self._current_setup()

    # ------------------------------------------------------------- callbacks
    def _on_rule_changed(self, _index: int) -> None:
        if self._applying_state:
            return
        if self.rule_combo.currentData() == "custom":
            self._sync_fen_row()
            self.fen_edit.setFocus()
        else:
            self._applying_state = True
            try:
                self.fen_edit.setText("")
            finally:
                self._applying_state = False
            self._sync_fen_row()
        self._update_rules_note()

    def _sync_fen_row(self) -> None:
        custom = self.rule_combo.currentData() == "custom"
        self.fen_row.setVisible(custom)
        self.fen_edit.setEnabled(custom)

    def _on_fen_changed(self, _text: str) -> None:
        if not self._applying_state:
            self._update_rules_note()

    def _reset_fen(self) -> None:
        self.fen_edit.setText(chess.STARTING_FEN)

    def _on_time_mode_changed(self, mode: str) -> None:
        if mode not in TIME_MODES:
            mode = "unlimited"
        if mode == "realtime" and self.clock_spin.value() <= 0:
            self._applying_state = True
            try:
                self.clock_spin.setValue(5.0)
                self.increment_spin.setValue(0.0)
            finally:
                self._applying_state = False
            self._sync_sliders_from_spins()
        self._apply_time_mode(mode)
        self._update_time_controls()
        self._update_rules_note()

    def _apply_time_mode(self, mode: str) -> None:
        self._time_mode = mode
        self._applying_state = True
        try:
            self.time_tabs[mode].setChecked(True)
        finally:
            self._applying_state = False
        realtime = mode == "realtime"
        self.realtime_panel.setVisible(realtime)
        self.untimed_panel.setVisible(not realtime)
        if mode == "unlimited":
            self.untimed_note.setText(tr("setup.untimed.unlimited"))
        elif mode == "correspondence":
            self.untimed_note.setText(tr("setup.untimed.correspondence"))
        if realtime:
            self._update_time_controls()

    def _on_clock_value_changed(self, *_args: object) -> None:
        if self._applying_state:
            return
        self._sync_sliders_from_spins()
        self._sync_preset_tiles()
        self._update_time_controls()
        self._update_rules_note()

    def _sync_sliders_from_spins(self) -> None:
        self._applying_state = True
        try:
            self.minutes_slider.setValue(
                max(0, min(60, int(round(self.clock_spin.value()))))
            )
            self.increment_slider.setValue(
                max(0, min(30, int(round(self.increment_spin.value()))))
            )
        finally:
            self._applying_state = False

    def _on_minutes_slider(self, value: int) -> None:
        if self._applying_state:
            return
        self._applying_state = True
        try:
            self.clock_spin.setValue(float(value))
        finally:
            self._applying_state = False
        self._sync_preset_tiles()
        self._update_time_controls()
        self._update_rules_note()

    def _on_increment_slider(self, value: int) -> None:
        if self._applying_state:
            return
        self._applying_state = True
        try:
            self.increment_spin.setValue(float(value))
        finally:
            self._applying_state = False
        self._sync_preset_tiles()
        self._update_time_controls()
        self._update_rules_note()

    def _on_preset_clicked(self, value: object) -> None:
        if value == "custom":
            if self._time_mode != "realtime":
                self._on_time_mode_changed("realtime")
            self.clock_spin.setFocus()
            self.clock_spin.selectAll()
            return
        if not isinstance(value, tuple):
            return
        minutes, increment = value
        if self._time_mode != "realtime":
            self._apply_time_mode("realtime")
        self._applying_state = True
        try:
            self.clock_spin.setValue(float(minutes))
            self.increment_spin.setValue(float(increment))
        finally:
            self._applying_state = False
        self._sync_sliders_from_spins()
        self._sync_preset_tiles()
        self._update_time_controls()
        self._update_rules_note()

    def _sync_preset_tiles(self) -> None:
        key = time_preset_key(self.clock_spin.value(), self.increment_spin.value())
        for preset_key, button in self.preset_buttons.items():
            button.setChecked(preset_key == key)

    def _update_time_controls(self) -> None:
        self._sync_preset_tiles()
        minutes = self.clock_spin.value()
        increment = self.increment_spin.value()
        category = time_category(minutes, increment)
        if category == "unlimited":
            text = tr("setup.current_time_untimed")
        else:
            text = tr(
                "setup.current_time",
                control=time_control_text(minutes, increment),
                category=tr(f"time_category.{category}"),
            )
        self.time_category_label.setText(text)

    def _sync_strength(self) -> None:
        level = skill_to_strength(self.skill_spin.value())
        self._applying_state = True
        try:
            for lv, button in self.strength_buttons.items():
                button.setChecked(lv == level)
        finally:
            self._applying_state = False

    def _on_strength_clicked(self, level: int) -> None:
        if self._applying_state:
            return
        self._applying_state = True
        try:
            self.skill_spin.setValue(strength_to_skill(level))
        finally:
            self._applying_state = False
        self._sync_strength()

    def _on_skill_changed(self, _value: int) -> None:
        if self._applying_state:
            return
        self._sync_strength()

    def _update_rules_note(self) -> None:
        self.rules_note.setStyleSheet("color:#9f9d98;")
        if self.rule_combo.currentData() == "custom":
            fen = self.fen_edit.text().strip()
            if not valid_fen(fen):
                rules = tr("setup.rules_custom")
            elif not fen or fen == chess.STARTING_FEN:
                rules = tr("setup.rules_standard")
            else:
                rules = tr("setup.rules_custom")
        else:
            rules = tr("setup.rules_standard")
        if self._time_mode == "realtime":
            time_text = tr(
                "setup.rules_time_clock",
                minutes=f"{self.clock_spin.value():g}",
                increment=f"{self.increment_spin.value():g}",
            )
        elif self._time_mode == "unlimited":
            time_text = tr("time_mode.unlimited")
        else:
            time_text = tr("time_mode.correspondence")
        self.rules_note.setText(
            tr("setup.rules_note", rules=rules, time=time_text)
        )

    def _show_error(self, message: str) -> None:
        self.rules_note.setText(message)
        self.rules_note.setStyleSheet("color:#fca5a5;")

    def _start(self) -> None:
        if self.rule_combo.currentData() == "custom" and not valid_fen(
            self.fen_edit.text()
        ):
            self._show_error(tr("setup.invalid_fen"))
            return
        if self._time_mode == "realtime" and self.clock_spin.value() <= 0:
            self._show_error(tr("setup.invalid_clock"))
            return
        self.accept()
