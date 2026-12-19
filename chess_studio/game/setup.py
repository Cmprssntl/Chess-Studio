"""Normalised game setup: sides, board, clock and engine parameters.

The setup dialog produces a :class:`GameSetup`; the controller locks it in for
the whole game so the configuration cannot change mid-game.  Time controls use
the same categories as Lichess: bullet, blitz, rapid and classical.
"""

from __future__ import annotations

from dataclasses import dataclass

import chess

# ``unlimited`` was an earlier third mode.  The setup UI now only offers
# real-time and correspondence (default); old values are migrated in config.
TIME_MODES = ("realtime", "correspondence")
TIME_CATEGORIES = ("bullet", "blitz", "rapid", "classical")

# Standard Lichess-style real-time controls (minutes, increment seconds).
TIME_CONTROLS: tuple[tuple[float, float], ...] = (
    (1.0, 0.0),
    (2.0, 1.0),
    (3.0, 0.0),
    (3.0, 2.0),
    (5.0, 0.0),
    (5.0, 3.0),
    (10.0, 0.0),
    (10.0, 5.0),
    (15.0, 10.0),
    (30.0, 0.0),
    (30.0, 20.0),
)

DEFAULT_TIME_CONTROL: tuple[float, float] = (10.0, 0.0)

# Default "move is taking too long" reminder for each Lichess category.
DEFAULT_REMINDERS: dict[str, float] = {
    "bullet": 5.0,
    "blitz": 10.0,
    "rapid": 30.0,
    "classical": 60.0,
}


_VALID_REASONING = {"unsupported", "off", "on", "low", "high", "max"}


@dataclass(frozen=True)
class EngineParams:
    """Per-game parameter overrides for one engine side.

    ``None`` fields mean "use the engine profile's configured value".  A
    separate :class:`EngineParams` can be supplied for White and Black when
    both sides are engines.
    """

    skill: int | None = None
    time_limit: float | None = None
    depth: int | None = None
    reasoning: str | None = None
    allow_resign: bool | None = None

    def to_dict(self) -> dict[str, object]:
        return {
            "skill": self.skill,
            "time_limit": self.time_limit,
            "depth": self.depth,
            "reasoning": self.reasoning,
            "allow_resign": self.allow_resign,
        }

    @classmethod
    def from_dict(cls, raw: object) -> EngineParams | None:
        if not isinstance(raw, dict):
            return None

        def parse_int(key: str, low: int, high: int) -> int | None:
            value = raw.get(key)
            try:
                parsed = int(value) if value is not None else None
            except (TypeError, ValueError):
                return None
            return None if parsed is None else max(low, min(high, parsed))

        def parse_float(key: str) -> float | None:
            value = raw.get(key)
            try:
                parsed = float(value) if value is not None else None
            except (TypeError, ValueError):
                return None
            return None if parsed is None else max(0.01, parsed)

        reasoning_raw = raw.get("reasoning")
        reasoning = (
            str(reasoning_raw) if reasoning_raw in _VALID_REASONING else None
        )
        allow_resign_raw = raw.get("allow_resign")
        allow_resign = (
            bool(allow_resign_raw)
            if isinstance(allow_resign_raw, bool)
            else None
        )
        return cls(
            skill=parse_int("skill", 0, 20),
            time_limit=parse_float("time_limit"),
            depth=parse_int("depth", 0, 60),
            reasoning=reasoning,
            allow_resign=allow_resign,
        )


@dataclass(frozen=True)
class GameSetup:
    white_engine: str = "human"
    black_engine: str = "uci:uci-stockfish"
    time_limit: float = 0.8
    # realtime | correspondence
    time_mode: str = "correspondence"
    clock_minutes: float = DEFAULT_TIME_CONTROL[0]
    clock_increment: float = DEFAULT_TIME_CONTROL[1]
    move_reminder: float = 0.0
    start_fen: str = ""
    # ``None`` means "use the engine profile's configured values".
    override_skill: int | None = None
    override_time: float | None = None
    override_depth: int | None = None
    override_reasoning: str | None = None
    override_allow_resign: bool | None = None
    # Separate overrides when both sides are UCI/LLM engines.
    white_params: EngineParams | None = None
    black_params: EngineParams | None = None

    def params_for(self, white: bool) -> EngineParams:
        side = self.white_params if white else self.black_params
        if side is not None:
            return side
        return EngineParams(
            skill=self.override_skill,
            time_limit=self.override_time,
            depth=self.override_depth,
            reasoning=self.override_reasoning,
            allow_resign=self.override_allow_resign,
        )

    def fen(self) -> str:
        return self.start_fen.strip() or chess.STARTING_FEN

    @property
    def clock_enabled(self) -> bool:
        return self.time_mode == "realtime" and self.clock_minutes > 0

    def effective_clock_minutes(self) -> float:
        return self.clock_minutes if self.clock_enabled else 0.0

    def effective_clock_increment(self) -> float:
        return self.clock_increment if self.clock_enabled else 0.0


def normalize_time_mode(mode: str) -> str:
    """Map legacy values to the two modes offered by the setup UI."""
    if mode == "realtime":
        return "realtime"
    return "correspondence"


def time_category(minutes: float, increment: float) -> str:
    """Classify a time control using Lichess' estimated-duration rule.

    The estimate is ``minutes + increment * 2 / 3``; the boundaries are
    ``< 3`` bullet, ``< 8`` blitz, ``< 25`` rapid and everything else
    classical.  This gives exactly the groups shown by Lichess:
    1+0/2+1 bullet, 3+0..5+3 blitz, 10+0..15+10 rapid, 30+0/30+20 classical.
    """
    if minutes <= 0:
        return "unlimited"
    estimate = float(minutes) + float(increment) * (2.0 / 3.0)
    if estimate < 3.0:
        return "bullet"
    if estimate < 8.0:
        return "blitz"
    if estimate < 25.0:
        return "rapid"
    return "classical"


def default_reminder(minutes: float, increment: float) -> float:
    """Default per-move reminder (seconds) for a Lichess time category."""
    category = time_category(minutes, increment)
    return DEFAULT_REMINDERS.get(category, DEFAULT_REMINDERS["rapid"])


def time_preset_key(minutes: float, increment: float) -> str:
    """Return ``"5+3"`` for a standard control, or ``"custom"``."""
    for preset_minutes, preset_increment in TIME_CONTROLS:
        if (
            abs(preset_minutes - float(minutes)) < 1e-9
            and abs(preset_increment - float(increment)) < 1e-9
        ):
            return f"{preset_minutes:g}+{preset_increment:g}"
    return "custom"


def time_control_text(minutes: float, increment: float) -> str:
    return f"{float(minutes):g}+{float(increment):g}"


def strength_to_skill(level: int) -> int:
    """Map the Lichess 1-8 strength selector to UCI Skill Level 0-20."""
    level = max(1, min(8, int(level)))
    return max(0, min(20, int(round((level - 1) * 20 / 7))))


def skill_to_strength(skill: int) -> int:
    """Map UCI Skill Level 0-20 to the closest 1-8 strength level."""
    skill = max(0, min(20, int(skill)))
    return max(1, min(8, int(round(skill * 7 / 20)) + 1))


def valid_fen(fen: str) -> bool:
    """Whether *fen* is empty (standard start) or a legal starting position."""
    if not fen.strip():
        return True
    try:
        chess.Board(fen)
    except ValueError:
        return False
    return True
