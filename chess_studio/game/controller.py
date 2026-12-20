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
from .annotate import white_cp
from .autosave import SavedGame
from .clock import GameClock, format_clock
from .setup import EngineParams
from .workers import CallableWorker, EngineWorker


class GameController(QObject):
    position_changed = Signal()
    move_made = Signal(object, bool)  # chess.Move, interactive
    game_over = Signal(str)
    thinking_changed = Signal(bool, str)
    error = Signal(str)
    paused_changed = Signal(bool)
    clock_changed = Signal()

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
        self.override_time: float | None = None
        self.skill_level: int | None = None
        self.override_depth: int | None = None
        self.override_reasoning: str | None = None
        self.override_allow_resign: bool | None = None
        self.white_params: EngineParams | None = None
        self.black_params: EngineParams | None = None
        self.clock = GameClock()
        self.start_fen = ""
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
        *,
        override_time: float | None = None,
        override_skill: int | None = None,
        override_depth: int | None = None,
        override_reasoning: str | None = None,
        override_allow_resign: bool | None = None,
        white_params: EngineParams | None = None,
        black_params: EngineParams | None = None,
        clock_minutes: float = 0.0,
        clock_increment: float = 0.0,
    ) -> None:
        if white_id is not None:
            self.players[chess.WHITE] = white_id
        if black_id is not None:
            self.players[chess.BLACK] = black_id
        self.override_time = (
            None if override_time is None else max(0.01, float(override_time))
        )
        self.skill_level = override_skill
        self.override_depth = (
            None if override_depth is None else max(0, min(60, int(override_depth)))
        )
        self.override_reasoning = override_reasoning
        self.override_allow_resign = override_allow_resign
        self.white_params = white_params
        self.black_params = black_params
        self.start_fen = fen or ""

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
        self.clock.reset(minutes=clock_minutes, increment=clock_increment)
        self.board_view.clear_hint()
        self.board_view.set_board(self.board)

        self._create_engines()

        # If exactly one side is human, put that side at the bottom.
        white_human = self.players[chess.WHITE] == "human"
        black_human = self.players[chess.BLACK] == "human"
        self.board_view.set_flipped(black_human and not white_human)

        self.paused_changed.emit(False)
        self.position_changed.emit()
        self.thinking_changed.emit(False, "")
        if self._check_game_over():
            return
        self.clock.start()
        self.clock_changed.emit()
        self._request_schedule(delay=50)

    def params_for(self, color: bool) -> EngineParams:
        """Effective per-game overrides for *color* (White is ``True``)."""
        side = self.white_params if color == chess.WHITE else self.black_params
        if side is not None:
            return side
        return EngineParams(
            skill=self.skill_level,
            time_limit=self.override_time,
            depth=self.override_depth,
            reasoning=self.override_reasoning,
            allow_resign=self.override_allow_resign,
        )

    def _create_engines(self) -> None:
        for color, engine_id in self.players.items():
            params = self.params_for(color)
            try:
                engine = create_engine(
                    engine_id,
                    self.settings,
                    time_limit=self._engine_time_limit(engine_id, color),
                    skill_level=params.skill,
                    depth=params.depth,
                    reasoning=params.reasoning,
                    allow_resign=params.allow_resign,
                )
            except Exception as exc:  # noqa: BLE001 - keep the GUI alive
                self.error.emit(str(exc))
                self.players[color] = "human"
                engine = None
            if engine is not None and hasattr(engine, "context_provider"):
                engine.context_provider = self.llm_context  # type: ignore[attr-defined]
            self.engines[color] = engine  # type: ignore[assignment]

    def restore_game(self, saved: SavedGame) -> bool:
        """Restore a game saved by :class:`chess_studio.game.autosave.SavedGame`."""
        if saved.board() is None:
            return False
        self.players = {
            chess.WHITE: saved.white_engine or "human",
            chess.BLACK: saved.black_engine or "human",
        }
        self.override_time = (
            None
            if saved.override_time is None
            else max(0.01, float(saved.override_time))
        )
        self.skill_level = saved.override_skill
        self.override_depth = saved.override_depth
        self.override_reasoning = saved.override_reasoning
        self.override_allow_resign = saved.override_allow_resign
        self.white_params = saved.white_params
        self.black_params = saved.black_params
        self.start_fen = (
            saved.start_fen
            if saved.start_fen and saved.start_fen != chess.STARTING_FEN
            else ""
        )
        self._generation += 1
        self._schedule_queued = False
        self._pending_schedule = False
        self.paused = bool(saved.paused)
        self._abort_active()
        self._retire_engines()

        try:
            self.board.reset()
            self.board.set_fen(saved.start_fen or chess.STARTING_FEN)
            for move_uci in saved.moves:
                self.board.push(chess.Move.from_uci(move_uci))
        except Exception:  # noqa: BLE001 - invalid save
            return False

        self.clock.restore(
            minutes=saved.clock_minutes,
            increment=saved.clock_increment,
            white_ms=saved.white_ms,
            black_ms=saved.black_ms,
            turn=chess.WHITE if saved.clock_turn == "white" else chess.BLACK,
            running=saved.clock_running,
        )
        self.board_view.clear_hint()
        self.board_view.set_board(self.board)
        self._create_engines()
        self.board_view.set_flipped(saved.flipped)
        self.board_view.set_input_enabled(True)
        self.paused_changed.emit(self.paused)
        self.position_changed.emit()
        self.thinking_changed.emit(False, "")

        if saved.game_over_text:
            self.paused = True
            self.clock.stop()
            self.board_view.set_input_enabled(False)
            self.clock_changed.emit()
            self.game_over.emit(self._localize_game_over_text(saved.game_over_text))
            return True
        if self.board.is_game_over():
            self.clock.stop()
            self.board_view.set_input_enabled(False)
            self.clock_changed.emit()
            self._check_game_over()
            return True
        if self.paused:
            self.board_view.set_input_enabled(True)
            self.clock.stop()
            self.clock_changed.emit()
            return True
        self.paused = False
        self.board_view.set_input_enabled(True)
        self.clock.start()
        self.clock_changed.emit()
        self._request_schedule(delay=60)
        return True

    def stop_engines(self) -> None:
        """Stop automatic play; the user can take over manually."""
        self._generation += 1
        self._schedule_queued = False
        self._pending_schedule = False
        self.paused = True
        self._abort_active()
        self.clock.stop()
        self.board_view.set_input_enabled(True)
        self.thinking_changed.emit(False, "")
        self.paused_changed.emit(True)
        self.clock_changed.emit()

    def resume_engines(self) -> None:
        if not self.paused:
            return
        self.paused = False
        self.clock.start()
        self.paused_changed.emit(False)
        self.clock_changed.emit()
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
        self.clock.stop()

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
        self.clock.set_turn(self.board.turn)
        if self._check_game_over():
            return
        if was_paused:
            self.paused = True
            self.board_view.set_input_enabled(True)
            self.paused_changed.emit(True)
            self.clock_changed.emit()
            return
        self.paused = False
        self.paused_changed.emit(False)
        self.clock.start()
        self.clock_changed.emit()
        self._request_schedule(delay=80)

    def resign(self, color: bool) -> None:
        if self.board.is_game_over():
            return
        self._generation += 1
        self.paused = True
        self._abort_active()
        self.clock.stop()
        self.clock_changed.emit()
        self.board_view.set_input_enabled(False)
        winner = tr("side.black") if color == chess.WHITE else tr("side.white")
        self.game_over.emit(tr("game_over.resign", winner=winner))

    def flag_fall(self, color: bool) -> None:
        """The side *color* ran out of time."""
        if self.board.is_game_over():
            return
        self._generation += 1
        self.paused = True
        self._abort_active()
        self.clock.stop()
        self.clock_changed.emit()
        self.board_view.set_input_enabled(False)
        winner = tr("side.black") if color == chess.WHITE else tr("side.white")
        self.game_over.emit(tr("game_over.time_forfeit", winner=winner))

    def _resign_by_engine(self, color: bool, engine_name: str) -> None:
        if self.board.is_game_over():
            return
        self._generation += 1
        self.paused = True
        self._abort_active()
        self.clock.stop()
        self.clock_changed.emit()
        self.board_view.set_input_enabled(False)
        side = tr("side.white") if color == chess.WHITE else tr("side.black")
        winner = tr("side.black") if color == chess.WHITE else tr("side.white")
        self.game_over.emit(
            tr(
                "game_over.engine_resigned",
                side=side,
                winner=winner,
                name=engine_name,
            )
        )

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
        mover = not self.board.turn
        self.clock.press(mover)
        self.clock_changed.emit()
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
        engine_id = self.players.get(self.board.turn, "")
        worker = EngineWorker(
            engine,
            self.board,
            time_limit=self._engine_time_limit(engine_id, self.board.turn),
            depth=None,
            parent=self,
        )
        worker.result_ready.connect(
            lambda result, t=token: self._on_engine_result(t, result)
        )
        worker.failed.connect(lambda message, t=token: self._on_engine_failed(t, message))
        worker.resigned.connect(
            lambda name, t=token: self._on_engine_resigned(t, name)
        )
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
        if self._should_engine_resign(result):
            self._on_engine_resigned(token, result.engine_name or tr("engine.uci"))
            return
        move = result.move
        if move is None or move not in self.board.legal_moves:
            self._on_engine_failed(
                token,
                tr("error.illegal_move", name=result.engine_name or "Engine", move=move),
            )
            return
        self.board_view.play_move(move, animate=True, interactive=False)

    def _on_engine_resigned(self, token: int, name: str) -> None:
        if token != self._generation:
            return
        self._resign_by_engine(self.board.turn, name)

    def maybe_auto_resign(self, result: EngineResult) -> bool:
        """Resign a UCI engine whose live evaluation is below its threshold."""
        if self.board.is_game_over() or self.paused:
            return False
        engine_id = self.players.get(self.board.turn, "")
        if not engine_id.startswith("uci:"):
            return False
        profile = self.settings.uci_profile(engine_id.split(":", 1)[1])
        if profile is None or profile.auto_resign_cp <= 0:
            return False
        score = white_cp(result)
        if score is None:
            return False
        pov = score if self.board.turn == chess.WHITE else -score
        if pov > -profile.auto_resign_cp:
            return False
        self._resign_by_engine(self.board.turn, profile.name or tr("engine.uci"))
        return True

    def _should_engine_resign(self, result: EngineResult) -> bool:
        engine_id = self.players.get(self.board.turn, "")
        if not engine_id.startswith("uci:"):
            return False
        profile = self.settings.uci_profile(engine_id.split(":", 1)[1])
        if profile is None or profile.auto_resign_cp <= 0:
            return False
        score = white_cp(result)
        if score is None:
            return False
        pov = score if self.board.turn == chess.WHITE else -score
        return pov <= -profile.auto_resign_cp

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
        self.clock.stop()
        self.clock_changed.emit()
        self.board_view.set_input_enabled(False)
        self.thinking_changed.emit(False, "")
        self.game_over.emit(f"{text} · {reason}")
        return True

    @staticmethod
    def _localize_game_over_text(saved_text: str) -> str:
        """Re-render saved resignation/forfeit text in the active language.

        Old autosaves stored the already localized string (for example
        ``黑方胜 · 对手认输``).  When the UI language changes, match that
        string against every language pack and render the matching template
        with the current translations.  Unknown text is returned unchanged.
        """
        from ..i18n import TRANSLATIONS

        text = (saved_text or "").strip()
        if not text:
            return ""
        for key in (
            "game_over.resign",
            "game_over.time_forfeit",
            "game_over.engine_resigned",
        ):
            for table in TRANSLATIONS.values():
                template = table.get(key, "")
                if "{" not in template:
                    continue
                if key == "game_over.time_forfeit":
                    # Time forfeit text may be followed by a "· reason" suffix
                    # in some saves; compare exact and prefix forms.
                    for winner_key in ("side.white", "side.black"):
                        rendered = template.format(winner=table.get(winner_key, ""))
                        if text == rendered or text.startswith(rendered + " · "):
                            return tr(key, winner=tr(winner_key))
                    continue
                if key == "game_over.engine_resigned":
                    for side_key in ("side.white", "side.black"):
                        for winner_key in ("side.white", "side.black"):
                            # The engine name is arbitrary; match the prefix
                            # and suffix around the ``{name}`` placeholder.
                            before, _, after = template.partition("{name}")
                            before = before.format(
                                side=table.get(side_key, ""),
                                winner=table.get(winner_key, ""),
                            )
                            after = after.format(
                                side=table.get(side_key, ""),
                                winner=table.get(winner_key, ""),
                            )
                            if text.startswith(before) and text.endswith(after):
                                middle = text[len(before) : len(text) - len(after)]
                                name = middle.strip(" ()（）")
                                return tr(
                                    key,
                                    side=tr(side_key),
                                    winner=tr(winner_key),
                                    name=name,
                                )
                    continue
                for winner_key in ("side.white", "side.black"):
                    if text == template.format(winner=table.get(winner_key, "")):
                        return tr(key, winner=tr(winner_key))
        # Normal board results (win/draw/checkmate/...) are recomputed from
        # the position by the main window when they occur.
        return text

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

    def _engine_time_limit(
        self, engine_id: str, color: bool | None = None
    ) -> float:
        """Per-move time: game override, else the UCI profile's fixed value."""
        if color is not None:
            override = self.params_for(color).time_limit
            if override is not None:
                return override
        elif self.override_time is not None:
            return self.override_time
        if engine_id.startswith("uci:"):
            profile = self.settings.uci_profile(engine_id.split(":", 1)[1])
            if profile is not None and profile.time_limit > 0:
                return profile.time_limit
        return self.settings.time_limit

    def llm_context(self) -> str:
        """Game context (clock, rules, move number) for LLM prompts."""
        if self.clock.enabled:
            remaining = tr(
                "prompt.remaining",
                white=format_clock(self.clock.remaining_ms(chess.WHITE)),
                black=format_clock(self.clock.remaining_ms(chess.BLACK)),
            )
            time_control = tr(
                "prompt.time_control",
                minutes=f"{self.clock.minutes:g}",
                increment=f"{self.clock.increment:g}",
            )
        else:
            remaining = tr("prompt.no_clock")
            time_control = tr("prompt.no_clock")
        move_number = self.board.fullmove_number
        rules = (
            tr("prompt.rules_custom")
            if self.start_fen
            else tr("prompt.rules_standard")
        )
        return tr(
            "prompt.context",
            time_control=time_control,
            remaining=remaining,
            move_number=move_number,
            rules=rules,
        )

    def refresh_settings(self, settings: AppSettings) -> None:
        self.settings = settings
