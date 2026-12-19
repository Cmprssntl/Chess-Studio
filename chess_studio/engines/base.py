"""Engine abstraction layer.

Every "brain" in the application implements :class:`ChessEngine`.  The GUI
only talks to this interface, so adding a new engine (UCI, LLM, remote API,
neural network, ...) never requires touching the UI code.
"""

from __future__ import annotations

import time
from abc import ABC, abstractmethod
from dataclasses import dataclass, field

import chess

from ..i18n import tr


class EngineError(RuntimeError):
    """Raised when an engine cannot produce a move."""


class EngineUnavailable(EngineError):
    """Raised when the engine's runtime dependency is missing."""


class EngineResigned(EngineError):
    """Raised when an engine chooses to resign instead of playing a move."""


@dataclass
class EngineResult:
    """A move plus optional analysis, normalised for display.

    ``cp`` and ``mate`` are always from *White's* point of view.  Positive
    values favour White.  ``mate`` is the number of moves until mate (positive
    means White delivers mate, negative means Black does).
    """

    move: chess.Move | None = None
    engine_name: str = ""
    cp: int | None = None
    mate: int | None = None
    depth: int | None = None
    nodes: int | None = None
    nps: int | None = None
    pv: list[chess.Move] = field(default_factory=list)
    comment: str = ""
    elapsed: float = 0.0
    raw: str = ""
    fen: str = ""

    def score_text(self) -> str:
        if self.mate is not None:
            return f"#{self.mate:+d}"
        if self.cp is not None:
            return f"{self.cp / 100:+.2f}"
        return "—"

    def pv_san(self, board: chess.Board) -> list[str]:
        """Return the principal variation as SAN, starting at *board*."""
        replay = board.copy(stack=False)
        out: list[str] = []
        for move in self.pv:
            try:
                out.append(replay.san(move))
                replay.push(move)
            except (ValueError, AssertionError):
                break
        return out


class ChessEngine(ABC):
    """Common interface implemented by all engines."""

    id: str = "engine"
    name: str = "Engine"

    @abstractmethod
    def best_move(
        self,
        board: chess.Board,
        *,
        time_limit: float = 1.0,
        depth: int | None = None,
    ) -> EngineResult:
        """Return the engine's preferred move for *board*."""

    def analyse(
        self,
        board: chess.Board,
        *,
        time_limit: float = 1.0,
        depth: int | None = None,
    ) -> EngineResult:
        """Return a move plus evaluation.  Engines may override this."""
        return self.best_move(board, time_limit=time_limit, depth=depth)

    def ping(self) -> tuple[bool, str]:
        """Check that the engine is usable.  Returns ``(ok, message)``."""
        return True, tr("engine.ready", name=self.name)

    def stop(self) -> None:  # noqa: B027 - optional hook
        """Ask a running search to stop as soon as possible."""

    def force_close(self) -> None:  # noqa: B027 - optional hook
        """Close immediately, even if a search is still running."""
        self.close()

    def close(self) -> None:  # noqa: B027 - optional hook
        """Release subprocesses / network resources."""

    def __enter__(self) -> ChessEngine:
        return self

    def __exit__(self, *_exc: object) -> None:
        self.close()


class TimedEngine(ChessEngine):
    """Small helper that records elapsed time for subclasses."""

    @staticmethod
    def _clock() -> float:
        return time.perf_counter()
