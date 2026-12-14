from __future__ import annotations

import unittest

import chess

from chess_studio.engines.llm import parse_uci_move


class ParseUciMoveTest(unittest.TestCase):
    def setUp(self) -> None:
        self.board = chess.Board()

    def test_marker_format(self) -> None:
        self.assertEqual(parse_uci_move("MOVE: e2e4", self.board), chess.Move.from_uci("e2e4"))

    def test_plain_uci(self) -> None:
        self.assertEqual(parse_uci_move("e2e4", self.board), chess.Move.from_uci("e2e4"))

    def test_dashed_coordinates(self) -> None:
        self.assertEqual(parse_uci_move("I choose e2-e4.", self.board), chess.Move.from_uci("e2e4"))

    def test_san(self) -> None:
        self.assertEqual(parse_uci_move("Nf3", self.board), chess.Move.from_uci("g1f3"))

    def test_markdown_code_block(self) -> None:
        text = "Here is my move:\n```text\nMOVE: d2d4\n```"
        self.assertEqual(parse_uci_move(text, self.board), chess.Move.from_uci("d2d4"))

    def test_illegal_move_returns_none(self) -> None:
        self.assertIsNone(parse_uci_move("MOVE: e2e5", self.board))

    def test_promotion(self) -> None:
        board = chess.Board("8/P7/8/8/8/8/7k/K7 w - - 0 1")
        self.assertEqual(
            parse_uci_move("MOVE: a7a8q", board),
            chess.Move.from_uci("a7a8q"),
        )

    def test_choose_from_list(self) -> None:
        text = "Legal moves: e2e4, d2d4. I pick d2d4."
        self.assertEqual(parse_uci_move(text, self.board), chess.Move.from_uci("d2d4"))


if __name__ == "__main__":
    unittest.main()
