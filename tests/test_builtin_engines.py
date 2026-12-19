from __future__ import annotations

import unittest

import chess

from chess_studio.config import AppSettings
from chess_studio.engines.base import EngineUnavailable
from chess_studio.engines.builtin import GreedyEngine, MinimaxEngine, RandomEngine, evaluate
from chess_studio.engines.registry import create_engine, engine_name, engine_options


class BuiltinEngineTest(unittest.TestCase):
    def test_each_engine_returns_a_legal_move(self) -> None:
        board = chess.Board()
        for engine in (
            RandomEngine(seed=1),
            GreedyEngine(seed=1),
            MinimaxEngine(depth=2, seed=1),
        ):
            with self.subTest(engine=engine.name):
                result = engine.best_move(board, time_limit=0.1)
                self.assertIsNotNone(result.move)
                self.assertIn(result.move, board.legal_moves)

    def test_minimax_finds_mate_in_one(self) -> None:
        # White: Qg7# is available; black king on h8, white queen on g6, king f6.
        board = chess.Board("7k/8/5KQ1/8/8/8/8/8 w - - 0 1")
        result = MinimaxEngine(depth=2, seed=1).best_move(board, time_limit=0.1)
        self.assertIsNotNone(result.move)
        board.push(result.move)
        self.assertTrue(board.is_checkmate(), f"{result.move} did not mate")

    def test_evaluation_prefers_extra_queen(self) -> None:
        board = chess.Board("7k/8/8/8/8/8/8/Q6K w - - 0 1")
        self.assertGreater(evaluate(board), 500)

    def test_registry(self) -> None:
        settings = AppSettings()
        ids = {option.id for option in engine_options(settings)}
        self.assertTrue({"human", "minimax", "greedy", "random"} <= ids)
        self.assertTrue(any(option.kind == "uci" for option in engine_options(settings)))
        self.assertTrue(any(option.kind == "llm" for option in engine_options(settings)))
        self.assertIsNone(create_engine("human", settings))
        self.assertEqual(create_engine("random", settings).id, "random")
        self.assertEqual(engine_name(settings, "uci:missing"), "uci:missing")
        with self.assertRaises(EngineUnavailable):
            create_engine("uci:missing", settings)
        with self.assertRaises(EngineUnavailable):
            create_engine("llm:missing", settings)

    def test_uci_game_overrides_do_not_mutate_profile(self) -> None:
        settings = AppSettings()
        profile = settings.uci_profiles[0]
        engine = create_engine(
            f"uci:{profile.id}",
            settings,
            time_limit=0.2,
            skill_level=5,
            depth=7,
        )
        self.assertIsNotNone(engine)
        assert engine is not None
        self.assertAlmostEqual(engine.time_limit, 0.2)
        self.assertEqual(engine.skill_level, 5)
        self.assertEqual(engine.depth, 7)
        self.assertEqual(profile.skill_level, 20)
        self.assertEqual(profile.depth, 0)


if __name__ == "__main__":
    unittest.main()
