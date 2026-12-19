"""JSON-based i18n layer with BCP 47 language tags.

UI strings live in ``chess_studio/lang/<tag>.json`` where *tag* is a BCP 47
language tag (``zh-Hans``, ``en``, ``es``, ``pt`` …).  Every file is a flat
``key -> text`` object; missing keys fall back to the default language
(Simplified Chinese) and then to the key itself.

All JSON files found in ``lang/`` are discovered automatically, and any BCP 47
tag that resolves to one of them can be selected as the UI language.  Changing
the language in the settings dialog rebuilds the main window.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

LANG_DIR = Path(__file__).with_name("lang")

DEFAULT_LANGUAGE = "zh-Hans"

# Native display names for the common bundled languages.  Tags themselves are
# canonical BCP 47 tags; unknown discovered files fall back to their tag as name.
LANGUAGE_NAMES: dict[str, str] = {
    "zh-Hans": "简体中文",
    "zh-Hant": "繁體中文",
    "en": "English",
    "es": "Español",
    "fr": "Français",
    "de": "Deutsch",
    "it": "Italiano",
    "pt": "Português",
    "ru": "Русский",
    "ja": "日本語",
    "ko": "한국어",
    "ar": "العربية",
    "hi": "हिन्दी",
    "tr": "Türkçe",
    "id": "Bahasa Indonesia",
    "vi": "Tiếng Việt",
    "th": "ไทย",
    "nl": "Nederlands",
    "pl": "Polski",
    "uk": "Українська",
}

# Preferred order for the language picker; any other valid JSON file is
# appended automatically.
_PREFERRED_ORDER: tuple[str, ...] = (
    "zh-Hans",
    "zh-Hant",
    "en",
    "es",
    "fr",
    "de",
    "it",
    "pt",
    "ru",
    "ja",
    "ko",
    "ar",
    "hi",
    "tr",
    "id",
    "vi",
    "th",
    "nl",
    "pl",
    "uk",
)

_PART_RE = re.compile(r"^[A-Za-z0-9]{1,8}$")
_LANGUAGE_RE = re.compile(r"^[A-Za-z]{1,8}$")


def normalize_language_tag(tag: object) -> str | None:
    """Normalise a BCP 47-like tag to canonical case, or return ``None``.

    Both ``-`` and ``_`` separators are accepted.  The parser is intentionally
    permissive so any language tag whose JSON file exists can be used.
    """
    if not isinstance(tag, str):
        return None
    raw = tag.strip().replace("_", "-")
    if not raw or len(raw) > 64:
        return None
    parts = raw.split("-")
    if any(not part or not _PART_RE.fullmatch(part) for part in parts):
        return None
    if not _LANGUAGE_RE.fullmatch(parts[0]):
        return None
    normalized = [parts[0].lower()]
    for part in parts[1:]:
        if len(part) == 4 and part.isalpha():
            normalized.append(part.title())  # script subtag, e.g. Hans
        elif len(part) == 2 and part.isalpha():
            normalized.append(part.upper())  # region subtag, e.g. US
        elif len(part) == 3 and part.isdigit():
            normalized.append(part)
        else:
            normalized.append(part.lower())
    return "-".join(normalized)


def _load_path(path: Path) -> dict[str, str]:
    with path.open(encoding="utf-8") as handle:
        data = json.load(handle)
    if not isinstance(data, dict):
        raise ValueError(f"{path} must contain a JSON object of key -> text")
    return {str(key): str(value) for key, value in data.items()}


def _discover_languages() -> tuple[tuple[str, Path], ...]:
    found: dict[str, Path] = {}
    for path in sorted(LANG_DIR.glob("*.json")):
        tag = normalize_language_tag(path.stem)
        if tag is not None and tag not in found:
            found[tag] = path
    ordered = [tag for tag in _PREFERRED_ORDER if tag in found]
    ordered.extend(sorted(tag for tag in found if tag not in ordered))
    return tuple((tag, found[tag]) for tag in ordered)


_LANGUAGE_FILES = _discover_languages()
_LANGUAGE_PATHS: dict[str, Path] = dict(_LANGUAGE_FILES)

#: ``(BCP 47 tag, display name)`` for every translation file found on disk.
LANGUAGES: tuple[tuple[str, str], ...] = tuple(
    (tag, LANGUAGE_NAMES.get(tag, tag)) for tag, _path in _LANGUAGE_FILES
)

TRANSLATIONS: dict[str, dict[str, str]] = {
    tag: _load_path(path) for tag, path in _LANGUAGE_FILES
}

_LEGACY_ALIASES: dict[str, str] = {
    "zh": "zh-Hans",
    "zh-cn": "zh-Hans",
    "zh-sg": "zh-Hans",
    "zh-tw": "zh-Hant",
    "zh-hk": "zh-Hant",
    "zh-mo": "zh-Hant",
}

_current = DEFAULT_LANGUAGE


def available_language_tags() -> tuple[str, ...]:
    """Every BCP 47 tag that has a discovered translation file."""
    return tuple(tag for tag, _path in _LANGUAGE_FILES)


def resolve_language(language: object) -> str | None:
    """Resolve any BCP 47 tag to an available translation tag, if possible.

    Exact matches win.  Common aliases (``zh`` / ``zh-CN`` -> ``zh-Hans``) and
    BCP 47 prefix fallbacks (``en-US`` -> ``en``, ``zh-Hans-CN`` -> ``zh-Hans``)
    are also supported.
    """
    tag = normalize_language_tag(language)
    if tag is None:
        return None
    if tag in TRANSLATIONS:
        return tag
    lowered = tag.lower()
    if lowered in _LEGACY_ALIASES:
        candidate = _LEGACY_ALIASES[lowered]
        if candidate in TRANSLATIONS:
            return candidate
    parts = tag.split("-")
    for length in range(len(parts) - 1, 0, -1):
        candidate = "-".join(parts[:length])
        if candidate in TRANSLATIONS:
            return candidate
        alias = _LEGACY_ALIASES.get(candidate.lower())
        if alias is not None and alias in TRANSLATIONS:
            return alias
    return None


def language_name(tag: str) -> str:
    return LANGUAGE_NAMES.get(tag, tag)


def set_language(language: object) -> None:
    global _current
    resolved = resolve_language(language)
    _current = resolved if resolved is not None else DEFAULT_LANGUAGE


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
