"""Game controller: the single source of truth for the position.

``python-chess``' Board is the authoritative state.  The BoardWidget shares the
same Board instance, so a move coming from the mouse or from an engine always
ends up in exactly one place.  Engine calls run in QThreads and report back to
this controller.
"""

from __future__ import annotations

import time

import chess
from PySide6.QtCore import QObject, QTimer, Signal

from ..config import AppSettings
from ..engines.base import ChessEngine, EngineResult
from ..engines.registry import create_engine
from ..i18n import tr
from .workers import CallableWorker, EngineWorker


class GameController(QObject):
    position_changed = Signal()
    move_made = Signal(object, bool)  # chess.Move, interactive
    game_over = Signal(str)
    thinking_changed = Signal(bool, str)
    error = Signal(str)
    paused_changed = Signal(bool)

    def __init__(
        self,
        settings: AppSettings,
        board_view,
        parent: QObject | None = None,
        board: chess.Board | None = None,
    ):
        super().__init__(parent)
        self.settings = settings
        self.board_view = board_view
        self.board = board if board is not None else chess.Board()
        self.players: dict[bool, str] = {
            chess.WHITE: settings.white_engine,
            chess.BLACK: settings.black_engine,
        }
        self.engines: dict[bool, ChessEngine] = {}
        self.paused = False
        self._generation = 0
        self._active_worker: EngineWorker | None = None
        self._workers: set = set()
        self._schedule_queued = False
        self._pending_schedule = False

        self.board_view.move_played.connect(self._on_move_played)
        self.board_view.move_undone.connect(self._on_move_undone)
        self.board_view.set_board(self.board)

    # ------------------------------------------------------------------ game
    def new_game(
        self,
        white_id: str | None = None,
        black_id: str | None = None,
        fen: str | None = None,
    ) -> None:
        if white_id is not None:
            self.players[chess.WHITE] = white_id
        if black_id is not None:
            self.players[chess.BLACK] = black_id

        self._generation += 1
        self._schedule_queued = False
        self._pending_schedule = False
        self.paused = False
        self._abort_active()
        self._retire_engines()

        if fen:
            self.board.set_fen(fen)
        else:
            self.board.reset()
        self.board_view.clear_hint()
        self.board_view.set_board(self.board)

        for color, engine_id in self.players.items():
            try:
                engine = create_engine(engine_id, self.settings)
            except Exception as exc:  # noqa: BLE001 - keep the GUI alive
                self.error.emit(str(exc))
                self.players[color] = "human"
                engine = None
            self.engines[color] = engine  # type: ignore[assignment]

        # If exactly one side is human, put that side at the bottom.
        white_human = self.players[chess.WHITE] == "human"
        black_human = self.players[chess.BLACK] == "human"
        self.board_view.set_flipped(black_human and not white_human)

        self.paused_changed.emit(False)
        self.position_changed.emit()
        self.thinking_changed.emit(False, "")
        if self._check_game_over():
            return
        self._request_schedule(delay=50)

    def stop_engines(self) -> None:
        """Stop automatic play; the user can take over manually."""
        self._generation += 1
        self._schedule_queued = False
        self._pending_schedule = False
        self.paused = True
        self._abort_active()
        self.board_view.set_input_enabled(True)
        self.thinking_changed.emit(False, "")
        self.paused_changed.emit(True)

    def resume_engines(self) -> None:
        if not self.paused:
            return
        self.paused = False
        self.paused_changed.emit(False)
        self._request_schedule(delay=50)

    def undo(self) -> None:
        if not self.board.move_stack:
            return
        was_paused = self.paused
        self._generation += 1
        self._schedule_queued = False
        self._pending_schedule = False
        self._abort_active()
        self.board_view.clear_hint()

        human_sides = [color for color, eid in self.players.items() if eid == "human"]
        plies = 1
        if len(human_sides) == 1:
            human = human_sides[0]
            # Undo until it is the human's turn again, at most two plies.
            if self.board.turn == human:
                plies = 2
            else:
                plies = 1
        plies = min(plies, len(self.board.move_stack))
        for _ in range(plies):
            self.board_view.undo_move(animate=False)

        self.position_changed.emit()
        self.thinking_changed.emit(False, "")
        if self._check_game_over():
            return
        if was_paused:
            self.paused = True
            self.board_view.set_input_enabled(True)
            self.paused_changed.emit(True)
            return
        self.paused = False
        self.paused_changed.emit(False)
        self._request_schedule(delay=80)

    def resign(self, color: bool) -> None:
        if self.board.is_game_over():
            return
        self._generation += 1
        self.paused = True
        self._abort_active()
        self.board_view.set_input_enabled(False)
        winner = tr("side.black") if color == chess.WHITE else tr("side.white")
        self.game_over.emit(tr("game_over.resign", winner=winner))

    def shutdown(self) -> None:
        self._generation += 1
        self._abort_active()
        # Give the search threads a chance to return after `stop()` before
        # closing the engine processes.  Closing while a worker still holds
        # the UCI lock would block the UI thread and can leave a QThread
        # running when Qt tears the window down.
        workers = list(self._workers)
        for worker in workers:
            if worker.isRunning():
                worker.requestInterruption()
        deadline = time.monotonic() + 1.5
        for worker in workers:
            if not worker.isRunning():
                continue
            remaining = max(0.0, deadline - time.monotonic())
            worker.wait(int(remaining * 1000))
        stuck = [worker for worker in workers if worker.isRunning()]
        if stuck:
            # A search may not have received `stop()` yet (e.g. it was still
            # starting).  Tear down the transport to break it out immediately.
            for engine in self.engines.values():
                if engine is not None:
                    try:
                        engine.force_close()
                    except Exception:
                        pass
            deadline = time.monotonic() + 2.0
            for worker in stuck:
                remaining = max(0.0, deadline - time.monotonic())
                worker.wait(int(remaining * 1000))
        for worker in workers:
            if worker.isRunning():
                worker.terminate()
                worker.wait(500)
        for engine in self.engines.values():
            if engine is None:
                continue
            try:
                engine.close()
            except Exception:
                pass
        self.engines = {}
        self._workers.clear()

    # ------------------------------------------------------------------ moves
    def _on_move_played(self, move: chess.Move, info: dict) -> None:
        interactive = bool(info.get("interactive", False))
        self.board_view.clear_hint()
        self.position_changed.emit()
        self.move_made.emit(move, interactive)

        if self._check_game_over():
            return
        if self.paused:
            self.board_view.set_input_enabled(True)
            return
        self._request_schedule(delay=280 if interactive else 180)

    def _on_move_undone(self, _move: chess.Move) -> None:
        self.position_changed.emit()

    # ------------------------------------------------------------------ engine
    def _request_schedule(self, delay: int = 250) -> None:
        if self._schedule_queued:
            return
        if self._active_worker is not None:
            self._pending_schedule = True
            return
        self._schedule_queued = True
        token = self._generation

        def fire() -> None:
            self._schedule_queued = False
            if token != self._generation:
                return
            if self._active_worker is not None:
                self._pending_schedule = True
                return
            self._start_turn_if_needed()

        QTimer.singleShot(max(0, delay), fire)

    def _start_turn_if_needed(self) -> None:
        if self.paused or self.board.is_game_over():
            self.board_view.set_input_enabled(not self.board.is_game_over())
            return
        engine = self.engines.get(self.board.turn)
        if engine is None:
            self.board_view.set_input_enabled(True)
            self.thinking_changed.emit(False, "")
            return

        side_name = tr("side.white") if self.board.turn == chess.WHITE else tr("side.black")
        self.board_view.set_input_enabled(False)
        self.thinking_changed.emit(True, engine.name)

        token = self._generation
        worker = EngineWorker(
            engine,
            self.board,
            time_limit=self.settings.time_limit,
            depth=None,
            parent=self,
        )
        worker.result_ready.connect(
            lambda result, t=token: self._on_engine_result(t, result)
        )
        worker.failed.connect(lambda message, t=token: self._on_engine_failed(t, message))
        worker.finished.connect(lambda w=worker: self._on_worker_finished(w))
        self._active_worker = worker
        self._workers.add(worker)
        worker.start()
        self.thinking_changed.emit(True, tr("status.thinking", side=side_name, name=engine.name))

    def _on_engine_result(self, token: int, result: object) -> None:
        if token != self._generation:
            return
        if not isinstance(result, EngineResult):
            return
        move = result.move
        if move is None or move not in self.board.legal_moves:
            self._on_engine_failed(
                token,
                tr("error.illegal_move", name=result.engine_name or "Engine", move=move),
            )
            return
        self.board_view.play_move(move, animate=True, interactive=False)

    def _on_engine_failed(self, token: int, message: str) -> None:
        if token != self._generation:
            return
        self.thinking_changed.emit(False, "")
        self.paused = True
        self.paused_changed.emit(True)
        self.board_view.set_input_enabled(True)
        self.error.emit(message)

    def _on_worker_finished(self, worker) -> None:
        self._workers.discard(worker)
        if worker is self._active_worker:
            self._active_worker = None
        worker.deleteLater()
        if self._pending_schedule:
            self._pending_schedule = False
            self._request_schedule(delay=0)

    def _abort_active(self) -> None:
        for engine in self.engines.values():
            if engine is not None:
                try:
                    engine.stop()
                except Exception:
                    pass
        # Keep the worker reference: the next search must wait until the old
        # QThread has really finished with the engine process.
        self.thinking_changed.emit(False, "")

    def _retire_engines(self) -> None:
        old = list(self.engines.values())
        self.engines = {}
        for engine in old:
            if engine is None or engine.id.startswith("llm"):
                continue
            self._background_close(engine)

    def _background_close(self, engine: ChessEngine) -> None:
        worker = CallableWorker(engine.close, parent=self)
        self._workers.add(worker)

        def done() -> None:
            self._workers.discard(worker)
            worker.deleteLater()

        worker.finished.connect(done)
        worker.start()

    # ------------------------------------------------------------------ helpers
    def _check_game_over(self) -> bool:
        outcome = self.board.outcome()
        if outcome is None:
            return False
        if outcome.winner == chess.WHITE:
            text = tr("game_over.win_white")
        elif outcome.winner == chess.BLACK:
            text = tr("game_over.win_black")
        else:
            text = tr("game_over.draw")
        reasons = {
            chess.Termination.CHECKMATE: tr("game_over.checkmate"),
            chess.Termination.STALEMATE: tr("game_over.stalemate"),
            chess.Termination.INSUFFICIENT_MATERIAL: tr("game_over.insufficient"),
            chess.Termination.SEVENTYFIVE_MOVES: tr("game_over.seventyfive"),
            chess.Termination.FIVEFOLD_REPETITION: tr("game_over.fivefold"),
            chess.Termination.FIFTY_MOVES: tr("game_over.fifty"),
            chess.Termination.THREEFOLD_REPETITION: tr("game_over.threefold"),
        }
        reason = reasons.get(outcome.termination, str(outcome.termination))
        self.board_view.set_input_enabled(False)
        self.thinking_changed.emit(False, "")
        self.game_over.emit(f"{text} · {reason}")
        return True

    def last_move_san(self) -> str:
        if not self.board.move_stack:
            return ""
        replay = self.board.root().copy(stack=False)
        san = ""
        for move in self.board.move_stack:
            try:
                san = replay.san(move)
                replay.push(move)
            except (ValueError, AssertionError):
                return ""
        return san

    def refresh_settings(self, settings: AppSettings) -> None:
        self.settings = settings
