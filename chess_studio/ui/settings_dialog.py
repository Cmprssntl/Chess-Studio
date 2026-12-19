"""Settings dialog with multi-profile UCI and LLM management."""

from __future__ import annotations

import copy
from dataclasses import replace
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from ..config import (
    AppSettings,
    LLMProfile,
    UCIProfile,
    find_stockfish,
    new_id,
    settings_path_for_display,
)
from ..engines.llm import LLMEngine
from ..engines.uci import UCIEngine
from ..game.workers import CallableWorker
from ..i18n import DEFAULT_LANGUAGE, LANGUAGES, tr
from .theme import APP_STYLE

PROVIDERS = (
    ("openai", "llm.provider.openai"),
    ("ollama", "llm.provider.ollama"),
    ("anthropic", "llm.provider.anthropic"),
)


class SettingsDialog(QDialog):
    def __init__(self, settings: AppSettings, parent=None) -> None:
        super().__init__(parent)
        self.settings = copy.deepcopy(settings)
        self.settings.ensure_defaults()
        self._workers: set = set()
        self._last_uci_id: str | None = None
        self._last_llm_id: str | None = None
        self._loading = False

        self.setWindowTitle(tr("settings.title"))
        self.resize(720, 820)
        self.setStyleSheet(APP_STYLE)
        self._build()
        self.stream_coach.setChecked(self.settings.stream_coach)
        self._refresh_uci_combo(self.settings.analysis_profile)
        self._refresh_llm_combo(self.settings.coach_profile)

    # ------------------------------------------------------------------ UI
    def _build(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(12, 12, 12, 12)
        root.setSpacing(10)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        content = QWidget()
        body = QVBoxLayout(content)
        body.setContentsMargins(4, 4, 4, 4)
        body.setSpacing(10)
        scroll.setWidget(content)
        root.addWidget(scroll, 1)

        # ----------------------------------------------------------- general
        general = QGroupBox(tr("section.general"))
        general_form = QFormLayout(general)
        general_form.setLabelAlignment(Qt.AlignmentFlag.AlignRight)
        general_form.setVerticalSpacing(8)

        self.language_combo = QComboBox()
        for code, name in LANGUAGES:
            self.language_combo.addItem(f"{name} ({code})", code)
        index = self.language_combo.findData(self.settings.language)
        if index >= 0:
            self.language_combo.setCurrentIndex(index)
        general_form.addRow(tr("common.language"), self.language_combo)

        self.analysis_combo = QComboBox()
        general_form.addRow(tr("settings.analysis_profile"), self.analysis_combo)
        self.coach_combo = QComboBox()
        general_form.addRow(tr("settings.coach_profile"), self.coach_combo)

        self.stream_coach = QCheckBox(tr("label.stream_coach"))
        self.stream_coach.setToolTip(tr("tooltip.stream_coach"))
        general_form.addRow("", self.stream_coach)

        path_label = QLabel(
            tr("label.config_path", path=settings_path_for_display())
        )
        path_label.setWordWrap(True)
        path_label.setStyleSheet("color:#6f7788; font-size:12px;")
        general_form.addRow("", path_label)
        body.addWidget(general)

        # --------------------------------------------------------------- UCI
        uci_box = QGroupBox(tr("section.uci_profiles"))
        uci_layout = QVBoxLayout(uci_box)
        uci_row = QHBoxLayout()
        self.uci_combo = QComboBox()
        self.uci_combo.currentIndexChanged.connect(self._on_uci_changed)
        add_uci = QPushButton(tr("button.add_profile"))
        add_uci.clicked.connect(self._add_uci)
        del_uci = QPushButton(tr("button.delete_profile"))
        del_uci.clicked.connect(self._delete_uci)
        uci_row.addWidget(self.uci_combo, 1)
        uci_row.addWidget(add_uci)
        uci_row.addWidget(del_uci)
        uci_layout.addLayout(uci_row)

        uci_form = QFormLayout()
        uci_form.setLabelAlignment(Qt.AlignmentFlag.AlignRight)
        uci_form.setVerticalSpacing(8)

        self.uci_name = QLineEdit()
        uci_form.addRow(tr("label.profile_name"), self.uci_name)

        path_row = QHBoxLayout()
        self.uci_path = QLineEdit()
        self.uci_path.setPlaceholderText(tr("settings.path_hint"))
        browse = QPushButton(tr("common.browse"))
        browse.clicked.connect(self._browse_uci)
        detect = QPushButton(tr("common.detect"))
        detect.clicked.connect(self._detect_uci)
        path_row.addWidget(self.uci_path, 1)
        path_row.addWidget(browse)
        path_row.addWidget(detect)
        uci_form.addRow(tr("label.executable"), path_row)

        self.uci_skill = QSpinBox()
        self.uci_skill.setRange(0, 20)
        uci_form.addRow(tr("label.skill"), self.uci_skill)

        self.uci_time = QDoubleSpinBox()
        self.uci_time.setRange(0.05, 30.0)
        self.uci_time.setSingleStep(0.1)
        self.uci_time.setDecimals(2)
        self.uci_time.setSuffix(f" {tr('common.seconds')}")
        uci_form.addRow(tr("label.thinking_time"), self.uci_time)

        self.uci_depth = QSpinBox()
        self.uci_depth.setRange(0, 40)
        self.uci_depth.setSpecialValueText(tr("label.time_based"))
        uci_form.addRow(tr("label.depth"), self.uci_depth)

        self.uci_threads = QSpinBox()
        self.uci_threads.setRange(1, 32)
        uci_form.addRow(tr("label.threads"), self.uci_threads)

        self.uci_hash = QSpinBox()
        self.uci_hash.setRange(16, 8192)
        self.uci_hash.setSingleStep(64)
        self.uci_hash.setSuffix(" MB")
        uci_form.addRow(tr("label.hash"), self.uci_hash)

        self.uci_auto_resign = QSpinBox()
        self.uci_auto_resign.setRange(0, 50)
        self.uci_auto_resign.setSuffix(f" {tr('common.pawns')}")
        self.uci_auto_resign.setSpecialValueText(tr("settings.auto_resign_off"))
        self.uci_auto_resign.setToolTip(tr("tooltip.auto_resign"))
        uci_form.addRow(tr("label.auto_resign"), self.uci_auto_resign)
        uci_layout.addLayout(uci_form)

        test_uci = QPushButton(tr("button.test_engine"))
        test_uci.clicked.connect(self._test_uci)
        uci_layout.addWidget(test_uci)
        self.uci_status = QLabel("")
        self.uci_status.setWordWrap(True)
        self.uci_status.setStyleSheet("color:#8b93a5;")
        uci_layout.addWidget(self.uci_status)
        body.addWidget(uci_box)

        # --------------------------------------------------------------- LLM
        llm_box = QGroupBox(tr("section.llm_profiles"))
        llm_layout = QVBoxLayout(llm_box)
        llm_row = QHBoxLayout()
        self.llm_combo = QComboBox()
        self.llm_combo.currentIndexChanged.connect(self._on_llm_changed)
        add_llm = QPushButton(tr("button.add_profile"))
        add_llm.clicked.connect(self._add_llm)
        del_llm = QPushButton(tr("button.delete_profile"))
        del_llm.clicked.connect(self._delete_llm)
        llm_row.addWidget(self.llm_combo, 1)
        llm_row.addWidget(add_llm)
        llm_row.addWidget(del_llm)
        llm_layout.addLayout(llm_row)

        llm_form = QFormLayout()
        llm_form.setLabelAlignment(Qt.AlignmentFlag.AlignRight)
        llm_form.setVerticalSpacing(8)

        self.llm_name = QLineEdit()
        llm_form.addRow(tr("label.profile_name"), self.llm_name)

        self.llm_provider = QComboBox()
        for value, key in PROVIDERS:
            self.llm_provider.addItem(tr(key), value)
        llm_form.addRow(tr("label.provider"), self.llm_provider)

        self.llm_url = QLineEdit()
        self.llm_url.setPlaceholderText(tr("settings.url_hint"))
        llm_form.addRow(tr("label.base_url"), self.llm_url)

        self.llm_key = QLineEdit()
        self.llm_key.setEchoMode(QLineEdit.EchoMode.Password)
        self.llm_key.setPlaceholderText(tr("settings.key_hint"))
        llm_form.addRow(tr("label.api_key"), self.llm_key)

        self.llm_model = QLineEdit()
        self.llm_model.setPlaceholderText(tr("settings.model_hint"))
        llm_form.addRow(tr("label.model"), self.llm_model)

        self.llm_temp = QDoubleSpinBox()
        self.llm_temp.setRange(0.0, 2.0)
        self.llm_temp.setSingleStep(0.1)
        self.llm_temp.setDecimals(1)
        llm_form.addRow(tr("label.temperature"), self.llm_temp)

        self.llm_timeout = QDoubleSpinBox()
        self.llm_timeout.setRange(5.0, 600.0)
        self.llm_timeout.setSingleStep(5.0)
        self.llm_timeout.setSuffix(f" {tr('common.seconds')}")
        llm_form.addRow(tr("label.timeout"), self.llm_timeout)

        self.llm_retries = QSpinBox()
        self.llm_retries.setRange(0, 3)
        llm_form.addRow(tr("label.retries"), self.llm_retries)

        self.llm_tokens = QSpinBox()
        self.llm_tokens.setRange(16, 8192)
        self.llm_tokens.setSingleStep(64)
        llm_form.addRow(tr("label.max_tokens"), self.llm_tokens)

        self.llm_fallback = QCheckBox(tr("label.fallback"))
        llm_form.addRow("", self.llm_fallback)

        self.llm_reasoning = QComboBox()
        for level in ("unsupported", "off", "on", "low", "high", "max"):
            self.llm_reasoning.addItem(tr(f"reasoning.{level}"), level)
        self.llm_reasoning.setToolTip(tr("tooltip.reasoning"))
        llm_form.addRow(tr("label.reasoning"), self.llm_reasoning)

        self.llm_allow_resign = QCheckBox(tr("label.allow_resign"))
        self.llm_allow_resign.setToolTip(tr("tooltip.allow_resign"))
        llm_form.addRow("", self.llm_allow_resign)
        llm_layout.addLayout(llm_form)

        test_llm = QPushButton(tr("button.test_llm"))
        test_llm.clicked.connect(self._test_llm)
        llm_layout.addWidget(test_llm)
        self.llm_status = QLabel("")
        self.llm_status.setWordWrap(True)
        self.llm_status.setStyleSheet("color:#8b93a5;")
        llm_layout.addWidget(self.llm_status)
        body.addWidget(llm_box)

        root.addWidget(scroll, 1)

        buttons = QHBoxLayout()
        buttons.addStretch(1)
        cancel = QPushButton(tr("common.cancel"))
        cancel.clicked.connect(self.reject)
        save = QPushButton(tr("common.apply"))
        save.setObjectName("Primary")
        save.clicked.connect(self._save)
        buttons.addWidget(cancel)
        buttons.addWidget(save)
        root.addLayout(buttons)

    # --------------------------------------------------------------- combos
    def _refresh_analysis_combo(self) -> None:
        self.analysis_combo.clear()
        for profile in self.settings.uci_profiles:
            self.analysis_combo.addItem(profile.name, profile.id)
        index = self.analysis_combo.findData(self.settings.analysis_profile)
        if index >= 0:
            self.analysis_combo.setCurrentIndex(index)

    def _refresh_coach_combo(self) -> None:
        self.coach_combo.clear()
        for profile in self.settings.llm_profiles:
            self.coach_combo.addItem(profile.name, profile.id)
        index = self.coach_combo.findData(self.settings.coach_profile)
        if index >= 0:
            self.coach_combo.setCurrentIndex(index)

    def _refresh_uci_combo(self, select_id: str | None) -> None:
        self._loading = True
        try:
            self.uci_combo.clear()
            for profile in self.settings.uci_profiles:
                self.uci_combo.addItem(profile.name, profile.id)
            index = self.uci_combo.findData(select_id)
            if index < 0:
                index = 0
            self.uci_combo.setCurrentIndex(index)
        finally:
            self._loading = False
        self._last_uci_id = self.uci_combo.currentData()
        self._load_uci_fields()
        self._refresh_analysis_combo()

    def _refresh_llm_combo(self, select_id: str | None) -> None:
        self._loading = True
        try:
            self.llm_combo.clear()
            for profile in self.settings.llm_profiles:
                self.llm_combo.addItem(profile.name, profile.id)
            index = self.llm_combo.findData(select_id)
            if index < 0:
                index = 0
            self.llm_combo.setCurrentIndex(index)
        finally:
            self._loading = False
        self._last_llm_id = self.llm_combo.currentData()
        self._load_llm_fields()
        self._refresh_coach_combo()

    # --------------------------------------------------------------- fields
    def _uci_profile(self, profile_id: str | None = None) -> UCIProfile | None:
        wanted = profile_id or self.uci_combo.currentData()
        for profile in self.settings.uci_profiles:
            if profile.id == wanted:
                return profile
        return None

    def _llm_profile(self, profile_id: str | None = None) -> LLMProfile | None:
        wanted = profile_id or self.llm_combo.currentData()
        for profile in self.settings.llm_profiles:
            if profile.id == wanted:
                return profile
        return None

    def _load_uci_fields(self) -> None:
        profile = self._uci_profile()
        if profile is None:
            return
        self.uci_name.setText(profile.name)
        self.uci_path.setText(profile.path)
        self.uci_skill.setValue(profile.skill_level)
        self.uci_time.setValue(profile.time_limit)
        self.uci_depth.setValue(profile.depth)
        self.uci_threads.setValue(profile.threads)
        self.uci_hash.setValue(profile.hash_mb)
        self.uci_auto_resign.setValue(round(profile.auto_resign_cp / 100))

    def _load_llm_fields(self) -> None:
        profile = self._llm_profile()
        if profile is None:
            return
        self.llm_name.setText(profile.name)
        index = self.llm_provider.findData(profile.provider)
        if index >= 0:
            self.llm_provider.setCurrentIndex(index)
        self.llm_url.setText(profile.base_url)
        self.llm_key.setText(profile.api_key)
        self.llm_model.setText(profile.model)
        self.llm_temp.setValue(profile.temperature)
        self.llm_timeout.setValue(profile.timeout)
        self.llm_retries.setValue(profile.max_retries)
        self.llm_tokens.setValue(profile.max_tokens)
        self.llm_fallback.setChecked(profile.fallback_to_random)
        index = self.llm_reasoning.findData(profile.reasoning)
        self.llm_reasoning.setCurrentIndex(max(0, index))
        self.llm_allow_resign.setChecked(profile.allow_resign)

    def _commit_uci(self, profile_id: str | None = None) -> None:
        profile = self._uci_profile(profile_id)
        if profile is None:
            return
        profile.name = self.uci_name.text().strip() or profile.name
        profile.path = self.uci_path.text().strip()
        profile.skill_level = self.uci_skill.value()
        profile.time_limit = self.uci_time.value()
        profile.depth = self.uci_depth.value()
        profile.threads = self.uci_threads.value()
        profile.hash_mb = self.uci_hash.value()
        profile.auto_resign_cp = self.uci_auto_resign.value() * 100
        index = self.uci_combo.findData(profile.id)
        if index >= 0:
            self.uci_combo.setItemText(index, profile.name)

    def _commit_llm(self, profile_id: str | None = None) -> None:
        profile = self._llm_profile(profile_id)
        if profile is None:
            return
        profile.name = self.llm_name.text().strip() or profile.name
        profile.provider = self.llm_provider.currentData() or "openai"
        profile.base_url = self.llm_url.text().strip()
        profile.api_key = self.llm_key.text().strip()
        profile.model = self.llm_model.text().strip()
        profile.temperature = self.llm_temp.value()
        profile.timeout = self.llm_timeout.value()
        profile.max_retries = self.llm_retries.value()
        profile.max_tokens = self.llm_tokens.value()
        profile.fallback_to_random = self.llm_fallback.isChecked()
        profile.reasoning = self.llm_reasoning.currentData() or "unsupported"
        profile.allow_resign = self.llm_allow_resign.isChecked()
        index = self.llm_combo.findData(profile.id)
        if index >= 0:
            self.llm_combo.setItemText(index, profile.name)

    # --------------------------------------------------------------- events
    def _on_uci_changed(self, _index: int) -> None:
        if self._loading:
            return
        self._commit_uci(self._last_uci_id)
        self._last_uci_id = self.uci_combo.currentData()
        self._load_uci_fields()
        self.uci_status.setText("")

    def _on_llm_changed(self, _index: int) -> None:
        if self._loading:
            return
        self._commit_llm(self._last_llm_id)
        self._last_llm_id = self.llm_combo.currentData()
        self._load_llm_fields()
        self.llm_status.setText("")

    def _add_uci(self) -> None:
        self._commit_uci(self._last_uci_id)
        profile = UCIProfile(
            id=new_id("uci"),
            name=tr("settings.new_uci_name"),
            path=find_stockfish() or "",
            time_limit=self.uci_time.value(),
        )
        self.settings.uci_profiles.append(profile)
        self._refresh_uci_combo(profile.id)
        self.uci_status.setText(tr("settings.profile_added"))

    def _delete_uci(self) -> None:
        self._commit_uci(self._last_uci_id)
        if len(self.settings.uci_profiles) <= 1:
            self.uci_status.setText(tr("settings.cannot_remove_last"))
            return
        profile_id = self.uci_combo.currentData()
        self.settings.uci_profiles = [
            profile for profile in self.settings.uci_profiles if profile.id != profile_id
        ]
        self.settings.ensure_defaults()
        self._refresh_uci_combo(self.settings.uci_profiles[0].id)
        self.uci_status.setText(tr("settings.profile_removed"))

    def _add_llm(self) -> None:
        self._commit_llm(self._last_llm_id)
        provider = self.llm_provider.currentData() or "openai"
        profile = LLMProfile(
            id=new_id("llm"),
            name=tr("settings.new_llm_name"),
            provider=provider,
            base_url=self.llm_url.text().strip() or "http://localhost:11434/v1",
            model=self.llm_model.text().strip() or "qwen2.5:7b",
        )
        self.settings.llm_profiles.append(profile)
        self._refresh_llm_combo(profile.id)
        self.llm_status.setText(tr("settings.profile_added"))

    def _delete_llm(self) -> None:
        self._commit_llm(self._last_llm_id)
        if len(self.settings.llm_profiles) <= 1:
            self.llm_status.setText(tr("settings.cannot_remove_last"))
            return
        profile_id = self.llm_combo.currentData()
        self.settings.llm_profiles = [
            profile for profile in self.settings.llm_profiles if profile.id != profile_id
        ]
        self.settings.ensure_defaults()
        self._refresh_llm_combo(self.settings.llm_profiles[0].id)
        self.llm_status.setText(tr("settings.profile_removed"))

    def _browse_uci(self) -> None:
        filename, _ = QFileDialog.getOpenFileName(
            self,
            tr("label.executable"),
            self.uci_path.text() or str(Path.home()),
        )
        if filename:
            self.uci_path.setText(filename)

    def _detect_uci(self) -> None:
        found = find_stockfish()
        if found:
            self.uci_path.setText(found)
            self.uci_status.setText(found)
            self.uci_status.setStyleSheet("color:#34d399;")
        else:
            self.uci_status.setText(tr("status.engine_missing"))
            self.uci_status.setStyleSheet("color:#fca5a5;")

    # ------------------------------------------------------------------ test
    def _test_uci(self) -> None:
        self._commit_uci(self._last_uci_id)
        profile = self._uci_profile()
        if profile is None:
            return
        probe_profile = replace(profile)
        self.uci_status.setText(tr("settings.testing"))
        self.uci_status.setStyleSheet("color:#8b93a5;")

        def probe():
            engine = UCIEngine(probe_profile)
            try:
                return engine.ping()
            finally:
                engine.close()

        worker = CallableWorker(probe, parent=self)
        self._workers.add(worker)

        def done(value) -> None:
            ok, message = value if isinstance(value, tuple) else (False, str(value))
            self.uci_status.setText(str(message))
            self.uci_status.setStyleSheet(
                "color:#34d399;" if ok else "color:#fca5a5;"
            )

        worker.result_ready.connect(done)
        worker.failed.connect(
            lambda message: (
                self.uci_status.setText(str(message)),
                self.uci_status.setStyleSheet("color:#fca5a5;"),
            )
        )
        worker.finished.connect(lambda w=worker: self._discard_worker(w))
        worker.start()

    def _test_llm(self) -> None:
        self._commit_llm(self._last_llm_id)
        profile = self._llm_profile()
        if profile is None:
            return
        probe_profile = replace(profile)
        self.llm_status.setText(tr("settings.testing"))
        self.llm_status.setStyleSheet("color:#8b93a5;")

        def probe():
            return LLMEngine(probe_profile).ping()

        worker = CallableWorker(probe, parent=self)
        self._workers.add(worker)

        def done(value) -> None:
            ok, message = value if isinstance(value, tuple) else (False, str(value))
            self.llm_status.setText(str(message))
            self.llm_status.setStyleSheet(
                "color:#34d399;" if ok else "color:#fca5a5;"
            )

        worker.result_ready.connect(done)
        worker.failed.connect(
            lambda message: (
                self.llm_status.setText(str(message)),
                self.llm_status.setStyleSheet("color:#fca5a5;"),
            )
        )
        worker.finished.connect(lambda w=worker: self._discard_worker(w))
        worker.start()

    def _discard_worker(self, worker) -> None:
        self._workers.discard(worker)
        worker.deleteLater()

    # ------------------------------------------------------------------ save
    def _save(self) -> None:
        self._commit_uci(self._last_uci_id)
        self._commit_llm(self._last_llm_id)
        analysis_id = self.analysis_combo.currentData()
        coach_id = self.coach_combo.currentData()
        if analysis_id:
            self.settings.analysis_profile = analysis_id
        if coach_id:
            self.settings.coach_profile = coach_id
        self.settings.language = self.language_combo.currentData() or DEFAULT_LANGUAGE
        self.settings.stream_coach = self.stream_coach.isChecked()
        self.settings.ensure_defaults()
        self.settings.save()
        self.accept()

    def _stop_workers(self) -> None:
        for worker in list(self._workers):
            if worker.isRunning():
                worker.wait(1000)
            if worker.isRunning():
                worker.terminate()
                worker.wait(500)
            self._workers.discard(worker)
            worker.deleteLater()

    def accept(self) -> None:  # noqa: N802 - Qt API
        self._stop_workers()
        super().accept()

    def reject(self) -> None:  # noqa: N802 - Qt API
        self._stop_workers()
        super().reject()

    def closeEvent(self, event) -> None:  # noqa: N802 - Qt API
        self._stop_workers()
        super().closeEvent(event)
