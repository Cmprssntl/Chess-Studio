"""Normalised game setup: sides, board, clock and engine parameters.

The setup dialog produces a :class:`GameSetup`; the controller locks it in for
the whole game so the configuration cannot change mid-game.  Presets are plain
data and can be unit-tested without Qt.
"""

from __future__ import annotations

from dataclasses import dataclass, replace

import chess

# White gives queen odds: the white queen on d1 is removed.
ODDS_FEN = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNB1KBNR w KQkq - 0 1"


TIME_MODES = ("realtime", "correspondence", "custom")


@dataclass(frozen=True)
class GameSetup:
    white_engine: str = "human"
    black_engine: str = "uci:uci-stockfish"
    time_limit: float = 0.8
    # How time is defined: realtime (clock + flag fall), correspondence
    # (no time limit) or custom (free-form clock values).
    time_mode: str = "correspondence"
    clock_minutes: float = 0.0
    clock_increment: float = 0.0
    move_reminder: float = 0.0
    start_fen: str = ""
    # ``None`` means "use the UCI profile's fixed values".
    override_skill: int | None = None
    override_time: float | None = None

    def fen(self) -> str:
        return self.start_fen.strip() or chess.STARTING_FEN

    @property
    def clock_enabled(self) -> bool:
        return self.time_mode != "correspondence" and self.clock_minutes > 0

    def effective_clock_minutes(self) -> float:
        return self.clock_minutes if self.time_mode != "correspondence" else 0.0

    def effective_clock_increment(self) -> float:
        return self.clock_increment if self.time_mode != "correspondence" else 0.0


PRESETS: dict[str, dict[str, object]] = {
    "standard": {
        "time_mode": "correspondence",
        "start_fen": "",
        "clock_minutes": 0.0,
        "clock_increment": 0.0,
    },
    "blitz": {
        "time_mode": "realtime",
        "start_fen": "",
        "clock_minutes": 3.0,
        "clock_increment": 2.0,
    },
    "rapid": {
        "time_mode": "realtime",
        "start_fen": "",
        "clock_minutes": 10.0,
        "clock_increment": 0.0,
    },
    "odds": {
        "time_mode": "correspondence",
        "start_fen": ODDS_FEN,
        "clock_minutes": 0.0,
        "clock_increment": 0.0,
    },
    "custom": {},
}


def apply_preset(name: str, setup: GameSetup) -> GameSetup:
    """Return *setup* with the preset's board/clock values applied."""
    changes = PRESETS.get(name, {})
    if not changes:
        return setup
    return replace(setup, **changes)


def valid_fen(fen: str) -> bool:
    """Whether *fen* is empty (standard start) or a legal starting position."""
    if not fen.strip():
        return True
    try:
        chess.Board(fen)
    except ValueError:
        return False
    return True


def preset_for_setup(setup: GameSetup) -> str:
    """Best-effort mapping from values back to a preset name."""
    for name in ("standard", "blitz", "rapid", "odds"):
        candidate = apply_preset(name, setup)
        if (
            candidate.start_fen == setup.start_fen
            and candidate.time_mode == setup.time_mode
            and candidate.effective_clock_minutes()
            == setup.effective_clock_minutes()
            and candidate.effective_clock_increment()
            == setup.effective_clock_increment()
        ):
            return name
    return "custom"
