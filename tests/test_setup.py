from __future__ import annotations

import unittest

import chess

from chess_studio.game.setup import (
    ODDS_FEN,
    GameSetup,
    apply_preset,
    preset_for_setup,
    valid_fen,
)


class GameSetupTest(unittest.TestCase):
    def test_default_is_standard_start(self) -> None:
        setup = GameSetup()
        self.assertEqual(setup.fen(), chess.STARTING_FEN)
        self.assertEqual(setup.time_mode, "correspondence")
        self.assertFalse(setup.clock_enabled)
        self.assertEqual(preset_for_setup(setup), "standard")

    def test_presets(self) -> None:
        standard = GameSetup()
        blitz = apply_preset("blitz", standard)
        self.assertEqual(blitz.time_mode, "realtime")
        self.assertEqual((blitz.clock_minutes, blitz.clock_increment), (3.0, 2.0))
        self.assertTrue(blitz.clock_enabled)
        self.assertEqual(preset_for_setup(blitz), "blitz")

        rapid = apply_preset("rapid", standard)
        self.assertEqual(rapid.time_mode, "realtime")
        self.assertEqual((rapid.clock_minutes, rapid.clock_increment), (10.0, 0.0))
        self.assertEqual(preset_for_setup(rapid), "rapid")

        odds = apply_preset("odds", standard)
        self.assertEqual(odds.time_mode, "correspondence")
        self.assertEqual(odds.start_fen, ODDS_FEN)
        self.assertEqual(preset_for_setup(odds), "odds")
        board = chess.Board(odds.fen())
        self.assertIsNone(board.piece_at(chess.D1))

        custom = apply_preset("custom", standard)
        self.assertEqual(custom, standard)

    def test_preset_round_trip_keeps_other_fields(self) -> None:
        setup = GameSetup(
            white_engine="human",
            override_skill=5,
            move_reminder=12.0,
            start_fen="",
        )
        blitz = apply_preset("blitz", setup)
        self.assertEqual(blitz.override_skill, 5)
        self.assertEqual(blitz.move_reminder, 12.0)
        self.assertEqual(preset_for_setup(blitz), "blitz")

    def test_time_modes(self) -> None:
        correspondence = GameSetup(
            time_mode="correspondence", clock_minutes=5.0, clock_increment=2.0
        )
        self.assertFalse(correspondence.clock_enabled)
        self.assertEqual(correspondence.effective_clock_minutes(), 0.0)
        self.assertEqual(correspondence.effective_clock_increment(), 0.0)
        self.assertEqual(preset_for_setup(correspondence), "standard")

        realtime = GameSetup(
            time_mode="realtime", clock_minutes=5.0, clock_increment=2.0
        )
        self.assertTrue(realtime.clock_enabled)
        self.assertEqual(preset_for_setup(realtime), "custom")

        custom = GameSetup(
            time_mode="custom", clock_minutes=5.0, clock_increment=2.0
        )
        self.assertTrue(custom.clock_enabled)
        self.assertEqual(custom.effective_clock_minutes(), 5.0)
        self.assertEqual(preset_for_setup(custom), "custom")

    def test_fen_validation(self) -> None:
        self.assertTrue(valid_fen(""))
        self.assertTrue(valid_fen(chess.STARTING_FEN))
        self.assertTrue(valid_fen(ODDS_FEN))
        self.assertFalse(valid_fen("not a fen"))
        self.assertFalse(valid_fen("hello world"))


if __name__ == "__main__":
    unittest.main()
