"""Save and restore the current game across application restarts.

The file lives next to ``settings.json`` in the user config directory (never
inside the repository) and is written whenever the main window closes.
Only the authored game state is stored: start FEN, moves, players, clock,
setup values, outcome text and move annotations.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

import chess

from .annotate import MoveAnnotation
from .setup import EngineParams


def autosave_path() -> Path:
    from ..config import config_dir

    return config_dir() / "autosave.json"


def annotation_to_dict(annotation: MoveAnnotation | None) -> dict[str, Any] | None:
    if annotation is None:
        return None
    return {
        "category": annotation.category,
        "symbol": annotation.symbol,
        "label_key": annotation.label_key,
        "delta_cp": annotation.delta_cp,
        "loss_cp": annotation.loss_cp,
    }


def annotation_from_dict(data: Any) -> MoveAnnotation | None:
    if not isinstance(data, dict):
        return None
    category = str(data.get("category") or "normal")
    symbol = str(data.get("symbol") or "")
    label_key = str(data.get("label_key") or f"annotation.{category}")
    delta = data.get("delta_cp")
    loss = data.get("loss_cp")
    return MoveAnnotation(
        category=category,
        symbol=symbol,
        label_key=label_key,
        delta_cp=int(delta) if isinstance(delta, (int, float)) else None,
        loss_cp=int(loss) if isinstance(loss, (int, float)) else None,
    )


@dataclass
class SavedGame:
    start_fen: str = chess.STARTING_FEN
    moves: list[str] = field(default_factory=list)
    white_engine: str = "human"
    black_engine: str = "human"
    time_mode: str = "correspondence"
    clock_minutes: float = 0.0
    clock_increment: float = 0.0
    white_ms: int = 0
    black_ms: int = 0
    clock_turn: str = "white"
    clock_running: bool = False
    paused: bool = False
    move_reminder: float = 0.0
    time_limit: float = 0.8
    override_skill: int | None = None
    override_time: float | None = None
    override_depth: int | None = None
    override_reasoning: str | None = None
    override_allow_resign: bool | None = None
    white_params: EngineParams | None = None
    black_params: EngineParams | None = None
    game_over_text: str = ""
    flipped: bool = False
    annotations: list[dict[str, Any] | None] = field(default_factory=list)
    saved_at: str = ""

    def board(self) -> chess.Board | None:
        """Rebuild the board, returning ``None`` if the saved data is invalid."""
        try:
            board = chess.Board(self.start_fen or chess.STARTING_FEN)
        except ValueError:
            return None
        for raw in self.moves:
            try:
                move = chess.Move.from_uci(str(raw))
            except (ValueError, TypeError):
                return None
            try:
                if move not in board.legal_moves:
                    return None
                board.push(move)
            except Exception:  # noqa: BLE001 - corrupted saves are discarded
                return None
        return board

    def to_dict(self) -> dict[str, Any]:
        return {
            "version": 1,
            "saved_at": self.saved_at
            or datetime.now().astimezone().isoformat(timespec="seconds"),
            "start_fen": self.start_fen,
            "moves": list(self.moves),
            "white_engine": self.white_engine,
            "black_engine": self.black_engine,
            "time_mode": self.time_mode,
            "clock_minutes": self.clock_minutes,
            "clock_increment": self.clock_increment,
            "white_ms": self.white_ms,
            "black_ms": self.black_ms,
            "clock_turn": self.clock_turn,
            "clock_running": self.clock_running,
            "paused": self.paused,
            "move_reminder": self.move_reminder,
            "time_limit": self.time_limit,
            "override_skill": self.override_skill,
            "override_time": self.override_time,
            "override_depth": self.override_depth,
            "override_reasoning": self.override_reasoning,
            "override_allow_resign": self.override_allow_resign,
            "white_params": (
                self.white_params.to_dict() if self.white_params is not None else None
            ),
            "black_params": (
                self.black_params.to_dict() if self.black_params is not None else None
            ),
            "game_over_text": self.game_over_text,
            "flipped": self.flipped,
            "annotations": list(self.annotations),
        }

    @classmethod
    def from_dict(cls, raw: Any) -> SavedGame | None:
        if not isinstance(raw, dict):
            return None

        def number(key: str, default: float) -> float:
            value = raw.get(key, default)
            try:
                return float(value)
            except (TypeError, ValueError):
                return default

        def integer(key: str, default: int) -> int:
            value = raw.get(key, default)
            try:
                return int(value)
            except (TypeError, ValueError):
                return default

        raw_moves = raw.get("moves", [])
        moves = (
            [str(item) for item in raw_moves if isinstance(item, str)]
            if isinstance(raw_moves, list)
            else []
        )
        raw_ann = raw.get("annotations", [])
        annotations = list(raw_ann) if isinstance(raw_ann, list) else []
        raw_skill = raw.get("override_skill")
        raw_time = raw.get("override_time")
        try:
            override_skill = int(raw_skill) if raw_skill is not None else None
        except (TypeError, ValueError):
            override_skill = None
        try:
            override_time = float(raw_time) if raw_time is not None else None
        except (TypeError, ValueError):
            override_time = None
        raw_depth = raw.get("override_depth")
        try:
            override_depth = int(raw_depth) if raw_depth is not None else None
        except (TypeError, ValueError):
            override_depth = None
        if override_depth is not None:
            override_depth = max(0, min(60, override_depth))
        raw_reasoning = raw.get("override_reasoning")
        valid_reasoning = {"unsupported", "off", "on", "low", "high", "max"}
        override_reasoning = (
            str(raw_reasoning) if raw_reasoning in valid_reasoning else None
        )
        raw_allow_resign = raw.get("override_allow_resign")
        override_allow_resign = (
            bool(raw_allow_resign) if isinstance(raw_allow_resign, bool) else None
        )
        raw_mode = str(raw.get("time_mode") or "correspondence")
        time_mode = "realtime" if raw_mode == "realtime" else "correspondence"
        clock_turn = "white" if raw.get("clock_turn") != "black" else "black"
        return cls(
            start_fen=str(raw.get("start_fen") or chess.STARTING_FEN),
            moves=moves,
            white_engine=str(raw.get("white_engine") or "human"),
            black_engine=str(raw.get("black_engine") or "human"),
            time_mode=time_mode,
            clock_minutes=max(0.0, number("clock_minutes", 0.0)),
            clock_increment=max(0.0, number("clock_increment", 0.0)),
            white_ms=max(0, integer("white_ms", 0)),
            black_ms=max(0, integer("black_ms", 0)),
            clock_turn=clock_turn,
            clock_running=bool(raw.get("clock_running", False)),
            paused=bool(raw.get("paused", False)),
            move_reminder=max(0.0, number("move_reminder", 0.0)),
            time_limit=max(0.01, number("time_limit", 0.8)),
            override_skill=override_skill,
            override_time=override_time,
            override_depth=override_depth,
            override_reasoning=override_reasoning,
            override_allow_resign=override_allow_resign,
            white_params=EngineParams.from_dict(raw.get("white_params")),
            black_params=EngineParams.from_dict(raw.get("black_params")),
            game_over_text=str(raw.get("game_over_text") or ""),
            flipped=bool(raw.get("flipped", False)),
            annotations=annotations,
            saved_at=str(raw.get("saved_at") or ""),
        )

    def save(self, path: Path | None = None) -> None:
        target = path or autosave_path()
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            temporary = target.with_suffix(target.suffix + ".tmp")
            temporary.write_text(
                json.dumps(self.to_dict(), ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )
            temporary.replace(target)
        except OSError:
            # Never prevent the app from closing because of a read-only home.
            pass

    @classmethod
    def load(cls, path: Path | None = None) -> SavedGame | None:
        source = path or autosave_path()
        try:
            raw = json.loads(source.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        return cls.from_dict(raw)

    @classmethod
    def clear(cls, path: Path | None = None) -> None:
        target = path or autosave_path()
        try:
            target.unlink(missing_ok=True)
        except OSError:
            pass
