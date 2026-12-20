"""Background workers.

Engine calls (especially LLM HTTP requests and Stockfish searches) must never
block the Qt event loop.  Each request runs in its own QThread and reports back
through signals; the controller uses a generation token to ignore stale
answers after the user starts a new game or undoes a move.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import chess
from PySide6.QtCore import QThread, Signal

from ..engines.base import ChessEngine, EngineResigned, EngineResult
from ..engines.llm import LLMCoach


class EngineWorker(QThread):
    result_ready = Signal(object)  # EngineResult
    failed = Signal(str)
    resigned = Signal(str)  # engine name

    def __init__(
        self,
        engine: ChessEngine,
        board: chess.Board,
        *,
        time_limit: float,
        depth: int | None = None,
        parent: Any = None,
    ) -> None:
        super().__init__(parent)
        self.engine = engine
        self.board = board.copy(stack=True)
        self.time_limit = time_limit
        self.depth = depth

    def run(self) -> None:  # noqa: D401 - QThread API
        try:
            result = self.engine.best_move(
                self.board, time_limit=self.time_limit, depth=self.depth
            )
        except EngineResigned:
            self.resigned.emit(self.engine.name)
            return
        except Exception as exc:  # noqa: BLE001 - report to the UI
            self.failed.emit(str(exc))
            return
        if isinstance(result, EngineResult):
            result.fen = self.board.fen()
        self.result_ready.emit(result)


class AnalysisWorker(QThread):
    result_ready = Signal(object)  # EngineResult
    failed = Signal(str)

    def __init__(
        self,
        engine: ChessEngine,
        board: chess.Board,
        *,
        time_limit: float,
        depth: int | None = None,
        parent: Any = None,
    ) -> None:
        super().__init__(parent)
        self.engine = engine
        self.board = board.copy(stack=True)
        self.time_limit = time_limit
        self.depth = depth

    def run(self) -> None:  # noqa: D401 - QThread API
        try:
            result = self.engine.analyse(
                self.board, time_limit=self.time_limit, depth=self.depth
            )
        except Exception as exc:  # noqa: BLE001 - report to the UI
            self.failed.emit(str(exc))
            return
        if isinstance(result, EngineResult):
            result.fen = self.board.fen()
        self.result_ready.emit(result)


class CoachWorker(QThread):
    answer_ready = Signal(str)
    chunk = Signal(str)
    failed = Signal(str)

    def __init__(
        self,
        coach: LLMCoach,
        board: chess.Board,
        *,
        analysis: EngineResult | None = None,
        question: str = "",
        last_move_san: str = "",
        context: str = "",
        stream: bool = False,
        parent: Any = None,
    ) -> None:
        super().__init__(parent)
        self.coach = coach
        self.board = board.copy(stack=True)
        self.analysis = analysis
        self.question = question
        self.last_move_san = last_move_san
        self.context = context
        self.stream = stream

    def run(self) -> None:  # noqa: D401 - QThread API
        if self.stream:
            try:
                answer = self.coach.explain_stream(
                    self.board,
                    self.chunk.emit,
                    analysis=self.analysis,
                    question=self.question,
                    last_move_san=self.last_move_san,
                    context=self.context,
                )
            except Exception:  # noqa: BLE001 - fall back to a normal request
                pass
            else:
                self.answer_ready.emit(answer)
                return
        try:
            answer = self.coach.explain(
                self.board,
                analysis=self.analysis,
                question=self.question,
                last_move_san=self.last_move_san,
                context=self.context,
            )
        except Exception as exc:  # noqa: BLE001 - report to the UI
            self.failed.emit(str(exc))
            return
        self.answer_ready.emit(answer)


class CallableWorker(QThread):
    """Run a blocking callable (e.g. engine ping) off the UI thread."""

    result_ready = Signal(object)
    failed = Signal(str)

    def __init__(self, func: Callable[[], Any], parent: Any = None) -> None:
        super().__init__(parent)
        self.func = func

    def run(self) -> None:  # noqa: D401 - QThread API
        try:
            self.result_ready.emit(self.func())
        except Exception as exc:  # noqa: BLE001 - report to the UI
            self.failed.emit(str(exc))
