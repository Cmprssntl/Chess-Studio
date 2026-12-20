"""New-game setup dialog.

The dialog is a compact, conditional form:

* rule dropdown (standard chess / custom board with a FEN field),
* white and black engine pickers,
* engine parameters shown only for selected UCI/LLM sides; when both sides are
  engines (UCI/LLM) each side gets its own parameter panel,
* game mode (real-time or correspondence, default correspondence),
* for real-time games: preset type (default rapid 10+0), minutes/increment
  and the per-move reminder (0 disables it).

The resulting :class:`GameSetup` is copied to :class:`AppSettings` and locked
until the next game starts.
"""

from __future__ import annotations

import chess
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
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
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from ..config import AppSettings, LLMProfile, UCIProfile
from ..engines.llm import REASONING_LEVELS
from ..engines.registry import engine_options
from ..game.setup import (
    DEFAULT_TIME_CONTROL,
    TIME_CONTROLS,
    TIME_MODES,
    EngineParams,
    GameSetup,
    default_reminder,
    normalize_time_mode,
    time_category,
    time_control_text,
    time_preset_key,
    valid_fen,
)
from ..i18n import tr
from .theme import APP_STYLE

_SETUP_QSS = """
QDialog#GameSetupDialog, QWidget#SetupContent {
    background-color: #16181d;
}
QScrollArea {
    background-color: #16181d;
    border: none;
}
QFrame#SetupGroup {
    background-color: #1c1f26;
    border: 1px solid #2a2f3a;
    border-radius: 9px;
}
QLabel#SetupFormLabel {
    color: #cfd4df;
    font-weight: 600;
}
QLabel#SetupMuted {
    color: #8b93a5;
    font-size: 12px;
}
QLabel#SetupSection {
    color: #aeb6c7;
    font-weight: 700;
}
QDoubleSpinBox#TimeSpin {
    font-size: 15px;
    font-weight: 700;
    min-width: 64px;
}
"""


def _param_kind(engine_id: str | None) -> str | None:
    """Return ``uci``/``llm`` when *engine_id* has configurable parameters."""
    if not engine_id:
        return None
    if engine_id.startswith("uci:"):
        return "uci"
    if engine_id.startswith("llm:"):
        return "llm"
    return None


class _EngineParamPanel(QFrame):
    """One side's per-game engine parameters (UCI and/or LLM rows)."""

    def __init__(self, title: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("SetupGroup")
        self.kind: str | None = None
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.setSpacing(8)

        self.title_label = QLabel(title)
        self.title_label.setObjectName("SetupSection")
        self.title_label.hide()
        layout.addWidget(self.title_label)

        self.skill_row = QWidget()
        skill_layout = QHBoxLayout(self.skill_row)
        skill_layout.setContentsMargins(0, 0, 0, 0)
        skill_layout.setSpacing(8)
        self.skill_label = QLabel(tr("label.skill"))
        self.skill_label.setObjectName("SetupFormLabel")
        self.skill_spin = QSpinBox()
        self.skill_spin.setRange(0, 20)
        self.skill_spin.setToolTip(tr("tooltip.skill_override"))
        skill_layout.addWidget(self.skill_label, 1)
        skill_layout.addWidget(self.skill_spin)
        layout.addWidget(self.skill_row)

        self.uci_params = QWidget()
        uci_layout = QHBoxLayout(self.uci_params)
        uci_layout.setContentsMargins(0, 0, 0, 0)
        uci_layout.setSpacing(8)
        depth_label = QLabel(tr("setup.uci_depth"))
        depth_label.setObjectName("SetupFormLabel")
        uci_layout.addWidget(depth_label)
        self.depth_spin = QSpinBox()
        self.depth_spin.setRange(0, 60)
        self.depth_spin.setToolTip(tr("tooltip.depth_override"))
        uci_layout.addWidget(self.depth_spin)
        uci_layout.addSpacing(8)
        time_label = QLabel(tr("setup.uci_time"))
        time_label.setObjectName("SetupFormLabel")
        uci_layout.addWidget(time_label)
        self.time_spin = QDoubleSpinBox()
        self.time_spin.setRange(0.05, 30.0)
        self.time_spin.setSingleStep(0.1)
        self.time_spin.setDecimals(2)
        self.time_spin.setSuffix(f" {tr('common.seconds')}")
        self.time_spin.setToolTip(tr("tooltip.time_override"))
        uci_layout.addWidget(self.time_spin)
        uci_layout.addStretch(1)
        layout.addWidget(self.uci_params)

        self.llm_params = QWidget()
        llm_layout = QHBoxLayout(self.llm_params)
        llm_layout.setContentsMargins(0, 0, 0, 0)
        llm_layout.setSpacing(8)
        reasoning_label = QLabel(tr("setup.llm_reasoning"))
        reasoning_label.setObjectName("SetupFormLabel")
        llm_layout.addWidget(reasoning_label)
        self.reasoning_combo = QComboBox()
        for level in REASONING_LEVELS:
            self.reasoning_combo.addItem(tr(f"reasoning.{level}"), level)
        self.reasoning_combo.setToolTip(tr("tooltip.reasoning"))
        llm_layout.addWidget(self.reasoning_combo)
        llm_layout.addSpacing(8)
        self.allow_resign_check = QCheckBox(tr("setup.llm_allow_resign"))
        self.allow_resign_check.setToolTip(tr("tooltip.allow_resign"))
        llm_layout.addWidget(self.allow_resign_check)
        llm_layout.addStretch(1)
        layout.addWidget(self.llm_params)

        self.set_kind(None)

    def set_kind(self, kind: str | None) -> bool:
        self.kind = kind
        active = kind in {"uci", "llm"}
        self.setVisible(active)
        self.skill_row.setVisible(active)
        self.uci_params.setVisible(kind == "uci")
        self.llm_params.setVisible(kind == "llm")
        if kind == "llm":
            self.skill_label.setText(tr("setup.skill"))
        elif kind == "uci":
            self.skill_label.setText(tr("label.skill"))
        return active

    def set_title_visible(self, visible: bool) -> None:
        self.title_label.setVisible(visible)

    def params_for(self, kind: str | None = None) -> EngineParams | None:
        active_kind = kind or self.kind
        if active_kind == "uci":
            return EngineParams(
                skill=self.skill_spin.value(),
                time_limit=self.time_spin.value(),
                depth=self.depth_spin.value(),
            )
        if active_kind == "llm":
            return EngineParams(
                skill=self.skill_spin.value(),
                reasoning=self.reasoning_combo.currentData() or "unsupported",
                allow_resign=self.allow_resign_check.isChecked(),
            )
        return None


class GameSetupDialog(QDialog):
    def __init__(self, settings: AppSettings, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.settings = settings
        self._applying_state = True
        self._time_mode = "correspondence"
        self._reminder_touched = False
        self._preset_keys: dict[int, str] = {}
        self._preset_controls: dict[str, tuple[float, float]] = {}
        self.setObjectName("GameSetupDialog")
        self.setWindowTitle(tr("setup.title"))
        self.resize(640, 720)
        self.setStyleSheet(APP_STYLE + _SETUP_QSS)
        self._build()
        self._load(settings)
        self._applying_state = False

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
        layout.setContentsMargins(2, 2, 8, 2)
        layout.setSpacing(10)
        scroll.setWidget(content)
        root.addWidget(scroll, 1)

        grid = QGridLayout()
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(8)
        grid.setColumnStretch(1, 1)

        def form_label(key: str) -> QLabel:
            label = QLabel(tr(key))
            label.setObjectName("SetupFormLabel")
            return label

        # ---------------------------------------------------------- rule/FEN
        self.rule_combo = QComboBox()
        self.rule_combo.addItem(tr("setup.rule.standard"), "standard")
        self.rule_combo.addItem(tr("setup.rule.custom"), "custom")
        self.rule_combo.currentIndexChanged.connect(self._on_rule_changed)
        grid.addWidget(form_label("setup.rule_label"), 0, 0)
        grid.addWidget(self.rule_combo, 0, 1)

        self.fen_row = QWidget()
        fen_layout = QHBoxLayout(self.fen_row)
        fen_layout.setContentsMargins(0, 0, 0, 0)
        fen_layout.setSpacing(6)
        self.fen_edit = QLineEdit()
        self.fen_edit.setPlaceholderText(tr("setup.fen_hint"))
        self.fen_edit.textChanged.connect(self._on_fen_changed)
        fen_layout.addWidget(self.fen_edit, 1)
        reset_fen = QPushButton(tr("setup.standard_position"))
        reset_fen.clicked.connect(self._reset_fen)
        fen_layout.addWidget(reset_fen)
        self.fen_label = form_label("setup.fen_label")
        grid.addWidget(self.fen_label, 1, 0)
        grid.addWidget(self.fen_row, 1, 1)
        layout.addLayout(grid)

        # --------------------------------------------------------- sides
        sides = QHBoxLayout()
        sides.setSpacing(8)
        sides.addWidget(form_label("label.white"))
        self.white_combo = QComboBox()
        sides.addWidget(self.white_combo, 1)
        sides.addSpacing(8)
        sides.addWidget(form_label("label.black"))
        self.black_combo = QComboBox()
        sides.addWidget(self.black_combo, 1)
        layout.addLayout(sides)
        for combo in (self.white_combo, self.black_combo):
            for option in engine_options(self.settings):
                combo.addItem(option.name, option.id)
        self.white_combo.currentIndexChanged.connect(
            lambda _index: self._on_engine_changed(True)
        )
        self.black_combo.currentIndexChanged.connect(
            lambda _index: self._on_engine_changed(False)
        )

        # ------------------------------------------------ engine params
        self.engine_panel = QWidget()
        engine_layout = QVBoxLayout(self.engine_panel)
        engine_layout.setContentsMargins(0, 0, 0, 0)
        engine_layout.setSpacing(8)
        self.white_param_panel = _EngineParamPanel(tr("setup.white_params"))
        self.black_param_panel = _EngineParamPanel(tr("setup.black_params"))
        engine_layout.addWidget(self.white_param_panel)
        engine_layout.addWidget(self.black_param_panel)
        layout.addWidget(self.engine_panel)
        self._bind_active_aliases(self.white_param_panel)

        # ------------------------------------------------------ game mode
        mode_row = QHBoxLayout()
        mode_row.setSpacing(8)
        mode_row.addWidget(form_label("setup.game_mode"))
        self.time_mode_combo = QComboBox()
        for mode in TIME_MODES:
            self.time_mode_combo.addItem(tr(f"time_mode.{mode}"), mode)
        self.time_mode_combo.setToolTip(tr("tooltip.time_mode"))
        self.time_mode_combo.currentIndexChanged.connect(self._on_time_mode_changed)
        mode_row.addWidget(self.time_mode_combo, 1)
        layout.addLayout(mode_row)

        # -------------------------------------------------- realtime only
        self.realtime_panel = QFrame()
        self.realtime_panel.setObjectName("SetupGroup")
        realtime_grid = QGridLayout(self.realtime_panel)
        realtime_grid.setContentsMargins(12, 10, 12, 10)
        realtime_grid.setHorizontalSpacing(8)
        realtime_grid.setVerticalSpacing(8)

        realtime_grid.addWidget(form_label("setup.time_type"), 0, 0)
        self.type_combo = QComboBox()
        self.type_combo.currentIndexChanged.connect(self._on_type_changed)
        realtime_grid.addWidget(self.type_combo, 0, 1, 1, 3)

        realtime_grid.addWidget(form_label("setup.clock_minutes"), 1, 0)
        self.clock_spin = QDoubleSpinBox()
        self.clock_spin.setObjectName("TimeSpin")
        self.clock_spin.setRange(0.0, 180.0)
        self.clock_spin.setSingleStep(1.0)
        self.clock_spin.setDecimals(1)
        self.clock_spin.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.clock_spin.valueChanged.connect(self._on_clock_value_changed)
        realtime_grid.addWidget(self.clock_spin, 1, 1)

        realtime_grid.addWidget(form_label("setup.clock_increment"), 1, 2)
        self.increment_spin = QDoubleSpinBox()
        self.increment_spin.setObjectName("TimeSpin")
        self.increment_spin.setRange(0.0, 60.0)
        self.increment_spin.setSingleStep(1.0)
        self.increment_spin.setDecimals(0)
        self.increment_spin.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.increment_spin.valueChanged.connect(self._on_clock_value_changed)
        realtime_grid.addWidget(self.increment_spin, 1, 3)

        realtime_grid.addWidget(form_label("setup.reminder_label"), 2, 0)
        self.reminder_spin = QDoubleSpinBox()
        self.reminder_spin.setRange(0.0, 600.0)
        self.reminder_spin.setSingleStep(5.0)
        self.reminder_spin.setDecimals(0)
        self.reminder_spin.setSpecialValueText(tr("setup.reminder_off"))
        self.reminder_spin.setSuffix(f" {tr('common.seconds')}")
        self.reminder_spin.valueChanged.connect(self._on_reminder_changed)
        realtime_grid.addWidget(self.reminder_spin, 2, 1, 1, 3)
        realtime_grid.setColumnStretch(1, 1)
        realtime_grid.setColumnStretch(3, 1)
        layout.addWidget(self.realtime_panel)

        # Build preset entries from the shared Lichess controls.
        for minutes, increment in TIME_CONTROLS:
            key = time_preset_key(minutes, increment)
            self._preset_controls[key] = (minutes, increment)
            category = tr(f"time_category.{time_category(minutes, increment)}")
            text = tr(
                "setup.preset_option",
                category=category,
                control=time_control_text(minutes, increment),
            )
            self.type_combo.addItem(text, key)
            self._preset_keys[self.type_combo.count() - 1] = key
        self.type_combo.addItem(tr("time_preset.custom"), "custom")
        self._preset_keys[self.type_combo.count() - 1] = "custom"
        # Convenience aliases for callers/tests that used the old name.
        self.preset_combo = self.type_combo

        # ----------------------------------------------------------- notes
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

    # ------------------------------------------------------------- profiles
    def _uci_profile(self, profile_id: str) -> UCIProfile | None:
        for profile in self.settings.uci_profiles:
            if profile.id == profile_id:
                return profile
        return None

    def _llm_profile(self, profile_id: str) -> LLMProfile | None:
        for profile in self.settings.llm_profiles:
            if profile.id == profile_id:
                return profile
        return None

    def _bind_active_aliases(self, panel: _EngineParamPanel) -> None:
        """Expose the single-active panel's widgets under the legacy names."""
        self.skill_spin = panel.skill_spin
        self.depth_spin = panel.depth_spin
        self.time_spin = panel.time_spin
        self.reasoning_combo = panel.reasoning_combo
        self.allow_resign_check = panel.allow_resign_check
        self.uci_params = panel.uci_params
        self.llm_params = panel.llm_params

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
            self.rule_combo.setCurrentIndex(
                max(0, self.rule_combo.findData("custom" if custom_fen else "standard"))
            )
            self.fen_edit.setText(settings.start_fen.strip() if custom_fen else "")

            mode = normalize_time_mode(settings.time_mode)
            self.time_mode_combo.setCurrentIndex(
                max(0, self.time_mode_combo.findData(mode))
            )
            self._time_mode = mode

            minutes = (
                settings.clock_minutes
                if settings.clock_minutes > 0
                else DEFAULT_TIME_CONTROL[0]
            )
            increment = (
                settings.clock_increment
                if settings.clock_minutes > 0
                else DEFAULT_TIME_CONTROL[1]
            )
            self.clock_spin.setValue(minutes)
            self.increment_spin.setValue(increment)
            if mode == "realtime":
                self.reminder_spin.setValue(max(0.0, settings.move_reminder))
                self._reminder_touched = True
            else:
                self.reminder_spin.setValue(default_reminder(minutes, increment))
                self._reminder_touched = False
            self._sync_type_combo()
            self._update_engine_visibility()
            self._load_engine_defaults_for(True)
            self._load_engine_defaults_for(False)
            self._sync_fen_row()
            self._apply_time_mode(mode)
        finally:
            self._applying_state = False
        self._update_rules_note()

    def _load_engine_defaults_for(self, white: bool) -> None:
        """Fill per-game engine parameters from the selected side's profile."""
        combo = self.white_combo if white else self.black_combo
        panel = self.white_param_panel if white else self.black_param_panel
        engine_id = combo.currentData() or ""
        kind = _param_kind(engine_id)
        was_applying = self._applying_state
        self._applying_state = True
        try:
            if kind == "uci":
                profile = self._uci_profile(engine_id.split(":", 1)[1])
                if profile is not None:
                    panel.skill_spin.setValue(
                        max(0, min(20, int(profile.skill_level)))
                    )
                    panel.time_spin.setValue(max(0.05, float(profile.time_limit)))
                    panel.depth_spin.setValue(max(0, min(60, int(profile.depth))))
            elif kind == "llm":
                profile = self._llm_profile(engine_id.split(":", 1)[1])
                panel.skill_spin.setValue(
                    max(0, min(20, int(self.settings.skill_override)))
                )
                if profile is not None:
                    panel.reasoning_combo.setCurrentIndex(
                        max(0, panel.reasoning_combo.findData(profile.reasoning))
                    )
                    panel.allow_resign_check.setChecked(bool(profile.allow_resign))
        finally:
            self._applying_state = was_applying

    def _current_setup(self) -> GameSetup:
        mode = self._time_mode
        realtime = mode == "realtime"
        white_id = self.white_combo.currentData() or "human"
        black_id = self.black_combo.currentData() or "human"
        white_kind = _param_kind(white_id)
        black_kind = _param_kind(black_id)
        white_active = white_kind is not None
        black_active = black_kind is not None

        white_params: EngineParams | None = None
        black_params: EngineParams | None = None
        override_skill: int | None = None
        override_time: float | None = None
        override_depth: int | None = None
        override_reasoning: str | None = None
        override_allow_resign: bool | None = None
        if white_active and black_active:
            # Both sides are engines: keep White and Black parameters separate.
            white_params = self.white_param_panel.params_for(white_kind)
            black_params = self.black_param_panel.params_for(black_kind)
        elif white_active or black_active:
            panel = (
                self.white_param_panel if white_active else self.black_param_panel
            )
            kind = white_kind if white_active else black_kind
            params = panel.params_for(kind)
            if params is not None:
                override_skill = params.skill
                override_time = params.time_limit
                override_depth = params.depth
                override_reasoning = params.reasoning
                override_allow_resign = params.allow_resign

        clock_minutes = self.clock_spin.value() if realtime else 0.0
        clock_increment = self.increment_spin.value() if realtime else 0.0
        reminder = self.reminder_spin.value() if realtime else 0.0
        return GameSetup(
            white_engine=white_id,
            black_engine=black_id,
            time_limit=self.time_spin.value(),
            time_mode=mode,
            clock_minutes=clock_minutes,
            clock_increment=clock_increment,
            move_reminder=reminder,
            start_fen=self.fen_edit.text().strip()
            if self.rule_combo.currentData() == "custom"
            else "",
            override_skill=override_skill,
            override_time=override_time,
            override_depth=override_depth,
            override_reasoning=override_reasoning,
            override_allow_resign=override_allow_resign,
            white_params=white_params,
            black_params=black_params,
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
        self.fen_label.setVisible(custom)
        self.fen_edit.setEnabled(custom)

    def _on_fen_changed(self, _text: str) -> None:
        if not self._applying_state:
            self._update_rules_note()

    def _reset_fen(self) -> None:
        self.fen_edit.setText(chess.STARTING_FEN)

    def _on_engine_changed(self, white: bool) -> None:
        if self._applying_state:
            return
        self._update_engine_visibility()
        self._load_engine_defaults_for(white)
        self._update_rules_note()

    def _update_engine_visibility(self) -> None:
        white_kind = _param_kind(self.white_combo.currentData())
        black_kind = _param_kind(self.black_combo.currentData())
        white_active = self.white_param_panel.set_kind(white_kind)
        black_active = self.black_param_panel.set_kind(black_kind)
        both = white_active and black_active
        self.white_param_panel.set_title_visible(both)
        self.black_param_panel.set_title_visible(both)
        self.engine_panel.setVisible(white_active or black_active)
        if white_active:
            self._bind_active_aliases(self.white_param_panel)
        elif black_active:
            self._bind_active_aliases(self.black_param_panel)

    def _on_time_mode_changed(self, _index: int) -> None:
        if self._applying_state:
            return
        mode = self.time_mode_combo.currentData() or "correspondence"
        mode = normalize_time_mode(str(mode))
        if mode == "realtime":
            if self.clock_spin.value() <= 0:
                self._applying_state = True
                try:
                    self.clock_spin.setValue(DEFAULT_TIME_CONTROL[0])
                    self.increment_spin.setValue(DEFAULT_TIME_CONTROL[1])
                finally:
                    self._applying_state = False
                self._sync_type_combo()
            if not self._reminder_touched:
                self._applying_state = True
                try:
                    self.reminder_spin.setValue(
                        default_reminder(
                            self.clock_spin.value(), self.increment_spin.value()
                        )
                    )
                finally:
                    self._applying_state = False
        self._apply_time_mode(mode)
        self._update_rules_note()

    def _apply_time_mode(self, mode: str) -> None:
        self._time_mode = mode
        realtime = mode == "realtime"
        self.realtime_panel.setVisible(realtime)

    def _find_type_index_for_key(self, key: str) -> int:
        index = self.type_combo.findData(key)
        if index >= 0:
            return index
        for item_index, preset_key in self._preset_keys.items():
            if preset_key == key:
                return item_index
        return max(0, self.type_combo.count() - 1)

    def _sync_type_combo(self) -> None:
        key = time_preset_key(self.clock_spin.value(), self.increment_spin.value())
        index = self._find_type_index_for_key(key)
        was_applying = self._applying_state
        self._applying_state = True
        try:
            self.type_combo.setCurrentIndex(index)
        finally:
            self._applying_state = was_applying

    def _on_type_changed(self, _index: int) -> None:
        if self._applying_state:
            return
        key = self.type_combo.currentData()
        if key == "custom" or key not in self._preset_controls:
            # "Custom" deliberately leaves the fields untouched.
            return
        minutes, increment = self._preset_controls[str(key)]
        self._applying_state = True
        try:
            self.clock_spin.setValue(float(minutes))
            self.increment_spin.setValue(float(increment))
            self.reminder_spin.setValue(default_reminder(minutes, increment))
            self._reminder_touched = True
        finally:
            self._applying_state = False
        self._update_rules_note()

    def _on_clock_value_changed(self, *_args: object) -> None:
        if self._applying_state:
            return
        self._sync_type_combo()
        self._update_rules_note()

    def _on_reminder_changed(self, _value: float) -> None:
        if not self._applying_state:
            self._reminder_touched = True

    def _update_rules_note(self) -> None:
        self.rules_note.setObjectName("SetupMuted")
        self.rules_note.setStyleSheet("")
        if self.rule_combo.currentData() == "custom":
            rules = tr("setup.rules_custom")
        else:
            rules = tr("setup.rules_standard")
        if self._time_mode == "realtime":
            time_text = tr(
                "setup.rules_time_clock",
                minutes=self.clock_spin.value(),
                increment=self.increment_spin.value(),
            )
        else:
            time_text = tr("time_mode.correspondence")
        self.rules_note.setText(tr("setup.rules_note", rules=rules, time=time_text))

    def _show_error(self, message: str) -> None:
        self.rules_note.setText(message)
        self.rules_note.setStyleSheet("color:#fca5a5; font-weight: 600;")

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
