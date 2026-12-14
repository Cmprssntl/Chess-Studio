from __future__ import annotations

import unittest

import chess

from chess_studio.config import UCIProfile, find_stockfish
from chess_studio.engines.uci import UCIEngine

STOCKFISH = find_stockfish()


@unittest.skipUnless(STOCKFISH, "Stockfish binary not installed")
class UCIIntegrationTest(unittest.TestCase):
    def test_play_and_analyse(self) -> None:
        profile = UCIProfile(
            id="test-stockfish",
            name="Stockfish",
            path=STOCKFISH or "",
            time_limit=0.2,
            hash_mb=16,
            threads=1,
        )
        engine = UCIEngine(profile)
        try:
            ok, message = engine.ping()
            self.assertTrue(ok, message)
            play = engine.best_move(chess.Board(), time_limit=0.2)
            self.assertIn(play.move, chess.Board().legal_moves)
            analysis = engine.analyse(chess.Board(), time_limit=0.2)
            self.assertIn(analysis.move, chess.Board().legal_moves)
            self.assertIsNotNone(analysis.depth)
            self.assertTrue(analysis.pv)
        finally:
            engine.close()


if __name__ == "__main__":
    unittest.main()
