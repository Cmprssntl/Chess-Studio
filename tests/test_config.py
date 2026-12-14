from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from chess_studio.config import AppSettings, LLMProfile, UCIProfile


class SettingsTest(unittest.TestCase):
    def test_round_trip(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "settings.json"
            settings = AppSettings()
            settings.uci_profiles[0].path = "/tmp/stockfish"
            settings.uci_profiles[0].skill_level = 7
            settings.llm_profiles[0].base_url = "http://localhost:1234/v1"
            settings.llm_profiles[0].model = "test-model"
            settings.auto_analyse = False
            settings.show_annotations = False
            settings.save(path)

            loaded = AppSettings.load(path)
            self.assertEqual(loaded.uci_profiles[0].path, "/tmp/stockfish")
            self.assertEqual(loaded.uci_profiles[0].skill_level, 7)
            self.assertEqual(loaded.llm_profiles[0].base_url, "http://localhost:1234/v1")
            self.assertEqual(loaded.llm_profiles[0].model, "test-model")
            self.assertFalse(loaded.auto_analyse)
            self.assertFalse(loaded.show_annotations)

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
