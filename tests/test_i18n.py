from __future__ import annotations

import ast
import json
import unittest
from pathlib import Path

from chess_studio import config
from chess_studio.i18n import (
    DEFAULT_LANGUAGE,
    LANG_DIR,
    LANGUAGES,
    TRANSLATIONS,
    available_language_tags,
    current_language,
    normalize_language_tag,
    resolve_language,
    set_language,
    tr,
)


class I18nTest(unittest.TestCase):
    def tearDown(self) -> None:
        set_language("zh-Hans")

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
        source = set(TRANSLATIONS[DEFAULT_LANGUAGE])
        for tag in TRANSLATIONS:
            with self.subTest(language=tag):
                self.assertEqual(source - set(TRANSLATIONS[tag]), set())
                self.assertEqual(set(TRANSLATIONS[tag]) - source, set())

    def test_bcp47_normalisation_and_resolution(self) -> None:
        self.assertEqual(normalize_language_tag("ZH_hans"), "zh-Hans")
        self.assertEqual(normalize_language_tag("en_us"), "en-US")
        self.assertEqual(normalize_language_tag("pt-br"), "pt-BR")
        self.assertIsNone(normalize_language_tag("not a tag!"))
        self.assertIsNone(normalize_language_tag(""))
        self.assertEqual(resolve_language("zh"), "zh-Hans")
        self.assertEqual(resolve_language("zh-CN"), "zh-Hans")
        self.assertEqual(resolve_language("en-US"), "en")
        self.assertEqual(resolve_language("zh-Hans-CN"), "zh-Hans")
        self.assertEqual(resolve_language("zh-TW"), "zh-Hant")
        self.assertEqual(resolve_language("zh_Hant_TW"), "zh-Hant")
        self.assertEqual(resolve_language("ja-JP"), "ja")
        self.assertEqual(resolve_language("fr_FR"), "fr")
        self.assertEqual(resolve_language("de-DE-1996"), "de")
        self.assertIsNone(resolve_language("xx-YY"))

    def test_every_language_file_is_selectable(self) -> None:
        self.assertGreaterEqual(len(TRANSLATIONS), 10)
        self.assertEqual(
            set(available_language_tags()), set(TRANSLATIONS)
        )
        for tag in TRANSLATIONS:
            with self.subTest(tag=tag):
                set_language(tag)
                self.assertEqual(current_language(), tag)
                self.assertEqual(
                    tr("button.start_game"),
                    TRANSLATIONS[tag]["button.start_game"],
                )
        for tag in LANGUAGES:
            path = LANG_DIR / f"{tag[0]}.json"
            self.assertTrue(path.is_file(), f"missing {path}")
            self.assertIsNotNone(normalize_language_tag(path.stem))

    def test_switch_language(self) -> None:
        set_language("en")
        self.assertEqual(current_language(), "en")
        self.assertEqual(tr("button.start_game"), "New game")
        set_language("zh-Hans")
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
        for language in TRANSLATIONS:
            missing = sorted(used - set(TRANSLATIONS[language]))
            self.assertEqual(missing, [], f"{language} is missing {missing}")

    def test_formatting(self) -> None:
        set_language("zh-Hans")
        self.assertIn("15", tr("error.profile_missing", id="15"))
        set_language("en")
        self.assertEqual(tr("side.white"), "White")


if __name__ == "__main__":
    unittest.main()
