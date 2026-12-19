from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from chess_studio import config
from chess_studio.config import AppSettings, LLMProfile, UCIProfile, engines_dir


class SettingsTest(unittest.TestCase):
    def test_round_trip(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "settings.json"
            settings = AppSettings()
            settings.uci_profiles[0].path = "/tmp/stockfish"
            settings.uci_profiles[0].skill_level = 7
            settings.llm_profiles[0].base_url = "http://localhost:1234/v1"
            settings.llm_profiles[0].model = "test-model"
            settings.uci_profiles[0].auto_resign_cp = 800
            settings.llm_profiles[1].reasoning = "high"
            settings.llm_profiles[1].allow_resign = False
            settings.auto_analyse = False
            settings.show_annotations = False
            settings.time_mode = "realtime"
            settings.clock_minutes = 5.0
            settings.clock_increment = 3.0
            settings.move_reminder = 45.0
            settings.start_fen = "4k3/8/8/8/8/8/8/4K3 w - - 0 1"
            settings.stream_coach = True
            settings.use_profile_params = False
            settings.skill_override = 7
            settings.time_override = 1.5
            settings.depth_override = 12
            settings.reasoning_override = "high"
            settings.allow_resign_override = False
            settings.white_engine_params = {
                "skill": 6,
                "time_limit": 0.2,
                "depth": 5,
                "reasoning": None,
                "allow_resign": None,
            }
            settings.black_engine_params = {
                "skill": 18,
                "time_limit": None,
                "depth": None,
                "reasoning": "high",
                "allow_resign": False,
            }
            settings.engine_prompt_suppressed = True
            settings.save(path)

            loaded = AppSettings.load(path)
            self.assertEqual(loaded.uci_profiles[0].path, "/tmp/stockfish")
            self.assertEqual(loaded.uci_profiles[0].skill_level, 7)
            self.assertEqual(loaded.llm_profiles[0].base_url, "http://localhost:1234/v1")
            self.assertEqual(loaded.llm_profiles[0].model, "test-model")
            self.assertEqual(loaded.uci_profiles[0].auto_resign_cp, 800)
            self.assertEqual(loaded.llm_profiles[1].reasoning, "high")
            self.assertFalse(loaded.llm_profiles[1].allow_resign)
            self.assertFalse(loaded.auto_analyse)
            self.assertFalse(loaded.show_annotations)
            self.assertEqual(loaded.time_mode, "realtime")
            self.assertEqual(loaded.clock_minutes, 5.0)
            self.assertEqual(loaded.clock_increment, 3.0)
            self.assertEqual(loaded.move_reminder, 45.0)
            self.assertEqual(loaded.start_fen, "4k3/8/8/8/8/8/8/4K3 w - - 0 1")
            self.assertTrue(loaded.stream_coach)
            self.assertFalse(loaded.use_profile_params)
            self.assertEqual(loaded.skill_override, 7)
            self.assertEqual(loaded.time_override, 1.5)
            self.assertEqual(loaded.depth_override, 12)
            self.assertEqual(loaded.reasoning_override, "high")
            self.assertFalse(loaded.allow_resign_override)
            self.assertEqual(loaded.white_engine_params["skill"], 6)
            self.assertEqual(loaded.black_engine_params["reasoning"], "high")
            self.assertFalse(loaded.black_engine_params["allow_resign"])
            self.assertTrue(loaded.engine_prompt_suppressed)

    def test_frozen_build_uses_user_engine_directory(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            with patch.dict("os.environ", {"CHESS_STUDIO_DATA_DIR": tmp}):
                self.assertEqual(engines_dir(), Path(tmp) / "engines")
                with patch.object(config.sys, "frozen", True, create=True):
                    self.assertEqual(engines_dir(), Path(tmp) / "engines")
                    stockfish = Path(tmp) / "engines" / "stockfish"
                    stockfish.parent.mkdir(parents=True)
                    stockfish.write_bytes(b"stub")
                    stockfish.chmod(0o755)
                    with patch.object(config.shutil, "which", return_value=None):
                        self.assertEqual(config.find_stockfish(), str(stockfish.resolve()))

    def test_unknown_and_wrong_types_are_ignored(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "settings.json"
            path.write_text(
                json.dumps(
                    {
                        "unknown": 1,
                        "uci_profiles": [
                            {"id": "u1", "name": "Stockfish", "skill_level": "12", "path": "/x"}
                        ],
                        "llm_profiles": [
                            {"id": "l1", "provider": "ollama", "temperature": "0.4"}
                        ],
                        "analysis_profile": "u1",
                        "coach_profile": "l1",
                        "black_engine": "uci:u1",
                    }
                ),
                encoding="utf-8",
            )
            loaded = AppSettings.load(path)
            self.assertEqual(loaded.uci_profiles[0].skill_level, 12)
            self.assertEqual(loaded.uci_profiles[0].path, "/x")
            self.assertAlmostEqual(loaded.llm_profiles[0].temperature, 0.4)
            self.assertEqual(loaded.analysis_profile, "u1")
            self.assertEqual(loaded.coach_profile, "l1")
            self.assertEqual(loaded.black_engine, "uci:u1")

    def test_legacy_single_profiles_migrate(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "settings.json"
            path.write_text(
                json.dumps(
                    {
                        "stockfish": {
                            "path": "/legacy/stockfish",
                            "skill_level": 3,
                            "time_limit": 0.5,
                        },
                        "llm": {
                            "base_url": "http://localhost:11434/v1",
                            "model": "legacy-model",
                            "api_key": "legacy-key",
                        },
                        "black_engine": "llm",
                    }
                ),
                encoding="utf-8",
            )
            loaded = AppSettings.load(path)
            self.assertEqual(loaded.uci_profiles[0].path, "/legacy/stockfish")
            self.assertEqual(loaded.uci_profiles[0].skill_level, 3)
            self.assertEqual(loaded.llm_profiles[0].model, "legacy-model")
            self.assertEqual(loaded.llm_profiles[0].name, "legacy-model")
            self.assertEqual(loaded.llm_profiles[0].api_key, "legacy-key")
            self.assertEqual(loaded.black_engine, f"llm:{loaded.llm_profiles[0].id}")
            self.assertEqual(loaded.coach_profile, loaded.llm_profiles[0].id)

    def test_ensure_defaults_remaps_missing_references(self) -> None:
        settings = AppSettings()
        settings.analysis_profile = "gone"
        settings.coach_profile = "gone"
        settings.white_engine = "uci:gone"
        settings.black_engine = "llm:gone"
        settings.ensure_defaults()
        self.assertEqual(settings.analysis_profile, settings.uci_profiles[0].id)
        self.assertEqual(settings.coach_profile, settings.llm_profiles[0].id)
        self.assertEqual(settings.white_engine, "human")
        self.assertEqual(settings.black_engine, f"uci:{settings.uci_profiles[0].id}")

    def test_profile_helpers(self) -> None:
        settings = AppSettings(
            uci_profiles=[UCIProfile(id="a", name="A"), UCIProfile(id="b", name="B")],
            llm_profiles=[LLMProfile(id="x", name="X")],
            analysis_profile="b",
            coach_profile="x",
            black_engine="uci:b",
        )
        self.assertEqual(settings.uci_profile("b").name, "B")
        self.assertEqual(settings.llm_profile("x").name, "X")
        self.assertEqual(settings.uci_profile().id, "b")


if __name__ == "__main__":
    unittest.main()


class ConfigDefaultsTest(unittest.TestCase):
    def test_language_default_and_migration(self) -> None:
        self.assertEqual(AppSettings().language, "zh-Hans")
        for value, expected in (
            ("zh", "zh-Hans"),
            ("zh-CN", "zh-Hans"),
            ("en-US", "en"),
            ("not-a-language!", "zh-Hans"),
        ):
            settings = AppSettings()
            settings.language = value
            settings.ensure_defaults()
            self.assertEqual(settings.language, expected)

    def test_invalid_reasoning_is_normalised(self) -> None:
        settings = AppSettings()
        settings.llm_profiles[0].reasoning = "turbo"
        settings.ensure_defaults()
        self.assertEqual(settings.llm_profiles[0].reasoning, "unsupported")

    def test_auto_resign_default_is_15_pawns(self) -> None:
        self.assertEqual(AppSettings().uci_profiles[0].auto_resign_cp, 1500)

    def test_negative_clock_values_are_clamped(self) -> None:
        settings = AppSettings()
        settings.clock_minutes = -5
        settings.clock_increment = -1
        settings.move_reminder = -3
        settings.ensure_defaults()
        self.assertEqual(settings.clock_minutes, 0.0)
        self.assertEqual(settings.clock_increment, 0.0)
        self.assertEqual(settings.move_reminder, 0.0)

    def test_old_clock_config_infers_realtime_mode(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "settings.json"
            path.write_text(
                json.dumps({"clock_minutes": 5.0}), encoding="utf-8"
            )
            loaded = AppSettings.load(path)
            self.assertEqual(loaded.time_mode, "realtime")

    def test_default_time_mode_is_correspondence(self) -> None:
        settings = AppSettings()
        self.assertEqual(settings.time_mode, "correspondence")

    def test_invalid_time_mode_falls_back_to_correspondence(self) -> None:
        settings = AppSettings()
        settings.time_mode = "bullet"
        settings.ensure_defaults()
        self.assertEqual(settings.time_mode, "correspondence")

    def test_legacy_unlimited_mode_migrates_to_correspondence(self) -> None:
        settings = AppSettings()
        settings.time_mode = "unlimited"
        settings.ensure_defaults()
        self.assertEqual(settings.time_mode, "correspondence")

    def test_old_custom_mode_migrates(self) -> None:
        settings = AppSettings()
        settings.time_mode = "custom"
        settings.clock_minutes = 5.0
        settings.ensure_defaults()
        self.assertEqual(settings.time_mode, "realtime")

        settings = AppSettings()
        settings.time_mode = "custom"
        settings.clock_minutes = 0.0
        settings.ensure_defaults()
        self.assertEqual(settings.time_mode, "correspondence")

    def test_realtime_gets_default_rapid_clock_if_missing(self) -> None:
        settings = AppSettings()
        settings.time_mode = "realtime"
        settings.clock_minutes = 0.0
        settings.clock_increment = 0.0
        settings.ensure_defaults()
        self.assertEqual(settings.clock_minutes, 10.0)
        self.assertEqual(settings.clock_increment, 0.0)

    def test_invalid_engine_overrides_are_normalised(self) -> None:
        settings = AppSettings()
        settings.depth_override = -3
        settings.reasoning_override = "turbo"
        settings.white_engine_params = "bad"  # type: ignore[assignment]
        settings.ensure_defaults()
        self.assertEqual(settings.depth_override, 0)
        self.assertEqual(settings.reasoning_override, "unsupported")
        self.assertIsNone(settings.white_engine_params)

    def test_startup_prompt_suppression_defaults_off(self) -> None:
        self.assertFalse(AppSettings().engine_prompt_suppressed)
