"""Download a Stockfish binary into ``engines/``.

Usage:
    ./scripts/download_stockfish.sh

Environment variables:
    STOCKFISH_VERSION  default: sf_19 (GitHub release tag)
    STOCKFISH_ASSET    default: stockfish-linux-x86-64-universal.tar.gz
"""

from __future__ import annotations

import os
import platform
import stat
import tarfile
import tempfile
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEST = ROOT / "engines"


def default_asset() -> str:
    system = platform.system().lower()
    machine = platform.machine().lower()
    if system == "linux" and machine in {"x86_64", "amd64"}:
        return "stockfish-linux-x86-64-universal.tar.gz"
    if system == "linux" and machine in {"aarch64", "arm64"}:
        return "stockfish-linux-arm64-universal.tar.gz"
    if system == "darwin":
        return "stockfish-macos-universal.tar.gz"
    if system == "windows" and machine in {"x86_64", "amd64"}:
        return "stockfish-windows-x86-64-universal.zip"
    raise SystemExit(f"Unsupported platform: {system} {machine}; download manually.")


def main() -> int:
    version = os.environ.get("STOCKFISH_VERSION", "sf_19")
    asset = os.environ.get("STOCKFISH_ASSET", default_asset())
    url = (
        f"https://github.com/official-stockfish/Stockfish/releases/download/"
        f"{version}/{asset}"
    )
    DEST.mkdir(parents=True, exist_ok=True)
    print(f"Downloading {url}")
    with tempfile.TemporaryDirectory() as tmp:
        archive = Path(tmp) / asset
        urllib.request.urlretrieve(url, archive)
        print(f"Extracting to {DEST}")
        if asset.endswith(".zip"):
            with zipfile.ZipFile(archive) as zf:
                zf.extractall(tmp)
        else:
            with tarfile.open(archive) as tf:
                tf.extractall(tmp)

        binaries = [
            path
            for path in Path(tmp).rglob("*")
            if path.is_file()
            and ("stockfish" in path.name.lower())
            and not path.name.lower().endswith((".md", ".txt", ".nnue"))
        ]
        if not binaries:
            raise SystemExit("No Stockfish binary found in the archive.")
        binary = max(binaries, key=lambda p: p.stat().st_size)
        target = DEST / ("stockfish.exe" if platform.system() == "Windows" else "stockfish")
        target.write_bytes(binary.read_bytes())
        target.chmod(target.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
        print(f"Installed: {target}")

    # Overwrite the old folder's extra files with a compact layout.
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
