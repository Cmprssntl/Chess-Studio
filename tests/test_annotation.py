from __future__ import annotations

import unittest

import chess
import chess.pgn

from chess_studio.engines.base import EngineResult
from chess_studio.game.annotate import (
    apply_pgn_annotations,
    blunder,
    brilliant,
    classify_move,
    good,
    inaccuracy,
    mistake,
    normal,
    pgn_to_text,
    white_cp,
)


class ClassifyMoveTest(unittest.TestCase):
    def test_best_move_is_good(self) -> None:
        move = chess.Move.from_uci("e2e4")
        before = EngineResult(cp=20, move=move)
        after = EngineResult(cp=20)
        annotation = classify_move(before, after, chess.WHITE, move, move)
        self.assertIsNotNone(annotation)
        assert annotation is not None
        self.assertEqual(annotation.symbol, "!")
        self.assertEqual(annotation.category, "good")

    def test_large_gain_with_best_move_is_brilliant(self) -> None:
        move = chess.Move.from_uci("e2e4")
        before = EngineResult(cp=0, move=move)
        after = EngineResult(cp=200)
        annotation = classify_move(before, after, chess.WHITE, move, move)
        assert annotation is not None
        self.assertEqual(annotation.symbol, "!!")

    def test_big_gain_in_a_lost_position_is_good_not_brilliant(self) -> None:
        move = chess.Move.from_uci("e2e4")
        annotation = classify_move(
            EngineResult(cp=-500, move=move),
            EngineResult(cp=-300),
            chess.WHITE,
            move,
            move,
        )
        assert annotation is not None
        self.assertEqual(annotation.category, "good")

    def test_best_move_is_not_punished_by_deeper_search(self) -> None:
        move = chess.Move.from_uci("e2e4")
        annotation = classify_move(
            EngineResult(cp=0, move=move),
            EngineResult(cp=-500),
            chess.WHITE,
            move,
            move,
        )
        assert annotation is not None
        self.assertEqual(annotation.category, "good")

    def test_loss_thresholds(self) -> None:
        move = chess.Move.from_uci("e2e4")
        before = EngineResult(cp=0, move=move)
        for loss, category, symbol in (
            (60, "inaccuracy", "?!"),
            (200, "mistake", "?"),
            (400, "blunder", "??"),
        ):
            with self.subTest(loss=loss):
                after = EngineResult(cp=-loss)
                annotation = classify_move(before, after, chess.WHITE, move, None)
                assert annotation is not None
                self.assertEqual(annotation.category, category)
                self.assertEqual(annotation.symbol, symbol)
                self.assertEqual(annotation.loss_cp, loss)

    def test_small_loss_without_best_move_is_normal(self) -> None:
        move = chess.Move.from_uci("e2e4")
        annotation = classify_move(
            EngineResult(cp=0, move=move),
            EngineResult(cp=-20),
            chess.WHITE,
            move,
            None,
        )
        assert annotation is not None
        self.assertEqual(annotation.category, "normal")
        self.assertEqual(annotation.symbol, "")

    def test_black_perspective(self) -> None:
        move = chess.Move.from_uci("e7e5")
        # White's score rises by 100, so Black lost 100 centipawns.
        annotation = classify_move(
            EngineResult(cp=0, move=move),
            EngineResult(cp=100),
            chess.BLACK,
            move,
            None,
        )
        assert annotation is not None
        self.assertEqual(annotation.category, "inaccuracy")
        self.assertEqual(annotation.loss_cp, 100)

    def test_mate_scores(self) -> None:
        self.assertGreater(white_cp(EngineResult(mate=2)) or 0, 9000)
        self.assertLess(white_cp(EngineResult(mate=-2)) or 0, -9000)
        move = chess.Move.from_uci("e2e4")
        annotation = classify_move(
            EngineResult(cp=0, move=move),
            EngineResult(mate=2),
            chess.WHITE,
            move,
            move,
        )
        assert annotation is not None
        self.assertEqual(annotation.category, "brilliant")

    def test_missing_evaluation(self) -> None:
        move = chess.Move.from_uci("e2e4")
        self.assertIsNone(classify_move(None, EngineResult(cp=0), chess.WHITE, move))

    def test_factory_symbols(self) -> None:
        self.assertEqual(good().symbol, "!")
        self.assertEqual(brilliant().symbol, "!!")
        self.assertEqual(inaccuracy().symbol, "?!")
        self.assertEqual(mistake().symbol, "?")
        self.assertEqual(blunder().symbol, "??")
        self.assertEqual(normal().symbol, "")


class PgnAnnotationTest(unittest.TestCase):
    def test_pgn_uses_symbolic_suffixes(self) -> None:
        board = chess.Board()
        for uci in ("e2e4", "e7e5", "g1f3", "b8c6", "f1b5"):
            board.push(chess.Move.from_uci(uci))
        game = chess.pgn.Game.from_board(board)
        apply_pgn_annotations(
            game,
            [good(), brilliant(), inaccuracy(), mistake(), blunder()],
        )
        text = pgn_to_text(game)
        self.assertIn("1. e4! e5!! 2. Nf3?! Nc6? 3. Bb5??", text)
        self.assertNotIn("$", text)

    def test_normal_annotation_has_no_nag(self) -> None:
        board = chess.Board()
        board.push(chess.Move.from_uci("e2e4"))
        game = chess.pgn.Game.from_board(board)
        apply_pgn_annotations(game, [normal()])
        self.assertNotIn("$", pgn_to_text(game))


if __name__ == "__main__":
    unittest.main()
