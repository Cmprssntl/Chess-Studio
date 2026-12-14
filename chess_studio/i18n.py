"""JSON-based i18n layer.

UI strings live in ``chess_studio/lang/<code>.json`` so translators can edit
plain JSON without touching Python.  Every file is a flat ``key -> text``
object; the keys are shared across languages and missing keys fall back to the
default language (then to the key itself).

Changing the language in the settings dialog restarts the window, which is the
simplest reliable way to retranslate every widget (including Qt's layout size
hints).
"""

from __future__ import annotations

import json
from pathlib import Path

LANG_DIR = Path(__file__).with_name("lang")

LANGUAGES: tuple[tuple[str, str], ...] = (
    ("zh", "中文"),
    ("en", "English"),
)

DEFAULT_LANGUAGE = "zh"
_current = DEFAULT_LANGUAGE


def _load(language: str) -> dict[str, str]:
    path = LANG_DIR / f"{language}.json"
    with path.open(encoding="utf-8") as handle:
        data = json.load(handle)
    if not isinstance(data, dict):
        raise ValueError(f"{path} must contain a JSON object of key -> text")
    return {str(key): str(value) for key, value in data.items()}


TRANSLATIONS: dict[str, dict[str, str]] = {
    code: _load(code) for code, _name in LANGUAGES
}


def set_language(language: str) -> None:
    global _current
    _current = language if language in dict(LANGUAGES) else DEFAULT_LANGUAGE


def current_language() -> str:
    return _current


def tr(key: str, **kwargs: object) -> str:
    text = TRANSLATIONS.get(_current, {}).get(key)
    if text is None:
        text = TRANSLATIONS[DEFAULT_LANGUAGE].get(key, key)
    if kwargs:
        try:
            return text.format(**kwargs)
        except (KeyError, ValueError):
            return text
    return text
