"""Build the standalone application folder with PyInstaller.

Works on Linux, Windows and macOS so local builds and GitHub Actions use the
same command.  On Windows the output is an application folder that the Inno
Setup installer copies to the installation directory; on macOS PyInstaller
produces a ``.app`` bundle.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def main() -> int:
    command = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--clean",
        "--windowed",
        "--name",
        "Chess Studio",
        "--collect-data",
        "chess_studio",
        "--collect-data",
        "chess_widgets",
        "--collect-submodules",
        "chess_studio",
        "--specpath",
        str(ROOT / "build"),
        str(ROOT / "scripts" / "launch.py"),
    ]
    print("Running:", " ".join(command), flush=True)
    return subprocess.call(command, cwd=ROOT)


if __name__ == "__main__":
    raise SystemExit(main())
