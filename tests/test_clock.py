from __future__ import annotations

import unittest

import chess

from chess_studio.game.clock import GameClock, format_clock


class GameClockTest(unittest.TestCase):
    def test_disabled_clock_is_a_noop(self) -> None:
        clock = GameClock()
        self.assertFalse(clock.enabled)
        clock.start(now=0.0)
        self.assertFalse(clock.running)
        clock.press(chess.WHITE, now=1.0)
        self.assertIsNone(clock.flagged(now=999.0))

    def test_counts_down_and_increments(self) -> None:
        clock = GameClock(minutes=1.0, increment=2.0)
        clock.start(now=100.0)
        self.assertEqual(clock.remaining_ms(chess.WHITE, now=105.0), 55_000)
        clock.press(chess.WHITE, now=110.0)
        # White spent 10s and gained the 2s increment; Black is now on move.
        self.assertEqual(clock.remaining_ms(chess.WHITE, now=110.0), 52_000)
        self.assertEqual(clock.remaining_ms(chess.BLACK, now=115.0), 55_000)
        self.assertEqual(clock.turn, chess.BLACK)

    def test_flag_fall(self) -> None:
        clock = GameClock(minutes=0.5)
        clock.start(now=0.0)
        self.assertIsNone(clock.flagged(now=29.0))
        self.assertEqual(clock.flagged(now=31.0), chess.WHITE)
        self.assertEqual(clock.remaining_ms(chess.WHITE, now=31.0), 0)

    def test_stop_and_resume(self) -> None:
        clock = GameClock(minutes=1.0)
        clock.start(now=0.0)
        clock.stop(now=20.0)
        self.assertFalse(clock.running)
        self.assertEqual(clock.remaining_ms(chess.WHITE, now=500.0), 40_000)
        clock.start(now=500.0)
        self.assertEqual(clock.remaining_ms(chess.WHITE, now=510.0), 30_000)

    def test_reset_restarts_both_sides(self) -> None:
        clock = GameClock(minutes=1.0, increment=1.0)
        clock.start(now=0.0)
        clock.press(chess.WHITE, now=5.0)
        clock.reset(minutes=2.0, increment=0.0)
        self.assertEqual(clock.white_ms, 120_000)
        self.assertEqual(clock.black_ms, 120_000)
        self.assertEqual(clock.turn, chess.WHITE)
        self.assertFalse(clock.running)

    def test_restore_saved_clock(self) -> None:
        clock = GameClock()
        clock.restore(
            minutes=5.0,
            increment=3.0,
            white_ms=301_000,
            black_ms=298_000,
            turn=chess.BLACK,
            running=True,
            now=100.0,
        )
        self.assertTrue(clock.enabled)
        self.assertEqual(clock.turn, chess.BLACK)
        self.assertEqual(clock.remaining_ms(chess.WHITE, now=105.0), 301_000)
        self.assertEqual(clock.remaining_ms(chess.BLACK, now=105.0), 293_000)
        clock.stop(now=106.0)
        self.assertEqual(clock.black_ms, 292_000)

    def test_restore_disabled_clock_stays_stopped(self) -> None:
        clock = GameClock()
        clock.restore(
            minutes=0.0,
            increment=0.0,
            white_ms=0,
            black_ms=0,
            turn=chess.WHITE,
            running=True,
        )
        self.assertFalse(clock.enabled)
        self.assertFalse(clock.running)

    def test_format_clock(self) -> None:
        self.assertEqual(format_clock(0), "0:00")
        self.assertEqual(format_clock(65_000), "1:05")
        self.assertEqual(format_clock(65_000, pad_minutes=True), "01:05")
        self.assertEqual(format_clock(300_000, pad_minutes=True), "05:00")
        self.assertEqual(format_clock(3_600_000), "1:00:00")
        self.assertEqual(format_clock(3_725_000), "1:02:05")


if __name__ == "__main__":
    unittest.main()
