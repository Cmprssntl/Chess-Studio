from __future__ import annotations

import ast
import json
import unittest
from pathlib import Path

from chess_studio import config
from chess_studio.i18n import (
    LANG_DIR,
    LANGUAGES,
    TRANSLATIONS,
    current_language,
    set_language,
    tr,
)


class I18nTest(unittest.TestCase):
    def tearDown(self) -> None:
        set_language("zh")

    def test_language_files_match_loaded_translations(self) -> None:
        self.assertEqual(
            sorted(TRANSLATIONS), sorted(code for code, _name in LANGUAGES)
        )
        for code, _name in LANGUAGES:
            path = LANG_DIR / f"{code}.json"
            self.assertTrue(path.is_file(), f"missing {path}")
            data = json.loads(path.read_text(encoding="utf-8"))
            self.assertIsInstance(data, dict)
            self.assertEqual(set(data), set(TRANSLATIONS[code]))

    def test_languages_have_the_same_keys(self) -> None:
        zh = set(TRANSLATIONS["zh"])
        en = set(TRANSLATIONS["en"])
        self.assertEqual(zh - en, set())
        self.assertEqual(en - zh, set())

    def test_switch_language(self) -> None:
        set_language("en")
        self.assertEqual(current_language(), "en")
        self.assertEqual(tr("button.start_game"), "New game")
        set_language("zh")
        self.assertEqual(tr("button.start_game"), "开始新对局")

    def test_every_literal_key_is_translated(self) -> None:
        root = Path(config.PROJECT_ROOT)
        used: set[str] = set()
        for path in (root / "chess_studio").rglob("*.py"):
            if path.name == "i18n.py":
                continue
            tree = ast.parse(path.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if not isinstance(node, ast.Call):
                    continue
                if not isinstance(node.func, ast.Name) or node.func.id != "tr":
                    continue
                if not node.args:
                    continue
                first = node.args[0]
                if isinstance(first, ast.Constant) and isinstance(first.value, str):
                    used.add(first.value)
        for language in ("zh", "en"):
            missing = sorted(used - set(TRANSLATIONS[language]))
            self.assertEqual(missing, [], f"{language} is missing {missing}")

    def test_formatting(self) -> None:
        set_language("zh")
        self.assertIn("15", tr("error.profile_missing", id="15"))
        set_language("en")
        self.assertEqual(tr("side.white"), "White")


if __name__ == "__main__":
    unittest.main()
