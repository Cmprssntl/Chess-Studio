"""Package a PyInstaller build as a portable archive.

Portable archives bundle the Python runtime and write ``settings.json``,
``autosave.json``, logs and downloaded engines next to the executable.  A
``portable.flag`` marker is copied into the archive root so the application
enables portable mode automatically, even when the archive has been extracted
to a read-only medium; the ``.portable`` marker is also recognised.
"""

from __future__ import annotations

import argparse
import shutil
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

PORTABLE_MARKERS = (".portable", "portable.flag")


def _copy_tree(source: Path, target: Path) -> None:
    shutil.copytree(source, target, symlinks=True)
    for name in ("README.md", "LICENSE"):
        extra = ROOT / name
        if extra.is_file():
            shutil.copy2(extra, target / extra.name)
    for name in PORTABLE_MARKERS:
        (target / name).write_text(
            "Chess Studio portable build. Keep this file to store settings, "
            "games and downloaded engines in this folder.\n",
            encoding="utf-8",
        )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", required=True)
    parser.add_argument("--platform", required=True)
    parser.add_argument(
        "--dist-dir",
        default=str(ROOT / "dist" / "Chess Studio"),
        help="PyInstaller onedir output folder (Windows/Linux)",
    )
    parser.add_argument(
        "--app-path",
        default=None,
        help="PyInstaller .app bundle path (macOS)",
    )
    parser.add_argument("--output", default=str(ROOT / "dist" / "release"))
    parser.add_argument(
        "--format",
        choices=("zip", "tar.gz"),
        default="zip",
    )
    args = parser.parse_args()

    output_dir = Path(args.output).resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    base_name = f"Chess-Studio-{args.version}-{args.platform}-portable"

    if args.platform == "macos":
        app_path = Path(args.app_path or (ROOT / "dist" / "Chess Studio.app")).resolve()
        if not app_path.is_dir():
            parser.error(f"missing PyInstaller app bundle: {app_path}")
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp) / "Chess Studio"
            shutil.copytree(app_path, root / app_path.name, symlinks=True)
            for name in ("README.md", "LICENSE"):
                extra = ROOT / name
                if extra.is_file():
                    shutil.copy2(extra, root / extra.name)
            for name in PORTABLE_MARKERS:
                (root / name).write_text(
                    "Chess Studio portable build. Keep this file next to the "
                    ".app to store settings, games and downloaded engines in "
                    "this folder.\n",
                    encoding="utf-8",
                )
            archive = shutil.make_archive(
                str(output_dir / base_name),
                "zip",
                root_dir=temp,
                base_dir="Chess Studio",
            )
    else:
        dist_dir = Path(args.dist_dir).resolve()
        if not dist_dir.is_dir():
            parser.error(f"missing PyInstaller output: {dist_dir}")
        with tempfile.TemporaryDirectory() as temp:
            target = Path(temp) / "Chess Studio"
            _copy_tree(dist_dir, target)
            if args.format == "tar.gz":
                archive = shutil.make_archive(
                    str(output_dir / base_name),
                    "gztar",
                    root_dir=temp,
                    base_dir="Chess Studio",
                )
            else:
                archive = shutil.make_archive(
                    str(output_dir / base_name),
                    "zip",
                    root_dir=temp,
                    base_dir="Chess Studio",
                )

    print(archive)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
