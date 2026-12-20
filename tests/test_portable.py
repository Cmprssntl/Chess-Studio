from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from chess_studio import config
from chess_studio.game import autosave


class _FrozenPatch:
    def __init__(self, executable: Path) -> None:
        self.executable = executable

    def __enter__(self) -> None:
        self._frozen = patch.object(config.sys, "frozen", True, create=True)
        self._executable = patch.object(config.sys, "executable", str(self.executable))
        self._frozen.__enter__()
        self._executable.__enter__()

    def __exit__(self, *exc: object) -> None:
        self._executable.__exit__(*exc)
        self._frozen.__exit__(*exc)


class PortableModeTest(unittest.TestCase):
    def test_portable_marker_keeps_data_next_to_executable(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / ".portable").write_text("", encoding="utf-8")
            (root / "Chess Studio").write_text("", encoding="utf-8")
            with (
                patch.dict(
                    "os.environ",
                    {"CHESS_STUDIO_CONFIG_DIR": "", "CHESS_STUDIO_DATA_DIR": ""},
                    clear=False,
                ),
                _FrozenPatch(root / "Chess Studio"),
            ):
                self.assertTrue(config.is_portable())
                self.assertEqual(config.config_dir(), root)
                self.assertEqual(config.engines_dir(), root / "engines")
                self.assertEqual(config.settings_path(), root / "settings.json")
                self.assertEqual(autosave.autosave_path(), root / "autosave.json")

    def test_portable_flag_is_recognised(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "portable.flag").write_text("", encoding="utf-8")
            (root / "Chess Studio").write_text("", encoding="utf-8")
            with (
                patch.dict(
                    "os.environ",
                    {"CHESS_STUDIO_CONFIG_DIR": "", "CHESS_STUDIO_DATA_DIR": ""},
                    clear=False,
                ),
                _FrozenPatch(root / "Chess Studio"),
            ):
                self.assertEqual(config.config_dir(), root)
                stockfish = root / "engines" / "stockfish"
                stockfish.parent.mkdir()
                stockfish.write_bytes(b"stub")
                stockfish.chmod(0o755)
                with patch.object(config.shutil, "which", return_value=None):
                    self.assertEqual(config.find_stockfish(), str(stockfish.resolve()))

    def test_macos_bundle_portable_marker_uses_parent_folder(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            app = root / "Chess Studio.app"
            macos = app / "Contents" / "MacOS"
            macos.mkdir(parents=True)
            exe = macos / "Chess Studio"
            exe.write_text("", encoding="utf-8")
            (root / ".portable").write_text("", encoding="utf-8")
            with (
                patch.dict(
                    "os.environ",
                    {"CHESS_STUDIO_CONFIG_DIR": "", "CHESS_STUDIO_DATA_DIR": ""},
                    clear=False,
                ),
                patch.object(config.sys, "platform", "darwin"),
                _FrozenPatch(exe),
            ):
                self.assertEqual(config._install_dir(), app / "Contents")
                self.assertEqual(config.config_dir(), root)
                self.assertEqual(config.engines_dir(), root / "engines")

    def test_install_mode_uses_user_config_and_data_dirs(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            data = root / "data"
            home = root / "home"
            home.mkdir()
            (root / "Chess Studio").write_text("", encoding="utf-8")
            with (
                patch.dict(
                    "os.environ",
                    {
                        "CHESS_STUDIO_CONFIG_DIR": "",
                        "CHESS_STUDIO_DATA_DIR": str(data),
                    },
                    clear=False,
                ),
                _FrozenPatch(root / "Chess Studio"),
                patch.object(config.Path, "home", return_value=home),
            ):
                self.assertFalse(config.is_portable())
                self.assertEqual(config.config_dir(), home / ".config" / "chess-studio")
                self.assertEqual(config.engines_dir(), data / "engines")


if __name__ == "__main__":
    unittest.main()
