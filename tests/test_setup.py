from __future__ import annotations

import unittest

import chess

from chess_studio.game.setup import (
    TIME_CONTROLS,
    TIME_MODES,
    EngineParams,
    GameSetup,
    default_reminder,
    normalize_time_mode,
    skill_to_strength,
    strength_to_skill,
    time_category,
    time_control_text,
    time_preset_key,
    valid_fen,
)


class GameSetupTest(unittest.TestCase):
    def test_default_is_standard_start_untimed(self) -> None:
        setup = GameSetup()
        self.assertEqual(setup.fen(), chess.STARTING_FEN)
        self.assertEqual(setup.time_mode, "correspondence")
        self.assertEqual(TIME_MODES, ("realtime", "correspondence"))
        self.assertFalse(setup.clock_enabled)
        self.assertEqual(setup.effective_clock_minutes(), 0.0)
        self.assertEqual(setup.effective_clock_increment(), 0.0)

    def test_lichess_time_categories_match_presets(self) -> None:
        expected = {
            (1, 0): "bullet",
            (2, 1): "bullet",
            (3, 0): "blitz",
            (3, 2): "blitz",
            (5, 0): "blitz",
            (5, 3): "blitz",
            (10, 0): "rapid",
            (10, 5): "rapid",
            (15, 10): "rapid",
            (30, 0): "classical",
            (30, 20): "classical",
        }
        self.assertEqual(set(TIME_CONTROLS), {(float(m), float(i)) for m, i in expected})
        for (minutes, increment), category in expected.items():
            self.assertEqual(time_category(minutes, increment), category)
            key = time_control_text(minutes, increment)
            self.assertEqual(time_preset_key(minutes, increment), key)
        self.assertEqual(time_category(0, 0), "unlimited")
        self.assertEqual(time_category(7, 2), "rapid")
        self.assertEqual(time_preset_key(7, 2), "custom")
        self.assertEqual(time_control_text(5, 3), "5+3")

    def test_default_reminders_by_category(self) -> None:
        self.assertEqual(default_reminder(1, 0), 5.0)
        self.assertEqual(default_reminder(2, 1), 5.0)
        self.assertEqual(default_reminder(3, 0), 10.0)
        self.assertEqual(default_reminder(5, 3), 10.0)
        self.assertEqual(default_reminder(10, 0), 30.0)
        self.assertEqual(default_reminder(15, 10), 30.0)
        self.assertEqual(default_reminder(30, 0), 60.0)
        self.assertEqual(default_reminder(30, 20), 60.0)
        self.assertEqual(default_reminder(7, 2), 30.0)

    def test_time_modes(self) -> None:
        self.assertEqual(normalize_time_mode("unlimited"), "correspondence")
        self.assertEqual(normalize_time_mode("realtime"), "realtime")

        correspondence = GameSetup(
            time_mode="correspondence", clock_minutes=5.0, clock_increment=2.0
        )
        self.assertFalse(correspondence.clock_enabled)
        self.assertEqual(correspondence.effective_clock_minutes(), 0.0)
        self.assertEqual(correspondence.effective_clock_increment(), 0.0)

        realtime = GameSetup(
            time_mode="realtime", clock_minutes=5.0, clock_increment=2.0
        )
        self.assertTrue(realtime.clock_enabled)
        self.assertEqual(realtime.effective_clock_minutes(), 5.0)
        self.assertEqual(realtime.effective_clock_increment(), 2.0)

        zero = GameSetup(time_mode="realtime", clock_minutes=0.0)
        self.assertFalse(zero.clock_enabled)

    def test_strength_mapping(self) -> None:
        self.assertEqual(strength_to_skill(1), 0)
        self.assertEqual(strength_to_skill(8), 20)
        self.assertEqual(skill_to_strength(0), 1)
        self.assertEqual(skill_to_strength(20), 8)
        for level in range(1, 9):
            self.assertEqual(skill_to_strength(strength_to_skill(level)), level)

    def test_engine_params_per_side(self) -> None:
        white = EngineParams(skill=5, time_limit=0.3, depth=4)
        black = EngineParams(skill=17, reasoning="high", allow_resign=False)
        setup = GameSetup(
            white_engine="uci:a",
            black_engine="llm:b",
            white_params=white,
            black_params=black,
        )
        self.assertEqual(setup.params_for(chess.WHITE), white)
        self.assertEqual(setup.params_for(chess.BLACK), black)
        legacy = GameSetup(override_skill=9, override_time=0.6)
        self.assertEqual(legacy.params_for(chess.WHITE).skill, 9)
        self.assertAlmostEqual(legacy.params_for(chess.BLACK).time_limit, 0.6)

    def test_engine_params_dict_round_trip(self) -> None:
        params = EngineParams(
            skill=12, time_limit=0.75, depth=10, reasoning="low", allow_resign=True
        )
        self.assertEqual(EngineParams.from_dict(params.to_dict()), params)
        sanitized = EngineParams.from_dict(
            {
                "skill": 99,
                "time_limit": -2,
                "depth": -1,
                "reasoning": "turbo",
                "allow_resign": "yes",
            }
        )
        self.assertIsNotNone(sanitized)
        assert sanitized is not None
        self.assertEqual(sanitized.skill, 20)
        self.assertAlmostEqual(sanitized.time_limit, 0.01)
        self.assertEqual(sanitized.depth, 0)
        self.assertIsNone(sanitized.reasoning)
        self.assertIsNone(sanitized.allow_resign)
        self.assertIsNone(EngineParams.from_dict("bad"))

    def test_fen_validation(self) -> None:
        self.assertTrue(valid_fen(""))
        self.assertTrue(valid_fen(chess.STARTING_FEN))
        self.assertTrue(valid_fen("4k3/8/8/8/8/8/8/4K3 w - - 0 1"))
        self.assertFalse(valid_fen("not a fen"))
        self.assertFalse(valid_fen("hello world"))


if __name__ == "__main__":
    unittest.main()
