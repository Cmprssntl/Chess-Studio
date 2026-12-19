"""Build the standalone application bundle with PyInstaller.

Works on Linux, Windows and macOS so local builds and GitHub Actions use the
same command.  Pass ``--onefile`` for a single executable (used for the
Windows release asset); otherwise PyInstaller produces an app folder (Linux)
or a ``.app`` bundle (macOS).
"""

from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--onefile",
        action="store_true",
        help="bundle everything into a single executable",
    )
    args = parser.parse_args()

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
    ]
    if args.onefile:
        command.append("--onefile")
    command.append(str(ROOT / "scripts" / "launch.py"))
    print("Running:", " ".join(command), flush=True)
    return subprocess.call(command, cwd=ROOT)


if __name__ == "__main__":
    raise SystemExit(main())
