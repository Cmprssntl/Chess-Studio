"""Download a Stockfish binary into the repository's ``engines/`` folder."""

from __future__ import annotations

import os
import platform
import stat
import tarfile
import tempfile
import urllib.request
import zipfile
from pathlib import Path

from ..config import PROJECT_ROOT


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
    raise RuntimeError(f"Unsupported platform: {system} {machine}; download manually.")


def download_stockfish(
    dest_dir: Path | str | None = None,
    *,
    version: str | None = None,
    asset: str | None = None,
) -> Path:
    """Download and install Stockfish, returning the executable path.

    Raises :class:`RuntimeError` with an actionable message on failure.
    """
    dest = Path(dest_dir) if dest_dir is not None else PROJECT_ROOT / "engines"
    version = version or os.environ.get("STOCKFISH_VERSION", "sf_19")
    asset = asset or os.environ.get("STOCKFISH_ASSET", default_asset())
    url = (
        "https://github.com/official-stockfish/Stockfish/releases/download/"
        f"{version}/{asset}"
    )
    dest.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        archive = Path(tmp) / asset
        urllib.request.urlretrieve(url, archive)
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
            and "stockfish" in path.name.lower()
            and not path.name.lower().endswith((".md", ".txt", ".nnue"))
        ]
        if not binaries:
            raise RuntimeError("No Stockfish binary found in the archive.")
        binary = max(binaries, key=lambda path: path.stat().st_size)
        target = dest / (
            "stockfish.exe" if platform.system() == "Windows" else "stockfish"
        )
        target.write_bytes(binary.read_bytes())
        target.chmod(
            target.stat().st_mode
            | stat.S_IXUSR
            | stat.S_IXGRP
            | stat.S_IXOTH
        )
    return target
