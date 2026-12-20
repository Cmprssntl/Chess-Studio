"""Persistent application settings.

Engines and LLMs are configured as *profiles*, so the user can keep several
UCI binaries and several LLM providers side by side and pick one per game.
The file lives outside the repository (``~/.config/chess-studio``) and can be
redirected with ``CHESS_STUDIO_CONFIG_DIR``.
"""

from __future__ import annotations

import json
import os
import shutil
import sys
import uuid
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path
from typing import Any

from .i18n import DEFAULT_LANGUAGE, resolve_language

APP_NAME = "Chess Studio"
PROJECT_ROOT = Path(__file__).resolve().parent.parent


def user_data_dir() -> Path:
    """Per-user writable data directory for bundled (frozen) apps."""
    override = os.environ.get("CHESS_STUDIO_DATA_DIR")
    if override:
        return Path(override).expanduser()
    if sys.platform == "win32":
        base = os.environ.get("LOCALAPPDATA")
        root = Path(base) if base else Path.home() / "AppData" / "Local"
    elif sys.platform == "darwin":
        root = Path.home() / "Library" / "Application Support"
    else:
        base = os.environ.get("XDG_DATA_HOME")
        root = Path(base) if base else Path.home() / ".local" / "share"
    return root / "chess-studio"


def _install_dir() -> Path | None:
    """Directory that contains a frozen application, if any."""
    if not getattr(sys, "frozen", False):
        return None
    exe = Path(sys.executable).resolve()
    base = exe.parent
    # macOS app bundles keep the executable in Contents/MacOS and resources
    # in Contents/Resources.  Walk up to the .app via the parent chain so the
    # marker is found in the folder containing the bundle, where the portable
    # archive places it.  The portable root is then Contents/Resources
    # (whose parent is the bundle), but settings are placed in Contents.
    if sys.platform == "darwin" and base.name == "MacOS":
        return base.parent
    return base


def _portable_base() -> Path | None:
    """Portable marker directory or parent of an ``app/`` bundle.

    Only applies to frozen builds: a source checkout must never accidentally
    switch into portable mode just because a marker file exists in the repo.
    """
    install = _install_dir()
    if install is None:
        return None
    candidates = [install, install.parent]
    if sys.platform == "darwin" and install.name == "Contents":
        candidates.append(install.parent.parent)
    for directory in candidates:
        for marker in (".portable", "portable.flag"):
            if (directory / marker).is_file():
                return directory
    return None


def config_dir() -> Path:
    """Directory holding ``settings.json`` and ``autosave.json``.

    Priority: explicit ``CHESS_STUDIO_CONFIG_DIR`` override, portable mode,
    then the per-user configuration directory.  Portable mode stores data
    next to the executable (or in the bundle root for macOS apps) and can be
    detected from the ``portable.flag`` file shipped in portable archives or
    from the ``.portable`` marker.
    """
    override = os.environ.get("CHESS_STUDIO_CONFIG_DIR")
    if override:
        return Path(override).expanduser()
    portable = _portable_base()
    if portable is not None:
        return portable
    return Path.home() / ".config" / "chess-studio"


def is_portable() -> bool:
    return _portable_base() is not None and not os.environ.get(
        "CHESS_STUDIO_CONFIG_DIR"
    )


def engines_dir() -> Path:
    """Directory used for downloaded engines.

    Priority: explicit ``CHESS_STUDIO_DATA_DIR`` override, portable mode
    (``<portable root>/engines``), frozen installs (per-user data directory,
    since system install paths may be read-only), and finally the repository's
    ``engines/`` folder for source checkouts.
    """
    override = os.environ.get("CHESS_STUDIO_DATA_DIR")
    if override:
        return Path(override).expanduser() / "engines"
    portable = _portable_base()
    if portable is not None:
        return portable / "engines"
    if getattr(sys, "frozen", False):
        return user_data_dir() / "engines"
    return PROJECT_ROOT / "engines"


def new_id(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:8]}"


def find_stockfish() -> str | None:
    """Best-effort discovery of a Stockfish binary.

    Search order:
    1. ``STOCKFISH_PATH`` environment variable
    2. ``stockfish`` on PATH
    3. the repository's ``engines/`` directory (used by the download script)
    """
    env_path = os.environ.get("STOCKFISH_PATH")
    if env_path and Path(env_path).is_file():
        return str(Path(env_path).expanduser().resolve())

    found = shutil.which("stockfish")
    if found:
        return found

    engine_dirs = [engines_dir()]
    if getattr(sys, "frozen", False):
        engine_dirs.append(Path(sys.executable).resolve().parent / "engines")
    candidates: list[Path] = []
    for engine_dir in engine_dirs:
        if engine_dir.is_dir():
            candidates.append(engine_dir / "stockfish")
            candidates.append(engine_dir / "stockfish.exe")
            for pattern in ("stockfish*", "*/stockfish*"):
                candidates.extend(sorted(engine_dir.glob(pattern)))
    for candidate in candidates:
        if candidate.is_file() and os.access(candidate, os.X_OK):
            return str(candidate.resolve())

    if sys.platform == "win32":
        for name in ("stockfish.exe", "stockfish-windows-x86-64-avx2.exe"):
            found = shutil.which(name)
            if found:
                return found
    return None


@dataclass
class UCIProfile:
    """One UCI engine configuration (Stockfish, lc0, Komodo, ...)."""

    id: str = field(default_factory=lambda: new_id("uci"))
    name: str = "Stockfish"
    path: str = ""
    skill_level: int = 20
    time_limit: float = 0.8
    depth: int = 0  # 0 => use time_limit instead of a fixed depth
    threads: int = 1
    hash_mb: int = 128
    # Resign automatically when the engine's own evaluation drops this low
    # (centipawns, from its own point of view).  0 disables the feature.
    auto_resign_cp: int = 1500

    def resolved_path(self) -> str:
        return self.path or find_stockfish() or ""


@dataclass
class LLMProfile:
    """One OpenAI-compatible / Ollama-native / Anthropic configuration."""

    id: str = field(default_factory=lambda: new_id("llm"))
    name: str = "Local LLM"
    provider: str = "openai"  # openai | ollama | anthropic
    base_url: str = "http://localhost:11434/v1"
    api_key: str = ""
    model: str = "qwen2.5:7b"
    temperature: float = 0.2
    timeout: float = 90.0
    max_retries: int = 1
    fallback_to_random: bool = True
    max_tokens: int = 512
    # Reasoning/thinking level: unsupported | off | on | low | high | max
    reasoning: str = "unsupported"
    # Let the model resign with a ``RESIGN`` answer.
    allow_resign: bool = True


def default_uci_profiles() -> list[UCIProfile]:
    return [
        UCIProfile(
            id="uci-stockfish",
            name="Stockfish",
            path=find_stockfish() or "",
            skill_level=20,
            time_limit=0.8,
        )
    ]


def default_llm_profiles() -> list[LLMProfile]:
    return [
        LLMProfile(
            id="llm-ollama-openai",
            name="Ollama (OpenAI compatible)",
            provider="openai",
            base_url="http://localhost:11434/v1",
            model="qwen2.5:7b",
        ),
        LLMProfile(
            id="llm-ollama-native",
            name="Ollama (native API)",
            provider="ollama",
            base_url="http://localhost:11434",
            model="qwen2.5:7b",
        ),
    ]


@dataclass
class AppSettings:
    uci_profiles: list[UCIProfile] = field(default_factory=default_uci_profiles)
    llm_profiles: list[LLMProfile] = field(default_factory=default_llm_profiles)
    analysis_profile: str = "uci-stockfish"
    coach_profile: str = "llm-ollama-openai"
    white_engine: str = "human"
    black_engine: str = "uci:uci-stockfish"
    time_limit: float = 0.8
    auto_analyse: bool = True
    language: str = DEFAULT_LANGUAGE
    show_legal_moves: bool = True
    show_annotations: bool = True
    # ---------------------------------------------------------- game setup
    # Game mode: realtime | correspondence (untimed, default)
    time_mode: str = "correspondence"
    clock_minutes: float = 0.0
    clock_increment: float = 0.0
    move_reminder: float = 0.0
    start_fen: str = ""
    setup_preset: str = "10+0"
    # Deprecated: game setup now always offers editable override fields.
    use_profile_params: bool = True
    skill_override: int = 20
    time_override: float = 0.8
    depth_override: int = 0
    reasoning_override: str = "unsupported"
    allow_resign_override: bool = True
    # Separate per-side overrides when both sides are engines.
    white_engine_params: dict[str, Any] | None = None
    black_engine_params: dict[str, Any] | None = None
    # ------------------------------------------------------------- llm/coach
    stream_coach: bool = False
    # The startup "no UCI engine" prompt is never shown again once the user
    # chooses "No, I have my own".
    engine_prompt_suppressed: bool = False

    def __post_init__(self) -> None:
        self.ensure_defaults()

    def ensure_defaults(self) -> None:
        if not self.uci_profiles:
            self.uci_profiles = default_uci_profiles()
        if not self.llm_profiles:
            self.llm_profiles = default_llm_profiles()

        uci_ids = [profile.id for profile in self.uci_profiles]
        llm_ids = [profile.id for profile in self.llm_profiles]
        if self.analysis_profile not in uci_ids:
            self.analysis_profile = uci_ids[0]
        if self.coach_profile not in llm_ids:
            self.coach_profile = llm_ids[0]

        valid = {"human", "minimax", "greedy", "random"}
        valid |= {f"uci:{profile.id}" for profile in self.uci_profiles}
        valid |= {f"llm:{profile.id}" for profile in self.llm_profiles}
        if self.white_engine not in valid:
            self.white_engine = "human"
        if self.black_engine not in valid:
            self.black_engine = (
                f"uci:{self.uci_profiles[0].id}" if self.uci_profiles else "minimax"
            )
        resolved_language = resolve_language(self.language)
        self.language = resolved_language or DEFAULT_LANGUAGE
        valid_reasoning = {"unsupported", "off", "on", "low", "high", "max"}
        for profile in self.llm_profiles:
            if profile.reasoning not in valid_reasoning:
                profile.reasoning = "unsupported"
        if self.time_mode == "custom":
            # Migration from the earlier realtime/correspondence/custom UI.
            self.time_mode = "realtime" if self.clock_minutes > 0 else "correspondence"
        if self.time_mode == "unlimited":
            self.time_mode = "correspondence"
        if self.time_mode not in {"realtime", "correspondence"}:
            self.time_mode = "correspondence"
        self.clock_minutes = max(0.0, float(self.clock_minutes))
        self.clock_increment = max(0.0, float(self.clock_increment))
        if self.time_mode == "realtime" and self.clock_minutes <= 0:
            self.clock_minutes = 10.0
            self.clock_increment = 0.0
        self.move_reminder = max(0.0, float(self.move_reminder))
        self.skill_override = max(0, min(20, int(self.skill_override)))
        self.time_override = max(0.01, float(self.time_override))
        self.depth_override = max(0, min(60, int(self.depth_override)))
        if self.reasoning_override not in valid_reasoning:
            self.reasoning_override = "unsupported"
        self.allow_resign_override = bool(self.allow_resign_override)
        if not isinstance(self.white_engine_params, dict):
            self.white_engine_params = None
        if not isinstance(self.black_engine_params, dict):
            self.black_engine_params = None
        self.engine_prompt_suppressed = bool(self.engine_prompt_suppressed)

    # ------------------------------------------------------------------ I/O
    @classmethod
    def load(cls, path: Path | None = None) -> AppSettings:
        path = path or settings_path()
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            raw = {}
        if not isinstance(raw, dict):
            raw = {}

        settings = cls()
        _merge_dataclass(settings, raw)
        # Old configs only stored clock minutes; infer a timed game from it.
        if "time_mode" not in raw and settings.clock_minutes > 0:
            settings.time_mode = "realtime"

        raw_uci = raw.get("uci_profiles")
        if isinstance(raw_uci, list):
            profiles = [_profile_from_dict(UCIProfile, item) for item in raw_uci]
            settings.uci_profiles = [profile for profile in profiles if profile is not None]
        elif isinstance(raw.get("stockfish"), dict):
            legacy = raw["stockfish"]
            settings.uci_profiles = [
                _profile_from_dict(
                    UCIProfile,
                    {
                        "id": "uci-stockfish",
                        "name": "Stockfish",
                        **legacy,
                    },
                )
                or default_uci_profiles()[0]
            ]

        raw_llm = raw.get("llm_profiles")
        if isinstance(raw_llm, list):
            profiles = [_profile_from_dict(LLMProfile, item) for item in raw_llm]
            settings.llm_profiles = [profile for profile in profiles if profile is not None]
        elif isinstance(raw.get("llm"), dict):
            legacy = raw["llm"]
            settings.llm_profiles = [
                _profile_from_dict(
                    LLMProfile,
                    {
                        "id": "llm-ollama-openai",
                        "name": str(legacy.get("model") or "Custom LLM"),
                        "provider": "openai",
                        **legacy,
                    },
                )
                or default_llm_profiles()[0]
            ]

        # Migrate engine ids from the single-engine era.
        if settings.white_engine == "stockfish":
            settings.white_engine = f"uci:{settings.uci_profiles[0].id}"
        elif settings.white_engine == "llm":
            settings.white_engine = f"llm:{settings.llm_profiles[0].id}"
        if settings.black_engine == "stockfish":
            settings.black_engine = f"uci:{settings.uci_profiles[0].id}"
        elif settings.black_engine == "llm":
            settings.black_engine = f"llm:{settings.llm_profiles[0].id}"

        settings.ensure_defaults()
        return settings

    def save(self, path: Path | None = None) -> None:
        path = path or settings_path()
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            self.ensure_defaults()
            path.write_text(
                json.dumps(asdict(self), ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )
        except OSError:
            # A read-only home directory should never prevent the app from
            # running; settings simply won't persist.
            pass

    # --------------------------------------------------------------- lookups
    def uci_profile(self, profile_id: str | None = None) -> UCIProfile | None:
        wanted = profile_id or self.analysis_profile
        for profile in self.uci_profiles:
            if profile.id == wanted:
                return profile
        return self.uci_profiles[0] if self.uci_profiles else None

    def llm_profile(self, profile_id: str | None = None) -> LLMProfile | None:
        wanted = profile_id or self.coach_profile
        for profile in self.llm_profiles:
            if profile.id == wanted:
                return profile
        return self.llm_profiles[0] if self.llm_profiles else None

    def any_uci_available(self) -> bool:
        return any(profile.resolved_path() for profile in self.uci_profiles)


def _profile_from_dict(cls: type, raw: Any):
    if not isinstance(raw, dict):
        return None
    instance = cls()  # type: ignore[call-arg]
    return _merge_dataclass(instance, raw)


def _merge_dataclass(instance: Any, raw: dict[str, Any]) -> Any:
    """Merge a JSON dict into a dataclass instance, ignoring unknown keys."""
    for item in fields(instance):
        if item.name not in raw:
            continue
        value = raw[item.name]
        current = getattr(instance, item.name)
        if isinstance(value, list):
            # Lists (profiles) are rebuilt explicitly in `load()`.
            continue
        if hasattr(current, "__dataclass_fields__") and isinstance(value, dict):
            _merge_dataclass(current, value)
        else:
            try:
                value = _coerce(value, type(current))
            except (TypeError, ValueError):
                continue
            setattr(instance, item.name, value)
    return instance


def _coerce(value: Any, target: type) -> Any:
    if target is bool:
        if isinstance(value, str):
            return value.strip().lower() in {"1", "true", "yes", "on"}
        return bool(value)
    if target is int:
        return int(float(value))
    if target is float:
        return float(value)
    if target is str:
        return str(value)
    return value


def settings_path() -> Path:
    return config_dir() / "settings.json"


def settings_path_for_display() -> str:
    return str(settings_path())
