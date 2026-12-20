"""Stockfish / UCI analysis service (evaluation, PV and hints)."""

from __future__ import annotations

import chess
from PySide6.QtCore import QObject, Signal

from ..config import AppSettings
from ..engines.base import EngineResult, EngineUnavailable
from ..engines.uci import UCIEngine
from ..i18n import tr
from .workers import AnalysisWorker, CallableWorker


class AnalysisService(QObject):
    result_ready = Signal(object)  # current EngineResult
    evaluation_ready = Signal(object)  # every completed analysis, even stale
    failed = Signal(str)
    busy_changed = Signal(bool)

    def __init__(
        self,
        settings: AppSettings,
        profile_id: str | None = None,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self.settings = settings
        self.profile_id = profile_id or settings.analysis_profile
        self._engine: UCIEngine | None = None
        self._worker: AnalysisWorker | None = None
        self._token = 0
        self._pending: tuple[chess.Board, int] | None = None
        self._closed = False
        self._closers: set = set()

    def _profile(self):
        return self.settings.uci_profile(self.profile_id)

    def _ensure_engine(self) -> UCIEngine:
        if self._engine is None:
            profile = self._profile()
            if profile is None:
                raise EngineUnavailable(tr("error.no_analysis_engine"))
            self._engine = UCIEngine(profile)
        return self._engine

    def set_profile(self, profile_id: str) -> None:
        if profile_id == self.profile_id and self._engine is not None:
            return
        self.profile_id = profile_id
        self.settings.analysis_profile = profile_id
        self._retire_engine()
        self._closed = False

    def request(
        self,
        board: chess.Board,
        *,
        time_limit: float | None = None,
        depth: int | None = None,
    ) -> None:
        if self._closed:
            return
        self._token += 1
        token = self._token
        if self._worker is not None:
            # Keep only the newest position; stop the old search so the UI
            # catches up quickly during engine-vs-engine games.
            self._pending = (board.copy(stack=True), token)
            if self._engine is not None:
                self._engine.stop()
            return
        self._start(board.copy(stack=True), token, time_limit, depth)

    def _start(
        self,
        board: chess.Board,
        token: int,
        time_limit: float | None,
        depth: int | None,
    ) -> None:
        if self._closed:
            return
        try:
            engine = self._ensure_engine()
        except Exception as exc:  # noqa: BLE001
            self.failed.emit(str(exc))
            return
        profile = self._profile()
        limit = (
            max(0.3, profile.time_limit if profile is not None else 0.8)
            if time_limit is None
            else time_limit
        )
        worker = AnalysisWorker(
            engine,
            board,
            time_limit=limit,
            depth=depth,
            parent=self,
        )
        worker.result_ready.connect(lambda result, t=token: self._on_result(t, result))
        worker.failed.connect(lambda message, t=token: self._on_failed(t, message))
        worker.finished.connect(lambda w=worker: self._on_finished(w))
        self._worker = worker
        self.busy_changed.emit(True)
        worker.start()

    def _on_result(self, token: int, result: object) -> None:
        if not isinstance(result, EngineResult):
            return
        # Keep the historical evaluation even when the position has already
        # moved on; the UI uses it to annotate the move that led here.
        self.evaluation_ready.emit(result)
        if token == self._token:
            self.result_ready.emit(result)

    def _on_failed(self, token: int, message: str) -> None:
        if token == self._token:
            self.failed.emit(message)

    def _on_finished(self, worker) -> None:
        if worker is self._worker:
            self._worker = None
            self.busy_changed.emit(False)
        worker.deleteLater()
        pending, self._pending = self._pending, None
        if pending is not None and not self._closed:
            board, token = pending
            if token == self._token:
                self._start(board, token, None, None)

    def reset_engine(self) -> None:
        """Drop the cached engine so the next request re-reads the profile."""
        self._retire_engine()
        self._closed = False

    def reconfigure(self, settings: AppSettings) -> None:
        self.settings = settings
        self.profile_id = settings.analysis_profile
        self._retire_engine()
        self._closed = False

    def _retire_engine(self) -> None:
        engine, self._engine = self._engine, None
        if engine is None:
            return
        if self._worker is not None:
            engine.stop()
            # The worker holds a reference; closing here would block.  Let the
            # old object leak its subprocess until the worker finishes, then
            # ask it to quit from a short-lived thread.
            closer = CallableWorker(engine.close, parent=self)
            self._closers.add(closer)
            closer.finished.connect(lambda c=closer: self._closers.discard(c))
            closer.start()
        else:
            engine.close()

    def shutdown(self) -> None:
        self._closed = True
        self._token += 1
        self._pending = None
        engine, self._engine = self._engine, None
        if engine is not None:
            engine.stop()
        worker = self._worker
        if worker is not None and worker.isRunning():
            worker.requestInterruption()
            worker.wait(1500)
        if worker is not None and worker.isRunning() and engine is not None:
            engine.force_close()
            worker.wait(2000)
        if worker is not None and worker.isRunning():
            worker.terminate()
            worker.wait(500)
        if engine is not None:
            engine.close()
        for closer in list(self._closers):
            if closer.isRunning():
                closer.wait(1000)
