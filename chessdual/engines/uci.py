"""UCI engine adapter.

python-chess implements the UCI protocol (including the asyncio event loop);
this class maps our :class:`ChessEngine` interface onto
:class:`chess.engine.SimpleEngine`.  It works with Stockfish and with any other
UCI-compatible binary, and each :class:`UCIProfile` is a separate engine.
"""

from __future__ import annotations

import threading
import time
from pathlib import Path

import chess
import chess.engine

from ..config import UCIProfile
from ..i18n import tr
from .base import ChessEngine, EngineResult, EngineUnavailable


class UCIEngine(ChessEngine):
    def __init__(
        self,
        profile: UCIProfile,
        *,
        path: str | None = None,
        display_name: str | None = None,
        time_limit: float | None = None,
        depth: int | None = None,
        skill_level: int | None = None,
    ) -> None:
        self.profile = profile
        self.id = f"uci:{profile.id}"
        self.name = display_name or profile.name or tr("engine.uci")
        self.path = path or profile.resolved_path()
        self.time_limit = profile.time_limit if time_limit is None else time_limit
        self.depth = profile.depth if depth is None else depth
        self.skill_level = (
            profile.skill_level if skill_level is None else skill_level
        )

        self._engine: chess.engine.SimpleEngine | None = None
        self._lock = threading.RLock()

    # ------------------------------------------------------------------
    def _ensure(self) -> chess.engine.SimpleEngine:
        if self._engine is not None:
            return self._engine
        path = Path(self.path).expanduser()
        shown = str(path) if str(path) not in {"", "."} else "(auto)"
        if not path.is_file():
            raise EngineUnavailable(tr("error.engine_missing", path=shown))
        try:
            engine = chess.engine.SimpleEngine.popen_uci(str(path))
        except Exception as exc:  # pragma: no cover - depends on the binary
            raise EngineUnavailable(
                tr("error.engine_start_failed", path=shown, detail=exc)
            ) from exc

        options: dict[str, object] = {}
        if "Threads" in engine.options:
            options["Threads"] = max(1, int(self.profile.threads))
        if "Hash" in engine.options:
            options["Hash"] = max(16, int(self.profile.hash_mb))
        if "Skill Level" in engine.options:
            skill = max(0, min(20, int(self.skill_level)))
            options["Skill Level"] = skill
            if "UCI_LimitStrength" in engine.options:
                options["UCI_LimitStrength"] = skill < 20
        if options:
            try:
                engine.configure(options)
            except Exception:
                # A non-Stockfish UCI engine may advertise but reject options.
                pass

        try:
            info = engine.id or {}
            name = info.get("name") or self.name
            self.name = str(name)
        except Exception:
            pass
        self._engine = engine
        return engine

    def _limit(self, time_limit: float | None, depth: int | None) -> chess.engine.Limit:
        depth_value = self.depth if depth is None else depth
        time_value = self.time_limit if time_limit is None else time_limit
        kwargs: dict[str, float | int] = {}
        if depth_value and depth_value > 0:
            kwargs["depth"] = int(depth_value)
        kwargs["time"] = max(0.01, float(time_value))
        return chess.engine.Limit(**kwargs)

    @staticmethod
    def _normalise(result: EngineResult, info: dict, engine_name: str) -> EngineResult:
        result.engine_name = engine_name
        score = info.get("score")
        if isinstance(score, chess.engine.PovScore):
            white = score.pov(chess.WHITE)
            if white.is_mate():
                result.mate = white.mate()
            else:
                result.cp = white.score()
        depth = info.get("depth")
        if isinstance(depth, int):
            result.depth = depth
        nodes = info.get("nodes")
        if isinstance(nodes, int):
            result.nodes = nodes
        nps = info.get("nps")
        if isinstance(nps, int):
            result.nps = nps
        pv = info.get("pv")
        if isinstance(pv, list) and pv and isinstance(pv[0], chess.Move):
            result.pv = list(pv)
        return result

    # ------------------------------------------------------------------
    def best_move(
        self,
        board: chess.Board,
        *,
        time_limit: float = 1.0,
        depth: int | None = None,
    ) -> EngineResult:
        started = time.perf_counter()
        with self._lock:
            engine = self._ensure()
            limit = self._limit(time_limit, depth)
            play_result = engine.play(board, limit)
            info: dict = dict(play_result.info or {})
            move = play_result.move
            if not info:
                # Some engines return an empty info dict from `go`; ask for a
                # quick analysis so the UI still gets a score/PV.
                try:
                    info = dict(engine.analyse(board, chess.engine.Limit(time=0.05)))
                except Exception:
                    info = {}
        result = EngineResult(move=move, engine_name=self.name)
        self._normalise(result, info, self.name)
        result.elapsed = time.perf_counter() - started
        return result

    def analyse(
        self,
        board: chess.Board,
        *,
        time_limit: float = 1.0,
        depth: int | None = None,
    ) -> EngineResult:
        started = time.perf_counter()
        with self._lock:
            engine = self._ensure()
            limit = self._limit(time_limit, depth)
            info = engine.analyse(board, limit, multipv=1)
            if isinstance(info, list):
                info = info[0] if info else {}
            info = dict(info or {})
        result = EngineResult(engine_name=self.name)
        self._normalise(result, info, self.name)
        if result.pv:
            result.move = result.pv[0]
        result.elapsed = time.perf_counter() - started
        return result

    def ping(self) -> tuple[bool, str]:
        try:
            with self._lock:
                engine = self._ensure()
                name = (engine.id or {}).get("name", self.name)
            return True, tr("engine.ready", name=name)
        except Exception as exc:
            return False, str(exc)

    def stop(self) -> None:
        engine = self._engine
        if engine is not None:
            try:
                engine.stop()
            except Exception:
                pass

    def close(self) -> None:
        with self._lock:
            engine, self._engine = self._engine, None
            if engine is None:
                return
            try:
                engine.quit()
            except Exception:
                try:
                    engine.close()
                except Exception:
                    pass

    def force_close(self) -> None:
        """Tear down the transport without waiting for a running search."""
        engine, self._engine = self._engine, None
        if engine is None:
            return
        try:
            engine.close()
        except Exception:
            pass
