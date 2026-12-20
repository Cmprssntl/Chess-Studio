from __future__ import annotations

import unittest

from chess_studio.game.controller import GameController
from chess_studio.i18n import set_language


class SavedResultTranslationTest(unittest.TestCase):
    def tearDown(self) -> None:
        set_language("zh-Hans")

    def test_saved_resignation_is_retranslated(self) -> None:
        set_language("en")
        self.assertEqual(
            GameController._localize_game_over_text("黑方胜 · 对手认输"),
            "Black wins · opponent resigned",
        )
        self.assertEqual(
            GameController._localize_game_over_text("白方（Stockfish）认输 · 黑方 胜"),
            "White (Stockfish) resigned · Black wins",
        )
        set_language("zh-Hans")
        self.assertEqual(
            GameController._localize_game_over_text("Black wins · opponent resigned"),
            "黑方胜 · 对手认输",
        )

    def test_saved_forfeit_is_retranslated(self) -> None:
        set_language("en")
        self.assertEqual(
            GameController._localize_game_over_text("黑方 胜 · 超时"),
            "Black wins · time forfeit",
        )

    def test_unknown_text_is_preserved(self) -> None:
        self.assertEqual(
            GameController._localize_game_over_text("custom result text"),
            "custom result text",
        )


if __name__ == "__main__":
    unittest.main()
