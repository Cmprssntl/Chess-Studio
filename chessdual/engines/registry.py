"""Engine registry / factory.

The UI only needs an engine id; this module turns it into a concrete
:class:`ChessEngine`.  Engine ids are stable strings:

* ``human``, ``minimax``, ``greedy``, ``random``
* ``uci:<profile-id>``
* ``llm:<profile-id>``
"""

from __future__ import annotations

from dataclasses import dataclass, replace

from ..config import AppSettings, UCIProfile
from ..i18n import tr
from .base import ChessEngine, EngineUnavailable
from .builtin import GreedyEngine, MinimaxEngine, RandomEngine
from .llm import LLMEngine
from .uci import UCIEngine


@dataclass(frozen=True)
class EngineOption:
    id: str
    name: str
    description: str
    kind: str  # human | uci | llm | builtin
    requires: str = ""


def engine_options(settings: AppSettings) -> list[EngineOption]:
    options = [
        EngineOption(
            "human",
            tr("engine.human"),
            tr("engine.human_desc"),
            "human",
        )
    ]
    for profile in settings.uci_profiles:
        options.append(
            EngineOption(
                f"uci:{profile.id}",
                profile.name or tr("engine.uci"),
                tr(
                    "engine.uci_desc",
                    name=profile.name or tr("engine.uci"),
                ),
                "uci",
                requires=profile.resolved_path() or tr("engine.uci_executable"),
            )
        )
    for profile in settings.llm_profiles:
        options.append(
            EngineOption(
                f"llm:{profile.id}",
                profile.name or tr("engine.llm"),
                tr(
                    "engine.llm_desc",
                    name=profile.name or tr("engine.llm"),
                ),
                "llm",
                requires=profile.model,
            )
        )
    options.extend(
        [
            EngineOption(
                "minimax",
                tr("engine.minimax"),
                tr("engine.minimax_desc"),
                "builtin",
            ),
            EngineOption(
                "greedy",
                tr("engine.greedy"),
                tr("engine.greedy_desc"),
                "builtin",
            ),
            EngineOption(
                "random",
                tr("engine.random"),
                tr("engine.random_desc"),
                "builtin",
            ),
        ]
    )
    return options


def find_option(settings: AppSettings, engine_id: str) -> EngineOption | None:
    for option in engine_options(settings):
        if option.id == engine_id:
            return option
    return None


def engine_name(settings: AppSettings, engine_id: str) -> str:
    option = find_option(settings, engine_id)
    if option is not None:
        return option.name
    return engine_id


def engine_description(settings: AppSettings, engine_id: str) -> str:
    option = find_option(settings, engine_id)
    return option.description if option is not None else ""


def _exact_uci_profile(settings: AppSettings, profile_id: str) -> UCIProfile | None:
    for profile in settings.uci_profiles:
        if profile.id == profile_id:
            return profile
    return None


def _uci_profile(settings: AppSettings, engine_id: str) -> UCIProfile:
    profile_id = engine_id.split(":", 1)[1] if ":" in engine_id else ""
    profile = _exact_uci_profile(settings, profile_id)
    if profile is None:
        raise EngineUnavailable(tr("error.profile_missing", id=engine_id))
    return profile


def create_engine(
    engine_id: str,
    settings: AppSettings,
    *,
    time_limit: float | None = None,
    skill_level: int | None = None,
    depth: int | None = None,
    reasoning: str | None = None,
    allow_resign: bool | None = None,
) -> ChessEngine | None:
    """Create an engine instance, or ``None`` for a human player.

    Keyword overrides (``time_limit``, ``skill_level``, ``depth``,
    ``reasoning``, ``allow_resign``) apply only to this game and never mutate
    the saved profiles.
    """
    if engine_id == "human":
        return None
    if engine_id.startswith("uci:"):
        profile = _uci_profile(settings, engine_id)
        return UCIEngine(
            profile,
            time_limit=time_limit if time_limit is not None else settings.time_limit,
            skill_level=skill_level,
            depth=depth,
        )
    if engine_id.startswith("llm:"):
        profile_id = engine_id.split(":", 1)[1]
        profile = next(
            (item for item in settings.llm_profiles if item.id == profile_id), None
        )
        if profile is None:
            raise EngineUnavailable(tr("error.profile_missing", id=engine_id))
        changes: dict[str, object] = {}
        if reasoning is not None:
            changes["reasoning"] = reasoning
        if allow_resign is not None:
            changes["allow_resign"] = bool(allow_resign)
        if changes:
            profile = replace(profile, **changes)
        return LLMEngine(profile, skill_level=skill_level)
    if engine_id == "minimax":
        return MinimaxEngine(depth=2)
    if engine_id == "greedy":
        return GreedyEngine()
    if engine_id == "random":
        return RandomEngine()
    raise EngineUnavailable(tr("error.unknown_engine", id=engine_id))
