"""Chess clock and move-reminder timing.

Pure Python (no Qt) so the rules can be unit-tested headlessly.  Times are kept
in milliseconds; ``now`` can be injected for deterministic tests.
"""

from __future__ import annotations

import time
from dataclasses import dataclass

import chess


@dataclass
class GameClock:
    """Two-sided chess clock with increment.

    ``minutes == 0`` disables the clock (``enabled`` is False and every method
    becomes a no-op).
    """

    minutes: float = 0.0
    increment: float = 0.0
    white_ms: int = 0
    black_ms: int = 0
    turn: bool = chess.WHITE
    running: bool = False
    _since: float | None = None

    def __post_init__(self) -> None:
        if self.minutes > 0 and self.white_ms == 0 and self.black_ms == 0:
            self.reset()

    # ------------------------------------------------------------- lifecycle
    @property
    def enabled(self) -> bool:
        return self.minutes > 0

    def reset(
        self,
        *,
        minutes: float | None = None,
        increment: float | None = None,
    ) -> None:
        if minutes is not None:
            self.minutes = max(0.0, float(minutes))
        if increment is not None:
            self.increment = max(0.0, float(increment))
        base = int(round(self.minutes * 60_000))
        self.white_ms = base
        self.black_ms = base
        self.turn = chess.WHITE
        self.running = False
        self._since = None

    def restore(
        self,
        *,
        minutes: float,
        increment: float,
        white_ms: int,
        black_ms: int,
        turn: bool,
        running: bool,
        now: float | None = None,
    ) -> None:
        """Restore saved clock state without ticking while the app was closed."""
        self.minutes = max(0.0, float(minutes))
        self.increment = max(0.0, float(increment))
        self.white_ms = max(0, int(white_ms))
        self.black_ms = max(0, int(black_ms))
        self.turn = bool(turn)
        self.running = bool(running) and self.enabled
        self._since = (
            (time.monotonic() if now is None else now) if self.running else None
        )

    def start(self, *, now: float | None = None) -> None:
        if not self.enabled:
            return
        if not self.running or self._since is None:
            self._since = time.monotonic() if now is None else now
        self.running = True

    def stop(self, *, now: float | None = None) -> None:
        if not self.running:
            return
        self._commit(now)
        self.running = False
        self._since = None

    def press(self, color: bool, *, now: float | None = None) -> None:
        """Stop *color*'s clock, apply increment, and start the opponent."""
        if not self.enabled:
            return
        moment = time.monotonic() if now is None else now
        if self.running:
            self._commit(moment)
        else:
            self._since = moment
        increment_ms = int(round(self.increment * 1000))
        if color == chess.WHITE:
            self.white_ms += increment_ms
        else:
            self.black_ms += increment_ms
        self.turn = not color
        self._since = moment
        self.running = True

    def set_turn(self, color: bool, *, now: float | None = None) -> None:
        """Re-align the clock after an undo without refunding time."""
        self.turn = color
        if self.running:
            self._since = time.monotonic() if now is None else now

    # --------------------------------------------------------------- queries
    def remaining_ms(self, color: bool, *, now: float | None = None) -> int:
        base = self.white_ms if color == chess.WHITE else self.black_ms
        if self.running and color == self.turn and self._since is not None:
            moment = time.monotonic() if now is None else now
            base -= int(round((moment - self._since) * 1000))
        return max(0, base)

    def flagged(self, *, now: float | None = None) -> bool | None:
        """Return the color that ran out of time, or ``None``."""
        if not self.enabled or not self.running:
            return None
        if self.remaining_ms(self.turn, now=now) <= 0:
            return self.turn
        return None

    # --------------------------------------------------------------- helpers
    def _commit(self, now: float | None) -> None:
        if self._since is None:
            return
        moment = time.monotonic() if now is None else now
        spent = int(round((moment - self._since) * 1000))
        if self.turn == chess.WHITE:
            self.white_ms = max(0, self.white_ms - spent)
        else:
            self.black_ms = max(0, self.black_ms - spent)
        self._since = moment


def format_clock(milliseconds: int, *, pad_minutes: bool = False) -> str:
    """Format milliseconds as ``m:ss`` (or ``h:mm:ss`` above one hour)."""
    total = max(0, int(milliseconds)) // 1000
    hours, rest = divmod(total, 3600)
    minutes, seconds = divmod(rest, 60)
    if hours:
        return f"{hours}:{minutes:02d}:{seconds:02d}"
    if pad_minutes:
        return f"{minutes:02d}:{seconds:02d}"
    return f"{minutes}:{seconds:02d}"
