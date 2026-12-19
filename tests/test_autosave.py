from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

import chess

from chess_studio.game.annotate import good
from chess_studio.game.autosave import (
    SavedGame,
    annotation_from_dict,
    annotation_to_dict,
)
from chess_studio.game.setup import EngineParams


class SavedGameTest(unittest.TestCase):
    def test_round_trip_and_board_reconstruction(self) -> None:
        game = SavedGame(
            start_fen=chess.STARTING_FEN,
            moves=["e2e4", "e7e5", "g1f3"],
            white_engine="human",
            black_engine="uci:uci-stockfish",
            time_mode="realtime",
            clock_minutes=5.0,
            clock_increment=3.0,
            white_ms=301_000,
            black_ms=298_500,
            clock_turn="white",
            clock_running=True,
            paused=False,
            move_reminder=30.0,
            time_limit=1.2,
            override_skill=7,
            override_time=0.9,
            override_depth=16,
            override_reasoning="high",
            override_allow_resign=False,
            white_params=EngineParams(skill=6, time_limit=0.2, depth=5),
            black_params=EngineParams(
                skill=18, reasoning="max", allow_resign=False
            ),
            game_over_text="",
            flipped=True,
            annotations=[annotation_to_dict(good(delta_cp=20)), None, None],
        )
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "autosave.json"
            game.save(path)
            raw = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(raw["moves"], ["e2e4", "e7e5", "g1f3"])
            loaded = SavedGame.load(path)
        self.assertIsNotNone(loaded)
        assert loaded is not None
        self.assertEqual(loaded.white_engine, "human")
        self.assertEqual(loaded.black_engine, "uci:uci-stockfish")
        self.assertEqual(loaded.time_mode, "realtime")
        self.assertEqual(loaded.white_ms, 301_000)
        self.assertEqual(loaded.black_ms, 298_500)
        self.assertTrue(loaded.clock_running)
        self.assertTrue(loaded.flipped)
        self.assertEqual(loaded.override_skill, 7)
        self.assertAlmostEqual(loaded.override_time, 0.9)
        self.assertEqual(loaded.override_depth, 16)
        self.assertEqual(loaded.override_reasoning, "high")
        self.assertFalse(loaded.override_allow_resign)
        self.assertEqual(loaded.white_params, EngineParams(skill=6, time_limit=0.2, depth=5))
        self.assertEqual(
            loaded.black_params,
            EngineParams(skill=18, reasoning="max", allow_resign=False),
        )
        board = loaded.board()
        self.assertIsNotNone(board)
        assert board is not None
        expected = chess.Board()
        for uci in ("e2e4", "e7e5", "g1f3"):
            expected.push(chess.Move.from_uci(uci))
        self.assertEqual(board.fen(), expected.fen())
        annotation = annotation_from_dict(loaded.annotations[0])
        self.assertIsNotNone(annotation)
        assert annotation is not None
        self.assertEqual(annotation.symbol, "!")

    def test_custom_start_fen_round_trip(self) -> None:
        fen = "4k3/8/8/8/8/8/4P3/4K3 w - - 0 1"
        game = SavedGame(start_fen=fen, moves=["e2e4"], time_mode="correspondence")
        board = game.board()
        self.assertIsNotNone(board)
        assert board is not None
        self.assertEqual(len(board.move_stack), 1)
        self.assertEqual(board.root().fen(), fen)

    def test_invalid_moves_or_fen_are_rejected(self) -> None:
        self.assertIsNone(SavedGame(start_fen="not a fen").board())
        self.assertIsNone(SavedGame(moves=["e2e5"]).board())
        self.assertIsNone(SavedGame(moves=["not-a-move"]).board())

    def test_legacy_time_mode_and_bad_overrides(self) -> None:
        loaded = SavedGame.from_dict(
            {
                "time_mode": "unlimited",
                "override_depth": "bad",
                "override_reasoning": "turbo",
                "override_allow_resign": "yes",
            }
        )
        self.assertIsNotNone(loaded)
        assert loaded is not None
        self.assertEqual(loaded.time_mode, "correspondence")
        self.assertIsNone(loaded.override_depth)
        self.assertIsNone(loaded.override_reasoning)
        self.assertIsNone(loaded.override_allow_resign)
        self.assertIsNone(loaded.white_params)
        self.assertIsNone(loaded.black_params)

    def test_invalid_file_returns_none(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "autosave.json"
            path.write_text("{broken", encoding="utf-8")
            self.assertIsNone(SavedGame.load(path))
            path.write_text("[]", encoding="utf-8")
            self.assertIsNone(SavedGame.load(path))

    def test_clear_removes_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "autosave.json"
            SavedGame().save(path)
            self.assertTrue(path.is_file())
            SavedGame.clear(path)
            self.assertFalse(path.is_file())


if __name__ == "__main__":
    unittest.main()
