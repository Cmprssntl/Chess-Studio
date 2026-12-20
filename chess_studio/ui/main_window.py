"""Main application window."""

from __future__ import annotations

import datetime as dt
import time
from pathlib import Path

import chess
import chess.pgn
from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QAction, QColor, QKeySequence
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMainWindow,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from .. import __app_name__
from ..config import AppSettings
from ..engines.base import EngineResult
from ..engines.download import download_stockfish
from ..engines.llm import LLMCoach
from ..engines.registry import (
    engine_name,
    find_option,
)
from ..game.analysis import AnalysisService
from ..game.annotate import (
    TrackedMove,
    apply_pgn_annotations,
    classify_move,
    pgn_to_text,
)
from ..game.autosave import (
    SavedGame,
    annotation_from_dict,
    annotation_to_dict,
)
from ..game.controller import GameController
from ..game.setup import TIME_MODES, EngineParams, GameSetup, time_preset_key
from ..game.workers import CallableWorker, CoachWorker
from ..i18n import set_language, tr
from .board_view import BoardView
from .collapsible import CollapsibleSection
from .game_setup import GameSetupDialog
from .settings_dialog import SettingsDialog
from .theme import APP_STYLE
from .toast import ToastBanner
from .widgets import ClockFace, EvalBar


class MainWindow(QMainWindow):
    def __init__(self, settings: AppSettings) -> None:
        super().__init__()
        self.settings = settings
        self._coach_worker: CoachWorker | None = None
        self._latest_analysis: EngineResult | None = None
        self._analysis_fen: str | None = None
        self._analysis_request_fen: str | None = None
        self._hint_fen: str | None = None
        self._analysis_debounce = 0
        self._loading_combos = False
        self._tracked: list[TrackedMove] = []
        self._position_evals: dict[str, EngineResult] = {}
        self._replay_active = False
        self._replay_ply = 0
        self._replay_was_paused = False
        self._syncing_move_table = False
        self._game_finished = False
        self._game_over_text = ""
        self._setup_locked = False
        self._startup_checked = False
        self._skip_autosave = False
        self._download_worker: CallableWorker | None = None
        self._move_started_at = time.monotonic()
        self._reminder_warned = False
        self._clock_timer = QTimer(self)
        self._clock_timer.setInterval(200)

        set_language(settings.language)
        self.setWindowTitle(tr("app.window_title"))
        self.resize(1480, 940)
        self.setMinimumSize(1080, 760)
        self.setStyleSheet(APP_STYLE)

        self.board = chess.Board()
        self.board_view = BoardView(board=self.board)
        self.eval_bar = EvalBar()
        self.controller = GameController(
            self.settings, self.board_view, parent=self, board=self.board
        )
        self.analysis_service = AnalysisService(
            self.settings, self.settings.analysis_profile, parent=self
        )
        self.hint_service = AnalysisService(
            self.settings, self.settings.analysis_profile, parent=self
        )

        self._build_ui()
        self.toast = ToastBanner(self)
        self._build_menu()
        self._connect_signals()
        self._refresh_all_combos()
        if not self._restore_autosave():
            self.start_new_game()
        self._clock_timer.timeout.connect(self._on_clock_tick)
        self._clock_timer.start()
        QTimer.singleShot(500, self._check_engine_on_startup)

    # ------------------------------------------------------------------ UI
    def _build_ui(self) -> None:
        central = QWidget()
        self.setCentralWidget(central)
        root = QHBoxLayout(central)
        root.setContentsMargins(14, 12, 14, 12)
        root.setSpacing(12)

        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.setChildrenCollapsible(False)
        root.addWidget(splitter)

        # ------------------------------------------------------------ left
        left = QWidget()
        left_layout = QVBoxLayout(left)
        left_layout.setContentsMargins(0, 0, 0, 0)
        left_layout.setSpacing(10)

        title_row = QHBoxLayout()
        title = QLabel(tr("app.name"))
        title.setObjectName("Title")
        subtitle = QLabel(tr("app.subtitle"))
        subtitle.setObjectName("Subtitle")
        title_row.addWidget(title)
        title_row.addSpacing(12)
        title_row.addWidget(subtitle)
        title_row.addStretch(1)
        left_layout.addLayout(title_row)

        self.top_clock_face = ClockFace()
        left_layout.addWidget(self.top_clock_face)

        board_row = QHBoxLayout()
        board_row.setSpacing(8)
        board_row.addWidget(self.eval_bar)
        board_row.addWidget(self.board_view, 1)
        left_layout.addLayout(board_row, 1)

        self.bottom_clock_face = ClockFace()
        left_layout.addWidget(self.bottom_clock_face)

        status_card = QFrame()
        status_card.setObjectName("Card")
        status_layout = QHBoxLayout(status_card)
        status_layout.setContentsMargins(14, 10, 14, 10)
        status_layout.setSpacing(12)
        self.turn_label = QLabel(tr("status.turn", side=tr("side.white")))
        self.turn_label.setStyleSheet("font-size:16px; font-weight:700;")
        self.thinking_label = QLabel("")
        self.thinking_label.setStyleSheet("color:#8b93a5;")
        self.busy_bar = QProgressBar()
        self.busy_bar.setRange(0, 0)
        self.busy_bar.setFixedWidth(90)
        self.busy_bar.setFixedHeight(8)
        self.busy_bar.setTextVisible(False)
        self.busy_bar.hide()
        status_layout.addWidget(self.turn_label)
        status_layout.addWidget(self.thinking_label, 1)
        status_layout.addWidget(self.busy_bar)
        left_layout.addWidget(status_card)

        self.error_label = QLabel("")
        self.error_label.setWordWrap(True)
        self.error_label.setStyleSheet("color:#fca5a5;")
        self.error_label.hide()
        left_layout.addWidget(self.error_label)

        # ----------------------------------------------------------- right
        right = QWidget()
        right.setObjectName("SidePanel")
        right.setMinimumWidth(470)
        right_layout = QVBoxLayout(right)
        right_layout.setContentsMargins(0, 0, 0, 0)
        right_layout.setSpacing(8)

        # FEN strip, always visible.
        fen_card = QFrame()
        fen_card.setObjectName("Card")
        fen_layout = QHBoxLayout(fen_card)
        fen_layout.setContentsMargins(12, 8, 12, 8)
        fen_layout.setSpacing(8)
        fen_label = QLabel(tr("common.fen"))
        fen_label.setStyleSheet("font-weight:700; color:#aeb6c7;")
        self.fen_edit = QLabel()
        self.fen_edit.setWordWrap(True)
        self.fen_edit.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
            | Qt.TextInteractionFlag.TextSelectableByKeyboard
        )
        self.fen_edit.setSizePolicy(
            QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred
        )
        self.fen_edit.setMinimumWidth(0)
        self.fen_edit.setStyleSheet(
            "font-family:'JetBrains Mono','DejaVu Sans Mono',monospace;"
            "font-size:12px; color:#cfd4df;"
        )
        self.copy_fen_button = QPushButton(tr("button.copy_fen"))
        self.copy_fen_button.clicked.connect(self.copy_fen)
        fen_layout.addWidget(fen_label)
        fen_layout.addWidget(self.fen_edit, 1)
        fen_layout.addWidget(self.copy_fen_button)
        right_layout.addWidget(fen_card)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.side_scroll = scroll
        content = QWidget()
        self.side_layout = QVBoxLayout(content)
        self.side_layout.setContentsMargins(0, 0, 0, 0)
        self.side_layout.setSpacing(8)

        self.game_section = CollapsibleSection(tr("section.game"), expanded=True)
        self.analysis_section = CollapsibleSection(
            tr("section.analysis"), expanded=True
        )
        self.coach_section = CollapsibleSection(tr("section.coach"), expanded=False)
        self.moves_section = CollapsibleSection(tr("section.moves"), expanded=False)

        self._build_game_section(self.game_section)
        self._build_analysis_section(self.analysis_section)
        self._build_coach_section(self.coach_section)
        self._build_moves_section(self.moves_section)
        for section in (
            self.game_section,
            self.analysis_section,
            self.coach_section,
            self.moves_section,
        ):
            self.side_layout.addWidget(section)
        self.side_layout.addStretch(1)
        scroll.setWidget(content)
        right_layout.addWidget(scroll, 1)

        bottom_row = QHBoxLayout()
        settings_button = QPushButton(tr("common.settings"))
        settings_button.clicked.connect(self.open_settings)
        about_button = QPushButton(tr("menu.about"))
        about_button.clicked.connect(self.show_about)
        bottom_row.addWidget(settings_button, 1)
        bottom_row.addWidget(about_button)
        right_layout.addLayout(bottom_row)

        splitter.addWidget(left)
        splitter.addWidget(right)
        splitter.setStretchFactor(0, 3)
        splitter.setStretchFactor(1, 2)
        splitter.setSizes([960, 500])

        self.statusBar().showMessage(tr("app.ready"))
        self.engine_status = QLabel("")
        self.engine_status.setStyleSheet("color:#8b93a5; padding-right:10px;")
        self.statusBar().addPermanentWidget(self.engine_status)

    @staticmethod
    def _make_combo() -> QComboBox:
        combo = QComboBox()
        combo.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
        )
        combo.setMinimumContentsLength(9)
        combo.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        combo.setMinimumWidth(118)
        return combo

    def _build_game_section(self, section: CollapsibleSection) -> None:
        self.game_info_label = QLabel("")
        self.game_info_label.setWordWrap(True)
        self.game_info_label.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
        )
        self.game_info_label.setStyleSheet(
            "color:#cfd4df; background-color:#1c1f26;"
            "border:1px solid #2a2f3a; border-radius:8px; padding:10px;"
        )
        section.body.addWidget(self.game_info_label)

        self.start_button = QPushButton(tr("button.start_game"))
        self.start_button.setObjectName("Primary")
        self.start_button.clicked.connect(self.open_new_game_dialog)
        section.body.addWidget(self.start_button)

        buttons = QHBoxLayout()
        buttons.setSpacing(6)
        self.flip_button = QPushButton(tr("button.flip_board"))
        self.flip_button.clicked.connect(self.flip_board)
        self.undo_button = QPushButton(tr("button.undo"))
        self.undo_button.clicked.connect(self._undo_game)
        self.hint_button = QPushButton(tr("button.hint"))
        self.hint_button.clicked.connect(self.request_hint)
        self.pause_button = QPushButton(tr("button.pause_engines"))
        self.pause_button.clicked.connect(self._toggle_pause)
        self.resign_button = QPushButton(tr("button.resign"))
        self.resign_button.setObjectName("Danger")
        self.resign_button.clicked.connect(self.resign)
        for button in (
            self.flip_button,
            self.undo_button,
            self.hint_button,
            self.pause_button,
            self.resign_button,
        ):
            buttons.addWidget(button)
        section.body.addLayout(buttons)

        self.engine_note = QLabel("")
        self.engine_note.setWordWrap(True)
        self.engine_note.setStyleSheet("color:#8b93a5;")
        section.body.addWidget(self.engine_note)


    def _build_analysis_section(self, section: CollapsibleSection) -> None:
        top = QHBoxLayout()
        top.addWidget(QLabel(tr("label.analysis_engine")))
        self.analysis_combo = self._make_combo()
        top.addWidget(self.analysis_combo, 1)
        section.body.addLayout(top)

        controls = QHBoxLayout()
        self.auto_analyse = QCheckBox(tr("label.live_analysis"))
        self.auto_analyse.setChecked(self.settings.auto_analyse)
        self.auto_analyse.toggled.connect(self._on_auto_analyse_toggled)
        self.show_annotations = QCheckBox(tr("label.show_annotations"))
        self.show_annotations.setToolTip(tr("tooltip.show_annotations"))
        self.show_annotations.setChecked(self.settings.show_annotations)
        self.show_annotations.toggled.connect(self._on_show_annotations_toggled)
        self.analysis_button = QPushButton(tr("button.analyze_now"))
        self.analysis_button.clicked.connect(self.request_analysis)
        controls.addWidget(self.auto_analyse)
        controls.addWidget(self.show_annotations)
        controls.addStretch(1)
        controls.addWidget(self.analysis_button)
        section.body.addLayout(controls)

        eval_row = QHBoxLayout()
        self.eval_label = QLabel("—")
        self.eval_label.setObjectName("EvalLabel")
        self.eval_label.setStyleSheet("font-size:26px;")
        self.depth_label = QLabel("")
        self.depth_label.setStyleSheet("color:#8b93a5;")
        self.analysis_busy = QProgressBar()
        self.analysis_busy.setRange(0, 0)
        self.analysis_busy.setFixedWidth(70)
        self.analysis_busy.setFixedHeight(7)
        self.analysis_busy.setTextVisible(False)
        self.analysis_busy.hide()
        eval_row.addWidget(self.eval_label)
        eval_row.addSpacing(12)
        eval_row.addWidget(self.depth_label)
        eval_row.addStretch(1)
        eval_row.addWidget(self.analysis_busy)
        section.body.addLayout(eval_row)

        self.pv_view = QTextBrowser()
        self.pv_view.setMinimumHeight(72)
        self.pv_view.setMaximumHeight(110)
        self.pv_view.setPlaceholderText(tr("common.pv"))
        section.body.addWidget(self.pv_view)

        self.annotation_label = QLabel("")
        self.annotation_label.setWordWrap(True)
        self.annotation_label.setStyleSheet("color:#8b93a5; font-weight:700;")
        self.annotation_label.setVisible(self.settings.show_annotations)
        section.body.addWidget(self.annotation_label)

        self.annotation_legend = QLabel(tr("annotation.legend"))
        self.annotation_legend.setWordWrap(True)
        self.annotation_legend.setStyleSheet("color:#6f7788; font-size:12px;")
        self.annotation_legend.setVisible(self.settings.show_annotations)
        section.body.addWidget(self.annotation_legend)

        self.analysis_status = QLabel(tr("status.waiting_analysis"))
        self.analysis_status.setWordWrap(True)
        self.analysis_status.setStyleSheet("color:#8b93a5;")
        section.body.addWidget(self.analysis_status)

        self.analysis_combo.currentIndexChanged.connect(
            self._on_analysis_profile_changed
        )

    def _build_coach_section(self, section: CollapsibleSection) -> None:
        top = QHBoxLayout()
        top.addWidget(QLabel(tr("label.coach_model")))
        self.coach_combo = self._make_combo()
        top.addWidget(self.coach_combo, 1)
        section.body.addLayout(top)

        buttons = QHBoxLayout()
        explain = QPushButton(tr("button.explain_position"))
        explain.clicked.connect(lambda: self.ask_coach(""))
        last = QPushButton(tr("button.explain_last_move"))
        last.clicked.connect(self.explain_last_move)
        buttons.addWidget(explain)
        buttons.addWidget(last)
        section.body.addLayout(buttons)

        self.coach_view = QTextBrowser()
        self.coach_view.setMinimumHeight(130)
        self.coach_view.setPlaceholderText(tr("section.coach"))
        section.body.addWidget(self.coach_view)
        self.coach_status = QLabel("")
        self.coach_status.setWordWrap(True)
        self.coach_status.setStyleSheet("color:#8b93a5;")
        section.body.addWidget(self.coach_status)
        self.coach_combo.currentIndexChanged.connect(self._on_coach_profile_changed)

    def _build_moves_section(self, section: CollapsibleSection) -> None:
        replay_row = QHBoxLayout()
        self.replay_first = QPushButton("⏮")
        self.replay_first.setFixedWidth(34)
        self.replay_first.setToolTip(tr("tooltip.replay_first"))
        self.replay_first.clicked.connect(self._replay_first)
        self.replay_prev = QPushButton("◀")
        self.replay_prev.setFixedWidth(34)
        self.replay_prev.setToolTip(tr("tooltip.replay_prev"))
        self.replay_prev.clicked.connect(self._replay_prev)
        self.replay_next = QPushButton("▶")
        self.replay_next.setFixedWidth(34)
        self.replay_next.setToolTip(tr("tooltip.replay_next"))
        self.replay_next.clicked.connect(self._replay_next)
        self.replay_last = QPushButton("⏭")
        self.replay_last.setFixedWidth(34)
        self.replay_last.setToolTip(tr("tooltip.replay_last"))
        self.replay_last.clicked.connect(self._replay_last)
        self.replay_label = QLabel(tr("label.replay_idle", total=0))
        self.replay_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.replay_label.setStyleSheet("color:#8b93a5;")
        self.replay_exit = QPushButton(tr("button.replay_exit"))
        self.replay_exit.clicked.connect(self._exit_replay)
        replay_row.addWidget(self.replay_first)
        replay_row.addWidget(self.replay_prev)
        replay_row.addWidget(self.replay_label, 1)
        replay_row.addWidget(self.replay_next)
        replay_row.addWidget(self.replay_last)
        replay_row.addWidget(self.replay_exit)
        section.body.addLayout(replay_row)

        self.move_table = QTableWidget(0, 3)
        self.move_table.setMinimumHeight(160)
        self.move_table.setEditTriggers(
            QAbstractItemView.EditTrigger.NoEditTriggers
        )
        self.move_table.setSelectionBehavior(
            QAbstractItemView.SelectionBehavior.SelectItems
        )
        self.move_table.setSelectionMode(
            QAbstractItemView.SelectionMode.SingleSelection
        )
        self.move_table.setShowGrid(False)
        self.move_table.setWordWrap(False)
        self.move_table.verticalHeader().setVisible(False)
        self.move_table.verticalHeader().setDefaultSectionSize(26)
        header = self.move_table.horizontalHeader()
        header.setVisible(False)
        header.setHighlightSections(False)
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        self.move_table.cellClicked.connect(self._on_move_cell_clicked)
        section.body.addWidget(self.move_table)

        row = QHBoxLayout()
        copy_pgn = QPushButton(tr("button.copy_pgn"))
        copy_pgn.clicked.connect(self.copy_pgn)
        save_pgn = QPushButton(tr("button.save_pgn"))
        save_pgn.clicked.connect(self.save_pgn)
        row.addWidget(copy_pgn)
        row.addWidget(save_pgn)
        row.addStretch(1)
        section.body.addLayout(row)

    def _build_menu(self) -> None:
        file_menu = self.menuBar().addMenu(tr("menu.file"))
        new_game = QAction(tr("menu.new_game"), self)
        new_game.setShortcut(QKeySequence.StandardKey.New)
        new_game.triggered.connect(self.open_new_game_dialog)
        file_menu.addAction(new_game)
        save = QAction(tr("menu.save_pgn"), self)
        save.triggered.connect(self.save_pgn)
        file_menu.addAction(save)
        settings_action = QAction(tr("common.settings"), self)
        settings_action.triggered.connect(self.open_settings)
        file_menu.addAction(settings_action)
        file_menu.addSeparator()
        quit_action = QAction(tr("menu.quit"), self)
        quit_action.setShortcut(QKeySequence.StandardKey.Quit)
        quit_action.triggered.connect(self.close)
        file_menu.addAction(quit_action)

        game_menu = self.menuBar().addMenu(tr("menu.game"))
        flip = QAction(tr("menu.flip"), self)
        flip.setShortcut("Ctrl+F")
        flip.triggered.connect(self.flip_board)
        game_menu.addAction(flip)
        undo = QAction(tr("menu.undo"), self)
        undo.setShortcut(QKeySequence.StandardKey.Undo)
        undo.triggered.connect(self._undo_game)
        game_menu.addAction(undo)
        hint = QAction(tr("menu.hint"), self)
        hint.setShortcut("Ctrl+H")
        hint.triggered.connect(self.request_hint)
        game_menu.addAction(hint)
        pause = QAction(tr("menu.pause"), self)
        pause.triggered.connect(self._toggle_pause)
        game_menu.addAction(pause)

        help_menu = self.menuBar().addMenu(tr("menu.help"))
        about = QAction(tr("menu.about"), self)
        about.triggered.connect(self.show_about)
        help_menu.addAction(about)

    # ----------------------------------------------------------- connections
    def _connect_signals(self) -> None:
        self.controller.position_changed.connect(self._on_position_changed)
        self.controller.move_made.connect(self._on_move_made)
        self.controller.game_over.connect(self._on_game_over)
        self.controller.thinking_changed.connect(self._on_thinking_changed)
        self.controller.error.connect(self._on_error)
        self.controller.paused_changed.connect(self._on_paused_changed)
        self.controller.clock_changed.connect(self._on_clock_changed)

        self.analysis_service.result_ready.connect(self._on_analysis_result)
        self.analysis_service.evaluation_ready.connect(self._on_evaluation)
        self.analysis_service.failed.connect(self._on_analysis_failed)
        self.analysis_service.busy_changed.connect(self._on_analysis_busy)
        self.hint_service.result_ready.connect(self._on_hint_result)
        self.hint_service.failed.connect(self._on_hint_failed)

    # --------------------------------------------------------------- combos
    def _refresh_all_combos(self) -> None:
        self._refresh_analysis_profiles()
        self._refresh_coach_profiles()
        self._update_game_info()

    def _refresh_analysis_profiles(self) -> None:
        self._loading_combos = True
        try:
            self.analysis_combo.clear()
            for profile in self.settings.uci_profiles:
                self.analysis_combo.addItem(profile.name, profile.id)
            index = self.analysis_combo.findData(self.settings.analysis_profile)
            if index < 0:
                index = 0
            if index >= 0:
                self.analysis_combo.setCurrentIndex(index)
        finally:
            self._loading_combos = False

    def _refresh_coach_profiles(self) -> None:
        self._loading_combos = True
        try:
            self.coach_combo.clear()
            for profile in self.settings.llm_profiles:
                self.coach_combo.addItem(profile.name, profile.id)
            index = self.coach_combo.findData(self.settings.coach_profile)
            if index < 0:
                index = 0
            if index >= 0:
                self.coach_combo.setCurrentIndex(index)
        finally:
            self._loading_combos = False

    # ----------------------------------------------------------- game flow
    def _show_toast(
        self,
        text: str,
        duration_ms: int,
        *,
        kind: str = "info",
        sound: bool = False,
    ) -> None:
        if sound:
            try:
                QApplication.beep()
            except Exception:
                pass
        self.toast.show_message(
            text,
            duration_ms=duration_ms,
            kind=kind,
            anchor=self.board_view,
        )

    # ----------------------------------------------------------- autosave
    def _apply_saved_annotations(
        self, saved_annotations: list[dict | None]
    ) -> None:
        if not saved_annotations:
            return
        changed = False
        for index, tracked in enumerate(self._tracked):
            if index >= len(saved_annotations):
                break
            annotation = annotation_from_dict(saved_annotations[index])
            if annotation is not None:
                tracked.annotation = annotation
                changed = True
        if changed:
            self._refresh_move_table()
            self._update_annotation_label()

    def _restore_autosave(self) -> bool:
        saved = SavedGame.load()
        if saved is None:
            return False
        if saved.board() is None:
            SavedGame.clear()
            return False

        white = saved.white_engine or "human"
        black = saved.black_engine or "human"
        if find_option(self.settings, white) is None:
            white = "human"
        if find_option(self.settings, black) is None:
            black = "human"
        mode = saved.time_mode if saved.time_mode in TIME_MODES else "correspondence"
        realtime = mode == "realtime"
        self.settings.white_engine = white
        self.settings.black_engine = black
        self.settings.time_limit = max(0.01, saved.time_limit)
        self.settings.time_mode = mode
        self.settings.clock_minutes = (
            max(0.0, saved.clock_minutes) if realtime else 0.0
        )
        self.settings.clock_increment = (
            max(0.0, saved.clock_increment) if realtime else 0.0
        )
        self.settings.move_reminder = max(0.0, saved.move_reminder)
        self.settings.start_fen = (
            ""
            if not saved.start_fen or saved.start_fen == chess.STARTING_FEN
            else saved.start_fen
        )
        self.settings.use_profile_params = (
            saved.override_skill is None
            and saved.override_time is None
            and saved.override_depth is None
            and saved.override_reasoning is None
            and saved.override_allow_resign is None
            and saved.white_params is None
            and saved.black_params is None
        )
        if saved.override_skill is not None:
            self.settings.skill_override = saved.override_skill
        if saved.override_time is not None:
            self.settings.time_override = saved.override_time
        if saved.override_depth is not None:
            self.settings.depth_override = saved.override_depth
        if saved.override_reasoning is not None:
            self.settings.reasoning_override = saved.override_reasoning
        if saved.override_allow_resign is not None:
            self.settings.allow_resign_override = saved.override_allow_resign
        self.settings.white_engine_params = (
            saved.white_params.to_dict() if saved.white_params is not None else None
        )
        self.settings.black_engine_params = (
            saved.black_params.to_dict() if saved.black_params is not None else None
        )
        self.settings.setup_preset = (
            time_preset_key(saved.clock_minutes, saved.clock_increment)
            if realtime
            else "custom"
        )
        self._refresh_all_combos()

        self._latest_analysis = None
        self._analysis_fen = None
        self._analysis_request_fen = None
        self._hint_fen = None
        self._tracked = []
        self._position_evals = {}
        self._game_finished = False
        self._game_over_text = ""
        self._move_started_at = time.monotonic()
        self._reminder_warned = False
        self.board_view.clear_hint()
        self.eval_bar.clear()
        self.eval_label.setText("—")
        self.depth_label.setText("")
        self.annotation_label.setText("")
        self.pv_view.clear()
        self.coach_view.clear()
        self.coach_status.setText("")
        self.analysis_status.setText(tr("status.waiting_analysis"))
        self.error_label.hide()
        self.toast.hide()

        self.board_view.set_flipped(saved.flipped)
        self.eval_bar.set_flipped(saved.flipped)
        if not self.controller.restore_game(saved):
            SavedGame.clear()
            return False
        self._apply_saved_annotations(saved.annotations)
        self._set_setup_locked(True)
        self._update_board_outcome_badge(self.board)
        self._update_engine_note()
        self._update_game_info()
        self._update_clock_display()
        self._update_resign_button()
        self.statusBar().showMessage(tr("status.game_restored"), 5000)
        return True

    def _save_autosave(self) -> None:
        try:
            self._sync_move_tracking()
        except Exception:  # noqa: BLE001 - never block closing
            pass
        clock = self.controller.clock
        paused = (
            self._replay_was_paused
            if self._replay_active
            else self.controller.paused
        )
        SavedGame(
            start_fen=self.board.root().fen(),
            moves=[move.uci() for move in self.board.move_stack],
            white_engine=self.controller.players.get(
                chess.WHITE, self.settings.white_engine
            ),
            black_engine=self.controller.players.get(
                chess.BLACK, self.settings.black_engine
            ),
            time_mode=self.settings.time_mode,
            clock_minutes=clock.minutes,
            clock_increment=clock.increment,
            white_ms=clock.remaining_ms(chess.WHITE),
            black_ms=clock.remaining_ms(chess.BLACK),
            clock_turn="white" if clock.turn == chess.WHITE else "black",
            clock_running=clock.running,
            paused=paused,
            move_reminder=self.settings.move_reminder,
            time_limit=self.settings.time_limit,
            override_skill=self.controller.skill_level,
            override_time=self.controller.override_time,
            override_depth=self.controller.override_depth,
            override_reasoning=self.controller.override_reasoning,
            override_allow_resign=self.controller.override_allow_resign,
            white_params=self.controller.white_params,
            black_params=self.controller.black_params,
            game_over_text=self._game_over_text,
            flipped=self.board_view.flipped,
            annotations=[
                annotation_to_dict(item.annotation) for item in self._tracked
            ],
        ).save()

    def _setup_from_controls(self) -> GameSetup:
        mode = (
            self.settings.time_mode
            if self.settings.time_mode in TIME_MODES
            else "correspondence"
        )
        white_params = (
            EngineParams.from_dict(self.settings.white_engine_params)
            if self.settings.white_engine_params
            else None
        )
        black_params = (
            EngineParams.from_dict(self.settings.black_engine_params)
            if self.settings.black_engine_params
            else None
        )
        return GameSetup(
            white_engine=self.settings.white_engine or "human",
            black_engine=self.settings.black_engine or "human",
            time_limit=self.settings.time_limit,
            time_mode=mode,
            clock_minutes=self.settings.clock_minutes,
            clock_increment=self.settings.clock_increment,
            move_reminder=self.settings.move_reminder,
            start_fen=self.settings.start_fen,
            override_skill=self.settings.skill_override,
            override_time=self.settings.time_override,
            override_depth=self.settings.depth_override,
            override_reasoning=self.settings.reasoning_override,
            override_allow_resign=self.settings.allow_resign_override,
            white_params=white_params,
            black_params=black_params,
        )

    def open_new_game_dialog(self) -> None:
        if self._replay_active:
            self._exit_replay(resume=False, refresh=False)
        dialog = GameSetupDialog(self.settings, self)
        if dialog.exec() != GameSetupDialog.DialogCode.Accepted:
            return
        self.start_new_game(dialog.setup())

    def _set_setup_locked(self, locked: bool) -> None:
        # The sidebar only shows a read-only summary; configuration changes
        # happen exclusively through the new-game dialog.
        self._setup_locked = locked
        self._update_game_info()
        if locked:
            self.engine_status.setText(tr("status.locked"))
        else:
            self.engine_status.setText("")

    def start_new_game(self, setup: GameSetup | None = None) -> None:
        if self._replay_active:
            self._exit_replay(resume=False, refresh=False)
        if setup is None:
            setup = self._setup_from_controls()
        white = setup.white_engine or "human"
        black = setup.black_engine or "human"
        if find_option(self.settings, white) is None:
            white = "human"
        if find_option(self.settings, black) is None:
            black = "human"
        mode = setup.time_mode if setup.time_mode in TIME_MODES else "correspondence"
        realtime = mode == "realtime"
        effective_minutes = max(0.0, setup.clock_minutes) if realtime else 0.0
        effective_increment = max(0.0, setup.clock_increment) if realtime else 0.0
        self.settings.white_engine = white
        self.settings.black_engine = black
        self.settings.time_limit = setup.time_limit
        self.settings.time_mode = mode
        self.settings.clock_minutes = effective_minutes
        self.settings.clock_increment = effective_increment
        self.settings.move_reminder = max(0.0, setup.move_reminder)
        self.settings.start_fen = setup.start_fen.strip()
        self.settings.use_profile_params = (
            setup.override_skill is None
            and setup.override_time is None
            and setup.override_depth is None
            and setup.override_reasoning is None
            and setup.override_allow_resign is None
            and setup.white_params is None
            and setup.black_params is None
        )
        if setup.override_skill is not None:
            self.settings.skill_override = setup.override_skill
        if setup.override_time is not None:
            self.settings.time_override = setup.override_time
        if setup.override_depth is not None:
            self.settings.depth_override = setup.override_depth
        if setup.override_reasoning is not None:
            self.settings.reasoning_override = setup.override_reasoning
        if setup.override_allow_resign is not None:
            self.settings.allow_resign_override = setup.override_allow_resign
        self.settings.white_engine_params = (
            setup.white_params.to_dict() if setup.white_params is not None else None
        )
        self.settings.black_engine_params = (
            setup.black_params.to_dict() if setup.black_params is not None else None
        )
        self.settings.setup_preset = (
            time_preset_key(effective_minutes, effective_increment)
            if realtime
            else "custom"
        )
        self.settings.auto_analyse = self.auto_analyse.isChecked()
        self.settings.save()

        self._latest_analysis = None
        self._analysis_fen = None
        self._analysis_request_fen = None
        self._hint_fen = None
        self._tracked = []
        self._position_evals = {}
        self._game_finished = False
        self._game_over_text = ""
        self._move_started_at = time.monotonic()
        self._reminder_warned = False
        self.board_view.clear_hint()
        self.eval_bar.clear()
        self.eval_label.setText("—")
        self.depth_label.setText("")
        self.annotation_label.setText("")
        self.pv_view.clear()
        self.coach_view.clear()
        self.coach_status.setText("")
        self.analysis_status.setText(tr("status.waiting_analysis"))
        self.error_label.clear()
        self.error_label.hide()
        self.toast.hide()
        self._reset_hint_state()

        start_fen = setup.fen() if setup.start_fen.strip() else None
        self.controller.new_game(
            white,
            black,
            start_fen,
            override_time=setup.override_time,
            override_skill=setup.override_skill,
            override_depth=setup.override_depth,
            override_reasoning=setup.override_reasoning,
            override_allow_resign=setup.override_allow_resign,
            white_params=setup.white_params,
            black_params=setup.black_params,
            clock_minutes=effective_minutes,
            clock_increment=effective_increment,
        )
        self._set_setup_locked(True)
        self.eval_bar.set_flipped(self.board_view.flipped)
        self._update_board_outcome_badge(self.board)
        self._update_engine_note()
        self._update_game_info()
        self._update_clock_display()
        self._update_resign_button()
        self.statusBar().showMessage(
            tr(
                "status.new_game",
                white=engine_name(self.settings, white),
                black=engine_name(self.settings, black),
            ),
            5000,
        )
        self._schedule_live_analysis(delay=120)

    def flip_board(self) -> None:
        flipped = not self.board_view.flipped
        self.board_view.set_flipped(flipped)
        self.eval_bar.set_flipped(flipped)
        self._update_clock_display()

    def _toggle_pause(self) -> None:
        if self._replay_active:
            return
        if self.controller.paused:
            self.controller.resume_engines()
        else:
            self.controller.stop_engines()

    def _undo_game(self) -> None:
        if self._replay_active:
            self._exit_replay()
        self.controller.undo()

    # ------------------------------------------------------ clock / reminder
    def _on_clock_changed(self) -> None:
        self._update_clock_display()

    def _update_clock_display(self) -> None:
        clock = self.controller.clock
        if not clock.enabled:
            if hasattr(self, "top_clock_face"):
                self.top_clock_face.clear_state()
                self.bottom_clock_face.clear_state()
            return
        # Top/bottom follow the board orientation (as in Lichess).
        top_color = chess.WHITE if self.board_view.flipped else chess.BLACK
        bottom_color = not top_color
        for color, face in (
            (top_color, self.top_clock_face),
            (bottom_color, self.bottom_clock_face),
        ):
            side_name = (
                tr("side.white") if color == chess.WHITE else tr("side.black")
            )
            eid = self.controller.players.get(color, "human")
            player_text = tr(
                "status.clock_player",
                side=side_name,
                name=engine_name(self.settings, eid),
            )
            active = clock.running and clock.turn == color
            face.set_state(
                player_text,
                clock.remaining_ms(color),
                active=active,
            )

    def _on_clock_tick(self) -> None:
        if self._replay_active or self._game_finished or self.controller.paused:
            return
        if self.board.is_game_over():
            return
        clock = self.controller.clock
        if clock.enabled:
            flagged = clock.flagged()
            if flagged is not None:
                self.controller.flag_fall(flagged)
                self._update_clock_display()
                return
            self._update_clock_display()
        self._check_move_reminder()

    def _check_move_reminder(self) -> None:
        limit = self.settings.move_reminder
        if limit <= 0 or self._reminder_warned:
            return
        elapsed = time.monotonic() - self._move_started_at
        if elapsed >= limit:
            self._reminder_warned = True
            self._show_toast(
                tr("status.move_reminder", seconds=elapsed, limit=limit),
                3000,
                kind="warning",
                sound=True,
            )

    # --------------------------------------------------------------- replay
    def _set_game_controls_enabled(self, enabled: bool) -> None:
        for widget in (
            self.start_button,
            self.undo_button,
            self.hint_button,
            self.pause_button,
            self.resign_button,
            self.auto_analyse,
            self.analysis_button,
            self.analysis_combo,
        ):
            widget.setEnabled(enabled)
        if enabled:
            finished = self._game_finished or self.board.is_game_over()
            self.undo_button.setEnabled(bool(self.board.move_stack))
            self.hint_button.setEnabled(not finished)
            self.pause_button.setEnabled(not finished)
        self._update_resign_button()

    def _board_at_ply(self, ply: int) -> chess.Board:
        replay = self.board.root().copy(stack=False)
        for move in self.board.move_stack[:ply]:
            replay.push(move)
        return replay

    def _enter_replay(self, ply: int | None = None) -> None:
        total = len(self.board.move_stack)
        if total == 0:
            return
        target = total if ply is None else max(0, min(ply, total))
        if not self._replay_active:
            self._replay_was_paused = self.controller.paused
            self.controller.stop_engines()
            self._replay_active = True
            self.board_view.clear_hint()
            self._reset_hint_state()
            self._set_game_controls_enabled(False)
        self._show_replay_ply(target)

    def _show_replay_ply(self, ply: int) -> None:
        total = len(self.board.move_stack)
        self._replay_ply = max(0, min(ply, total))
        board = self._board_at_ply(self._replay_ply)
        self.board_view.set_board(board)
        self.board_view.set_input_enabled(False)

        if self._replay_ply > 0 and self._replay_ply <= len(self._tracked):
            tracked = self._tracked[self._replay_ply - 1]
            self.board_view.set_replay_overlay(tracked.move, tracked.capture_square)
            self._set_annotation_label(tracked)
            self._show_replay_status(tracked)
        else:
            self.board_view.clear_replay_overlay()
            self._set_annotation_label(None)
            self.statusBar().showMessage(tr("status.replay_start"), 0)

        self.fen_edit.setText(board.fen())
        self.fen_edit.setToolTip(board.fen())
        self.turn_label.setText(tr("status.replay_mode"))
        self.thinking_label.setText("")
        self.busy_bar.hide()
        self._update_board_outcome_badge(board)
        self._clear_analysis_for_replay()
        self.replay_label.setText(
            tr("label.replay", ply=self._replay_ply, total=total)
        )
        self._sync_move_selection(self._replay_ply)
        self._update_replay_controls()

    def _show_replay_status(self, tracked: TrackedMove) -> None:
        ply = self._replay_ply
        number = (ply + 1) // 2
        dots = "." if ply % 2 == 1 else "..."
        move_text = f"{number}{dots} {tracked.san}"
        if tracked.captured is not None:
            color = (
                tr("piece.color.white")
                if tracked.captured.color == chess.WHITE
                else tr("piece.color.black")
            )
            self.statusBar().showMessage(
                tr(
                    "status.replay_capture",
                    move=move_text,
                    color=color,
                    piece=self._piece_label(tracked.captured),
                ),
                0,
            )
        else:
            self.statusBar().showMessage(
                tr("status.replay_move", move=move_text), 0
            )

    @staticmethod
    def _piece_label(piece: chess.Piece) -> str:
        return tr(
            {
                chess.PAWN: "piece.pawn",
                chess.KNIGHT: "piece.knight",
                chess.BISHOP: "piece.bishop",
                chess.ROOK: "piece.rook",
                chess.QUEEN: "piece.queen",
                chess.KING: "piece.king",
            }.get(piece.piece_type, "piece.pawn")
        )

    def _clear_analysis_for_replay(self) -> None:
        self.eval_bar.clear()
        self.eval_label.setText("—")
        self.depth_label.setText("")
        self.pv_view.clear()
        self.analysis_busy.hide()
        self.analysis_status.setText(tr("status.replay_mode"))
        self.analysis_status.setStyleSheet("color:#8b93a5;")

    def _update_board_outcome_badge(self, board: chess.Board) -> None:
        outcome = board.outcome()
        if outcome is None:
            self.board_view.set_outcome_badge(None)
        elif outcome.winner is not None:
            # ``#`` sits on the top-right corner of the mated king.
            king = board.king(board.turn)
            self.board_view.set_outcome_badge("#", [] if king is None else king)
        else:
            # A draw marks both kings.
            kings = [
                square
                for square in (board.king(chess.WHITE), board.king(chess.BLACK))
                if square is not None
            ]
            self.board_view.set_outcome_badge("=", kings)

    def _sync_move_selection(self, ply: int) -> None:
        self._syncing_move_table = True
        try:
            if ply <= 0 or self.move_table.rowCount() == 0:
                self.move_table.clearSelection()
                self.move_table.setCurrentCell(-1, -1)
                return
            row = (ply - 1) // 2
            column = 1 if ply % 2 == 1 else 2
            item = self.move_table.item(row, column)
            if item is None:
                return
            self.move_table.setCurrentCell(row, column)
            self.move_table.scrollToItem(
                item, QAbstractItemView.ScrollHint.EnsureVisible
            )
        finally:
            self._syncing_move_table = False

    def _on_move_cell_clicked(self, row: int, column: int) -> None:
        if self._syncing_move_table or row < 0 or column <= 0:
            return
        if self.move_table.item(row, column) is None:
            return
        total = len(self.board.move_stack)
        # Column 1 is White's move, column 2 is Black's move.
        ply = min(row * 2 + column, total)
        if ply <= 0:
            return
        if self._replay_active and self._replay_ply == ply:
            return
        self._enter_replay(ply)

    def _replay_first(self) -> None:
        self._enter_replay(0)

    def _replay_prev(self) -> None:
        start = self._replay_ply if self._replay_active else len(self.board.move_stack)
        self._enter_replay(start - 1)

    def _replay_next(self) -> None:
        start = self._replay_ply if self._replay_active else len(self.board.move_stack)
        self._enter_replay(start + 1)

    def _replay_last(self) -> None:
        self._enter_replay(len(self.board.move_stack))

    def _update_replay_controls(self) -> None:
        total = len(self.board.move_stack)
        active = self._replay_active
        at_start = active and self._replay_ply <= 0
        at_end = active and self._replay_ply >= total
        self.replay_first.setEnabled(total > 0 and not at_start)
        self.replay_prev.setEnabled(total > 0 and not at_start)
        self.replay_next.setEnabled(total > 0 and not at_end)
        self.replay_last.setEnabled(total > 0 and not at_end)
        self.replay_exit.setEnabled(active)
        if active:
            self.replay_label.setText(
                tr("label.replay", ply=self._replay_ply, total=total)
            )
        else:
            self.replay_label.setText(tr("label.replay_idle", total=total))

    def _exit_replay(self, *, resume: bool = True, refresh: bool = True) -> None:
        if not self._replay_active:
            return
        self._replay_active = False
        self._replay_ply = 0
        self.board_view.clear_replay_overlay()
        self.board_view.set_board(self.board)
        self._set_game_controls_enabled(True)
        self._update_board_outcome_badge(self.board)
        if resume:
            if self._game_finished or self.board.is_game_over():
                self.board_view.set_input_enabled(False)
                self.pause_button.setEnabled(False)
            else:
                if self._replay_was_paused:
                    self.board_view.set_input_enabled(True)
                else:
                    # Re-enable the human side immediately; the engine side is
                    # locked again by the controller's next scheduled move.
                    if self.controller.players.get(self.board.turn) == "human":
                        self.board_view.set_input_enabled(True)
                    self.controller.resume_engines()
            self._on_paused_changed(self.controller.paused)
        if refresh:
            self._on_position_changed(preserve_finished=True)
            self.statusBar().showMessage(tr("status.replay_exit"), 4000)
        self._replay_was_paused = False
        self._reset_hint_state()

    def _on_paused_changed(self, paused: bool) -> None:
        self.pause_button.setText(
            tr("button.resume_engines") if paused else tr("button.pause_engines")
        )
        if paused:
            self.thinking_label.setText(tr("status.paused"))
        else:
            self.thinking_label.setText("")

    # --------------------------------------------------------------- actions
    def request_analysis(self) -> None:
        if self._replay_active or self.board.is_game_over():
            return
        profile = self.settings.uci_profile(self.analysis_combo.currentData())
        if profile is None:
            self.analysis_status.setText(tr("status.engine_missing"))
            return
        if not profile.resolved_path():
            self.analysis_status.setText(tr("status.engine_missing"))
            self.analysis_status.setStyleSheet("color:#fca5a5;")
            return
        self._analysis_request_fen = self.board.fen()
        self.analysis_status.setText(tr("status.analyzing"))
        self.analysis_status.setStyleSheet("color:#8b93a5;")
        self.analysis_service.request(self.board)

    def _schedule_live_analysis(self, delay: int = 250) -> None:
        if (
            self._replay_active
            or not self.auto_analyse.isChecked()
            or self.board.is_game_over()
        ):
            return
        self._analysis_debounce += 1
        token = self._analysis_debounce

        def fire() -> None:
            if token != self._analysis_debounce:
                return
            if not self.auto_analyse.isChecked():
                return
            self.request_analysis()

        QTimer.singleShot(delay, fire)

    def _reset_hint_state(self) -> None:
        self._hint_fen = None
        if not hasattr(self, "hint_button"):
            return
        self.hint_button.setText(tr("button.hint"))
        self.hint_button.setEnabled(
            not self._replay_active and not self.board.is_game_over()
        )

    def request_hint(self) -> None:
        if self._replay_active or self.board.is_game_over():
            return
        profile = self.settings.uci_profile(self.hint_service.profile_id)
        if profile is None or not profile.resolved_path():
            self._on_error(tr("status.engine_missing"))
            return
        self.hint_button.setEnabled(False)
        self.hint_button.setText(tr("status.hint_button_busy"))
        self._hint_fen = self.board.fen()
        self.hint_service.request(
            self.board, time_limit=max(0.6, self.settings.time_limit)
        )

    def _on_hint_result(self, result: object) -> None:
        self.hint_button.setEnabled(True)
        self.hint_button.setText(tr("button.hint"))
        if not isinstance(result, EngineResult) or result.move is None:
            self._reset_hint_state()
            return
        if self._hint_fen != self.board.fen():
            self._reset_hint_state()
            return
        self.board_view.set_hint(result.move)
        try:
            san = self.board.san(result.move)
        except (ValueError, AssertionError):
            san = result.move.uci()
        self.statusBar().showMessage(
            tr("status.hint", san=san, score=result.score_text()), 8000
        )

    def _on_hint_failed(self, message: str) -> None:
        if self._replay_active or self._hint_fen is None:
            return
        if self._hint_fen != self.board.fen():
            return
        self.hint_button.setEnabled(True)
        self.hint_button.setText(tr("button.hint"))
        self._on_error(message)

    def copy_fen(self) -> None:
        QApplication.clipboard().setText(self.fen_edit.text() or self.board.fen())
        self.statusBar().showMessage(tr("status.fen_copied"), 2500)

    def _pgn_text(self) -> str:
        self._sync_move_tracking()
        game = chess.pgn.Game.from_board(self.board)
        game.headers["Event"] = __app_name__
        game.headers["Date"] = dt.date.today().strftime("%Y.%m.%d")
        game.headers["White"] = self._player_label(chess.WHITE)
        game.headers["Black"] = self._player_label(chess.BLACK)
        result = self.board.outcome()
        if result is None:
            game.headers["Result"] = "*"
        elif result.winner == chess.WHITE:
            game.headers["Result"] = "1-0"
        elif result.winner == chess.BLACK:
            game.headers["Result"] = "0-1"
        else:
            game.headers["Result"] = "1/2-1/2"
        apply_pgn_annotations(
            game, [item.annotation for item in self._tracked]
        )
        return pgn_to_text(game)

    def copy_pgn(self) -> None:
        QApplication.clipboard().setText(self._pgn_text())
        self.statusBar().showMessage(tr("common.copied"), 2500)

    def save_pgn(self) -> None:
        default = str(
            self._documents_dir()
            / f"chess-studio-{dt.datetime.now():%Y%m%d-%H%M}.pgn"
        )
        filename, _ = QFileDialog.getSaveFileName(
            self, tr("button.save_pgn"), default, "PGN (*.pgn)"
        )
        if not filename:
            return
        try:
            Path(filename).write_text(self._pgn_text() + "\n", encoding="utf-8")
        except OSError as exc:
            self._on_error(f"{tr('error.save_failed')}: {exc}")
            return
        self.statusBar().showMessage(f"{tr('common.saved')}: {filename}", 5000)

    @staticmethod
    def _documents_dir() -> Path:
        documents = Path.home() / "Documents"
        return documents if documents.is_dir() else Path.home()

    def _update_resign_button(self) -> None:
        if not hasattr(self, "resign_button"):
            return
        has_human = any(
            eid == "human" for eid in self.controller.players.values()
        )
        finished = self._game_finished or self.board.is_game_over()
        self.resign_button.setEnabled(
            has_human and not finished and not self._replay_active
        )

    def resign(self) -> None:
        if self._replay_active or self._game_finished or self.board.is_game_over():
            return
        human_sides = [
            color for color, eid in self.controller.players.items() if eid == "human"
        ]
        if not human_sides:
            return
        color = human_sides[0] if len(human_sides) == 1 else self.board.turn
        side = tr("side.white") if color == chess.WHITE else tr("side.black")
        box = QMessageBox(self)
        box.setWindowTitle(tr("game_over.resign_title"))
        box.setText(tr("game_over.resign_confirm", side=side))
        yes = box.addButton(tr("common.yes"), QMessageBox.ButtonRole.AcceptRole)
        no = box.addButton(tr("common.no"), QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(no)
        box.exec()
        if box.clickedButton() is yes:
            self.controller.resign(color)

    # -------------------------------------------------------------- callbacks
    def _on_position_changed(self, preserve_finished: bool = False) -> None:
        if self._replay_active:
            return
        self._reset_hint_state()
        self._move_started_at = time.monotonic()
        self._reminder_warned = False
        board = self.board
        self._sync_move_tracking()
        if not preserve_finished:
            self._game_finished = board.is_game_over()
            if not self._game_finished:
                self._game_over_text = ""
        side = tr("side.white") if board.turn == chess.WHITE else tr("side.black")
        eid = self.controller.players.get(board.turn, "human")
        parts = [tr("status.turn", side=side)]
        if eid == "human":
            parts.append(tr("status.your_turn"))
        else:
            parts.append(engine_name(self.settings, eid))
        if board.is_check():
            parts.append(tr("status.check"))
        self.turn_label.setText(" · ".join(parts))
        finished = self._game_finished or board.is_game_over()
        self.undo_button.setEnabled(bool(board.move_stack))
        self.hint_button.setEnabled(not finished)
        self.pause_button.setEnabled(not finished)
        self.fen_edit.setText(board.fen())
        self.fen_edit.setToolTip(board.fen())
        self.engine_status.setText("")
        self._refresh_move_table()
        self._update_annotation_label()

        self._latest_analysis = None
        self._analysis_fen = None
        self._analysis_request_fen = None
        self.eval_bar.clear()
        self.eval_label.setText("—")
        self.depth_label.setText("")
        self.pv_view.clear()
        if board.is_game_over():
            self.analysis_status.setText(tr("status.analysis_disabled"))
        elif self.auto_analyse.isChecked():
            self.analysis_status.setText(tr("status.waiting_analysis"))
            self._schedule_live_analysis()
        else:
            self.analysis_status.setText(tr("status.analysis_disabled"))
        self._update_engine_note()
        self._update_board_outcome_badge(board)
        self._update_clock_display()
        self._update_resign_button()
        if self._game_finished and self._game_over_text:
            self.turn_label.setText(self._game_over_text)

    def _on_move_made(self, move: chess.Move, interactive: bool) -> None:
        if self._replay_active:
            return
        self._move_started_at = time.monotonic()
        self._reminder_warned = False
        self._sync_move_tracking()
        self._refresh_move_table()
        self._update_annotation_label()
        self.board_view.clear_hint()
        self._schedule_live_analysis(delay=280)

    def _on_game_over(self, text: str) -> None:
        self._game_finished = True
        self._game_over_text = text
        self._update_board_outcome_badge(self.board)
        self.hint_button.setEnabled(False)
        self.pause_button.setEnabled(False)
        self.turn_label.setText(text)
        self.thinking_label.setText("")
        self.busy_bar.hide()
        self.statusBar().showMessage(tr("status.game_over", text=text), 10000)
        self.analysis_status.setText(tr("status.analysis_disabled"))
        self._update_clock_display()
        self._update_resign_button()
        self._refresh_move_table()

    def _on_thinking_changed(self, active: bool, text: str) -> None:
        self.thinking_label.setText(text)
        self.busy_bar.setVisible(active)
        if active:
            self.pause_button.setText(tr("button.pause_engines"))
        self._update_engine_note()

    def _on_error(self, message: str) -> None:
        self.error_label.setText(message)
        self.error_label.show()
        self.statusBar().showMessage(message.splitlines()[0][:140], 8000)

    def _on_auto_analyse_toggled(self, checked: bool) -> None:
        self.settings.auto_analyse = checked
        self.settings.save()
        if checked and not self._replay_active:
            self.request_analysis()
        elif not checked:
            self.analysis_status.setText(tr("status.analysis_disabled"))

    def _on_show_annotations_toggled(self, checked: bool) -> None:
        self.settings.show_annotations = checked
        self.settings.save()
        self.annotation_label.setVisible(checked)
        self.annotation_legend.setVisible(checked)
        self._refresh_move_table()
        if self._replay_active and 0 < self._replay_ply <= len(self._tracked):
            self._set_annotation_label(self._tracked[self._replay_ply - 1])
        else:
            self._update_annotation_label()

    def _on_analysis_profile_changed(self, _index: int) -> None:
        if self._loading_combos:
            return
        profile_id = self.analysis_combo.currentData()
        if not profile_id:
            return
        self.settings.analysis_profile = profile_id
        self.settings.save()
        self.analysis_service.set_profile(profile_id)
        self.hint_service.set_profile(profile_id)
        self._analysis_request_fen = None
        if not self._replay_active:
            self.request_analysis()

    def _on_coach_profile_changed(self, _index: int) -> None:
        if self._loading_combos:
            return
        profile_id = self.coach_combo.currentData()
        if profile_id:
            self.settings.coach_profile = profile_id
            self.settings.save()

    # -------------------------------------------------------------- analysis
    def _on_evaluation(self, result: object) -> None:
        """Remember every analysis so moves can be annotated retrospectively."""
        if not isinstance(result, EngineResult) or not result.fen:
            return
        self._position_evals[result.fen] = result
        self._annotate_available_moves()

    def _annotate_available_moves(self) -> None:
        changed = False
        for tracked in self._tracked:
            if tracked.annotation is not None:
                continue
            before = self._position_evals.get(tracked.before_fen)
            after = self._position_evals.get(tracked.after_fen)
            if before is None or after is None:
                continue
            annotation = classify_move(
                before,
                after,
                tracked.mover,
                played=tracked.move,
                best=before.move,
            )
            if annotation is not None:
                tracked.annotation = annotation
                changed = True
        if changed:
            self._refresh_move_table()
            if self._replay_active and 0 < self._replay_ply <= len(self._tracked):
                self._set_annotation_label(self._tracked[self._replay_ply - 1])
            elif not self._replay_active:
                self._update_annotation_label()

    def _sync_move_tracking(self) -> None:
        """Align the annotation list with the board's move stack."""
        previous = {
            (item.before_fen, item.after_fen, item.move.uci()): item.annotation
            for item in self._tracked
            if item.annotation is not None
        }
        replay = self.board.root().copy(stack=False)
        tracked: list[TrackedMove] = []
        for move in self.board.move_stack:
            before_fen = replay.fen()
            mover = replay.turn
            try:
                san = replay.san(move)
            except (ValueError, AssertionError):
                san = move.uci()

            captured = replay.piece_at(move.to_square)
            capture_square = move.to_square if captured is not None else None
            if replay.is_en_passant(move):
                capture_square = (
                    move.to_square - 8 if mover == chess.WHITE else move.to_square + 8
                )
                captured = replay.piece_at(capture_square)

            replay.push(move)
            after_fen = replay.fen()
            outcome = replay.outcome()
            if outcome is None:
                outcome_symbol = ""
            elif outcome.termination == chess.Termination.CHECKMATE:
                outcome_symbol = "#"
            elif outcome.winner is None:
                outcome_symbol = "="
            else:
                outcome_symbol = ""

            tracked.append(
                TrackedMove(
                    before_fen=before_fen,
                    after_fen=after_fen,
                    move=move,
                    mover=mover,
                    annotation=previous.get((before_fen, after_fen, move.uci())),
                    san=san,
                    captured=captured,
                    capture_square=capture_square,
                    outcome_symbol=outcome_symbol,
                )
            )
        self._tracked = tracked

    def _update_annotation_label(self) -> None:
        if not self._tracked:
            self._set_annotation_label(None)
            return
        self._set_annotation_label(self._tracked[-1])

    def _set_annotation_label(self, tracked: TrackedMove | None) -> None:
        self._update_piece_annotation(tracked)
        if not self.show_annotations.isChecked() or tracked is None:
            self.annotation_label.setText("")
            self.annotation_label.setStyleSheet("color:#8b93a5; font-weight:700;")
            return
        annotation = tracked.annotation
        if annotation is None:
            self.annotation_label.setText("")
            self.annotation_label.setStyleSheet("color:#8b93a5; font-weight:700;")
            return
        san = tracked.san or tracked.move.uci()
        detail = ""
        if annotation.delta_cp is not None and abs(annotation.delta_cp) < 1000:
            detail = tr(
                "annotation.detail", delta=f"{annotation.delta_cp / 100:+.2f}"
            )
        self.annotation_label.setText(
            tr(
                "annotation.last",
                san=san,
                symbol=annotation.symbol,
                label=tr(annotation.label_key),
                detail=detail,
            )
        )
        self.annotation_label.setStyleSheet(
            f"color:{self._annotation_color(annotation.category)}; font-weight:700;"
        )

    def _update_piece_annotation(self, tracked: TrackedMove | None) -> None:
        """Draw the move annotation at the bottom-right of the moved piece."""
        annotation = tracked.annotation if tracked is not None else None
        if (
            not self.show_annotations.isChecked()
            or tracked is None
            or annotation is None
            or not annotation.is_notable
        ):
            self.board_view.set_piece_annotation(None)
            return
        self.board_view.set_piece_annotation(
            annotation.symbol,
            self._annotation_color(annotation.category),
            tracked.move.to_square,
        )

    @staticmethod
    def _annotation_color(category: str) -> str:
        return {
            "brilliant": "#34d399",
            "good": "#a3e635",
            "inaccuracy": "#fbbf24",
            "mistake": "#fb923c",
            "blunder": "#f87171",
            "normal": "#8b93a5",
        }.get(category, "#8b93a5")

    def _on_analysis_result(self, result: object) -> None:
        if self._replay_active or not isinstance(result, EngineResult):
            return
        if self._analysis_request_fen != self.board.fen():
            return
        self._latest_analysis = result
        self._analysis_fen = self.board.fen()
        self.eval_label.setText(result.score_text())
        depth = (
            f"{tr('common.depth')} {result.depth}"
            if result.depth is not None
            else f"{tr('common.depth')} —"
        )
        if result.nodes is not None:
            depth += f" · {result.nodes:,} {tr('common.nodes')}"
        self.depth_label.setText(depth)
        self.eval_bar.set_eval(result.cp, result.mate)
        pv = result.pv_san(self.board)
        self.pv_view.setPlainText(" ".join(pv) if pv else "—")
        self.analysis_status.setText(
            tr(
                "status.analysis_engine",
                engine=result.engine_name or tr("engine.uci"),
                score=result.score_text(),
            )
        )
        self.analysis_status.setStyleSheet("color:#8b93a5;")
        self.controller.maybe_auto_resign(result)

    def _on_analysis_failed(self, message: str) -> None:
        if self._replay_active:
            return
        if self._analysis_request_fen != self.board.fen():
            return
        self.analysis_status.setText(message)
        self.analysis_status.setStyleSheet("color:#fca5a5;")

    def _on_analysis_busy(self, busy: bool) -> None:
        self.analysis_busy.setVisible(busy and not self._replay_active)

    # ---------------------------------------------------------------- coach
    def ask_coach(self, question: str) -> None:
        if self._coach_worker is not None:
            self.coach_status.setText(tr("status.coach_thinking"))
            return
        profile_id = self.coach_combo.currentData()
        profile = self.settings.llm_profile(profile_id)
        if profile is None:
            self.coach_status.setText(tr("status.no_llm"))
            return
        self.coach_status.setText(tr("status.coach_thinking"))
        self.coach_view.setPlainText("")
        analysis = self._current_analysis()
        worker = CoachWorker(
            LLMCoach(profile),
            self.board,
            analysis=analysis,
            question=question,
            last_move_san=self.controller.last_move_san(),
            context=self.controller.llm_context(),
            stream=self.settings.stream_coach,
            parent=self,
        )
        worker.answer_ready.connect(self._on_coach_answer)
        worker.chunk.connect(self._on_coach_chunk)
        worker.failed.connect(self._on_coach_failed)
        worker.finished.connect(lambda w=worker: self._on_coach_finished(w))
        self._coach_worker = worker
        worker.start()

    def explain_last_move(self) -> None:
        san = self.controller.last_move_san()
        if not san:
            self.coach_status.setText(tr("status.no_last_move"))
            return
        self.ask_coach(tr("prompt.coach_last_move", san=san))

    def _current_analysis(self) -> EngineResult | None:
        if self._latest_analysis is not None and self._analysis_fen == self.board.fen():
            return self._latest_analysis
        return None

    def _on_coach_chunk(self, text: str) -> None:
        if self._coach_worker is None or not text:
            return
        self.coach_view.insertPlainText(text)
        bar = self.coach_view.verticalScrollBar()
        bar.setValue(bar.maximum())

    def _on_coach_answer(self, text: str) -> None:
        self.coach_view.setPlainText(text.strip())
        self.coach_status.setText("")

    def _on_coach_failed(self, message: str) -> None:
        self.coach_view.setPlainText(message)
        self.coach_status.setText(tr("settings.test_failed"))

    def _on_coach_finished(self, worker: CoachWorker) -> None:
        if worker is self._coach_worker:
            self._coach_worker = None
        worker.deleteLater()

    # ---------------------------------------------------------- startup UCI
    def _check_engine_on_startup(self) -> None:
        if self._startup_checked:
            return
        self._startup_checked = True
        if self.settings.engine_prompt_suppressed:
            return
        if self.settings.any_uci_available():
            return
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Question)
        box.setWindowTitle(tr("startup.no_engine_title"))
        box.setText(tr("startup.no_engine_text"))
        download = box.addButton(
            tr("startup.download"), QMessageBox.ButtonRole.AcceptRole
        )
        own = box.addButton(
            tr("startup.own"), QMessageBox.ButtonRole.ActionRole
        )
        later = box.addButton(
            tr("startup.later"), QMessageBox.ButtonRole.RejectRole
        )
        box.setDefaultButton(later)
        box.exec()
        clicked = box.clickedButton()
        if clicked is download:
            self._start_stockfish_download()
        elif clicked is own:
            # Remember the choice so this prompt is never shown again.
            self.settings.engine_prompt_suppressed = True
            self.settings.save()
            self.open_settings()

    def _start_stockfish_download(self) -> None:
        if self._download_worker is not None:
            return
        self.statusBar().showMessage(tr("startup.downloading"), 0)
        self.engine_status.setText(tr("startup.downloading"))
        worker = CallableWorker(download_stockfish, parent=self)
        worker.result_ready.connect(self._on_download_done)
        worker.failed.connect(self._on_download_failed)
        worker.finished.connect(self._on_download_finished)
        self._download_worker = worker
        worker.start()

    def _on_download_done(self, result: object) -> None:
        path = str(result)
        updated = False
        for profile in self.settings.uci_profiles:
            if not profile.path or not Path(profile.path).expanduser().is_file():
                profile.path = path
                updated = True
        if not updated:
            self.settings.uci_profiles[0].path = path
        self.settings.save()
        self._refresh_all_combos()
        self.analysis_service.reset_engine()
        self.hint_service.reset_engine()
        self.controller.refresh_settings(self.settings)
        self._update_engine_note()
        self._set_setup_locked(self._setup_locked)
        self._update_game_info()
        # Do not start a new game automatically; just announce the install.
        done_text = tr("startup.download_done", path=path)
        self._show_toast(done_text, 5000, kind="success")
        self.statusBar().showMessage(done_text, 5000)

    def _on_download_failed(self, message: str) -> None:
        self._on_error(tr("startup.download_failed", detail=message))
        self.engine_status.setText("")
        self.statusBar().clearMessage()

    def _on_download_finished(self) -> None:
        worker, self._download_worker = self._download_worker, None
        if worker is not None:
            worker.deleteLater()

    # --------------------------------------------------------------- settings
    def open_settings(self) -> None:
        if self._replay_active:
            self._exit_replay()
        old_language = self.settings.language
        dialog = SettingsDialog(self.settings, self)
        if dialog.exec() != SettingsDialog.DialogCode.Accepted:
            return
        self.settings = dialog.settings
        self.settings.save()
        if self.settings.language != old_language:
            set_language(self.settings.language)
            self._reopen_window()
            return
        self._apply_settings()

    def _apply_settings(self) -> None:
        self.controller.refresh_settings(self.settings)
        self.analysis_service.reconfigure(self.settings)
        self.hint_service.reconfigure(self.settings)
        self.auto_analyse.setChecked(self.settings.auto_analyse)
        self.show_annotations.setChecked(self.settings.show_annotations)
        self.annotation_label.setVisible(self.settings.show_annotations)
        self.annotation_legend.setVisible(self.settings.show_annotations)
        self._refresh_all_combos()
        self._set_setup_locked(self._setup_locked)
        self._update_engine_note()
        self._update_game_info()
        self._update_clock_display()
        self.statusBar().showMessage(tr("settings.saved"), 4000)
        self.request_analysis()

    def _reopen_window(self) -> None:
        self._save_autosave()
        self._skip_autosave = True
        new_window = MainWindow(self.settings)
        new_window.show()
        app = QApplication.instance()
        if app is not None:
            app._main_window = new_window  # type: ignore[attr-defined]
        self.close()

    # ---------------------------------------------------------------- helpers
    def _player_label(self, color: bool) -> str:
        eid = self.controller.players.get(color, "human")
        return engine_name(self.settings, eid)

    def _refresh_move_table(self) -> None:
        self._sync_move_tracking()
        show_annotations = self.show_annotations.isChecked()
        rows = (len(self._tracked) + 1) // 2
        self._syncing_move_table = True
        try:
            self.move_table.clearContents()
            self.move_table.setRowCount(rows)
            for index, tracked in enumerate(self._tracked):
                row = index // 2
                column = 1 if index % 2 == 0 else 2
                number = row + 1
                dots = "." if column == 1 else "..."
                san = tracked.san or tracked.move.uci()
                if tracked.outcome_symbol == "=":
                    san = f"{san} ="
                move_text = f"{number}{dots} {san}"

                tip = move_text
                if show_annotations and tracked.annotation is not None:
                    tip = tr(
                        "tooltip.move_annotation",
                        move=tip,
                        label=tr(tracked.annotation.label_key),
                    )
                if tracked.outcome_symbol == "#":
                    tip = tr(
                        "tooltip.move_outcome",
                        move=tip,
                        outcome=tr("annotation.checkmate"),
                    )
                elif tracked.outcome_symbol == "=":
                    tip = tr(
                        "tooltip.move_outcome",
                        move=tip,
                        outcome=tr("annotation.draw"),
                    )

                cell = QTableWidgetItem(san)
                cell.setTextAlignment(
                    Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
                )
                cell.setToolTip(tip)
                self.move_table.setItem(row, column, cell)

                if column == 1:
                    number_cell = QTableWidgetItem(f"{number}.")
                    number_cell.setTextAlignment(
                        Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
                    )
                    number_cell.setForeground(QColor("#8b93a5"))
                    number_cell.setFlags(Qt.ItemFlag.ItemIsEnabled)
                    self.move_table.setItem(row, 0, number_cell)

            target = self._replay_ply if self._replay_active else len(self._tracked)
            self._sync_move_selection(target)
            if self._game_finished and self._game_over_text:
                self._draw_game_over_row(rows)
        finally:
            self._syncing_move_table = False
        self._update_replay_controls()

    def _draw_game_over_row(self, row: int) -> None:
        self.move_table.setRowCount(row + 1)
        item = QTableWidgetItem(self._game_over_text)
        item.setTextAlignment(
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
        )
        self.move_table.setSpan(row, 0, 1, 3)
        self.move_table.setItem(row, 0, item)

    @staticmethod
    def _engine_param_kind(engine_id: str) -> str | None:
        if engine_id.startswith("uci:"):
            return "uci"
        if engine_id.startswith("llm:"):
            return "llm"
        return None

    def _side_param_parts(self, color: bool, engine_id: str) -> list[str]:
        kind = self._engine_param_kind(engine_id)
        if kind is None:
            return []
        params = self.controller.params_for(color)
        parts: list[str] = []
        if kind == "uci":
            if params.skill is not None:
                parts.append(tr("game_info.skill", skill=params.skill))
            if params.depth:
                parts.append(tr("game_info.depth", depth=params.depth))
            if params.time_limit is not None:
                parts.append(
                    tr(
                        "game_info.time_per_move",
                        seconds=f"{params.time_limit:g}",
                    )
                )
            return parts
        if params.skill is not None:
            parts.append(tr("game_info.skill", skill=params.skill))
        if params.reasoning:
            parts.append(
                tr(
                    "game_info.reasoning",
                    reasoning=tr(f"reasoning.{params.reasoning}"),
                )
            )
        if params.allow_resign is not None:
            parts.append(
                tr("game_info.resign_on")
                if params.allow_resign
                else tr("game_info.resign_off")
            )
        return parts

    def _engine_params_summary(self, white: str, black: str) -> list[str]:
        white_parts = self._side_param_parts(chess.WHITE, white)
        black_parts = self._side_param_parts(chess.BLACK, black)
        if white_parts and black_parts:
            return [
                tr("game_info.white_params", params=" · ".join(white_parts)),
                tr("game_info.black_params", params=" · ".join(black_parts)),
            ]
        parts = white_parts or black_parts
        if parts:
            return [tr("game_info.params", params=" · ".join(parts))]
        return []

    def _update_game_info(self) -> None:
        if not hasattr(self, "game_info_label"):
            return
        white = self.controller.players.get(
            chess.WHITE, self.settings.white_engine
        )
        black = self.controller.players.get(
            chess.BLACK, self.settings.black_engine
        )
        lines = [
            tr(
                "game_info.matchup",
                white=engine_name(self.settings, white),
                black=engine_name(self.settings, black),
            )
        ]
        clock = self.controller.clock
        if clock.enabled:
            time_text = tr(
                "game_info.time_clock",
                minutes=clock.minutes,
                increment=clock.increment,
            )
        else:
            time_text = tr("game_info.time_untimed")
        lines.append(tr("game_info.time", time=time_text))
        lines.extend(self._engine_params_summary(white, black))
        self.game_info_label.setText("\n".join(lines))

    def _update_engine_note(self) -> None:
        white = self.controller.players.get(
            chess.WHITE, self.settings.white_engine
        )
        black = self.controller.players.get(
            chess.BLACK, self.settings.black_engine
        )
        missing = False
        for eid in (white, black):
            if eid.startswith("uci:"):
                profile = self.settings.uci_profile(eid.split(":", 1)[1])
                if profile is not None and not profile.resolved_path():
                    missing = True
        self.engine_note.setText(tr("status.engine_missing") if missing else "")
        self.engine_note.setVisible(missing)
        if self._download_worker is not None:
            self.engine_status.setText(tr("startup.downloading"))
        elif self._setup_locked and not self.engine_status.text():
            self.engine_status.setText(tr("status.locked"))
        elif not self._setup_locked:
            self.engine_status.setText("")

    def resizeEvent(self, event) -> None:  # type: ignore[override]
        super().resizeEvent(event)
        toast = getattr(self, "toast", None)
        if toast is not None:
            toast.reposition()

    def show_about(self) -> None:
        box = QMessageBox(self)
        box.setWindowTitle(tr("about.title"))
        box.setTextFormat(Qt.TextFormat.RichText)
        box.setText(tr("about.text"))
        box.addButton(tr("common.close"), QMessageBox.ButtonRole.RejectRole)
        box.exec()

    def closeEvent(self, event) -> None:  # noqa: N802 - Qt API
        if not self._skip_autosave:
            self._save_autosave()
        self.settings.save()
        self.controller.shutdown()
        self.analysis_service.shutdown()
        self.hint_service.shutdown()
        workers = [self._coach_worker] if self._coach_worker else []
        if self._download_worker is not None:
            workers.append(self._download_worker)
        for worker in workers:
            if worker is not None and worker.isRunning():
                worker.requestInterruption()
        for worker in workers:
            if worker is None:
                continue
            try:
                if not worker.wait(1500):
                    worker.terminate()
                    worker.wait(500)
            except Exception:
                pass
        super().closeEvent(event)
