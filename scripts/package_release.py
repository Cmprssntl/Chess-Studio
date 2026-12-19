"""Package a PyInstaller dist folder as a release archive."""

from __future__ import annotations

import argparse
import shutil
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--version", required=True, help="Application version, e.g. 0.2.0")
    parser.add_argument("--platform", required=True, help="Platform suffix, e.g. windows-x64")
    parser.add_argument(
        "--dist-dir",
        default=str(ROOT / "dist" / "Chess Studio"),
        help="PyInstaller output folder",
    )
    parser.add_argument("--output", default=str(ROOT / "dist"), help="Output directory")
    parser.add_argument(
        "--format",
        choices=("zip", "tar.gz"),
        default="zip",
        help="Archive format",
    )
    args = parser.parse_args()

    dist_dir = Path(args.dist_dir).resolve()
    if not dist_dir.is_dir():
        parser.error(f"missing PyInstaller output: {dist_dir}")
    output_dir = Path(args.output).resolve()
    output_dir.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory() as temp:
        staged = Path(temp) / "Chess Studio"
        shutil.copytree(dist_dir, staged, symlinks=True)
        for name in ("README.md", "LICENSE"):
            source = ROOT / name
            if source.is_file():
                shutil.copy2(source, staged / name)

        base_name = f"Chess-Studio-{args.version}-{args.platform}"
        format_name = "gztar" if args.format == "tar.gz" else "zip"
        archive = shutil.make_archive(
            str(output_dir / base_name),
            format_name,
            root_dir=temp,
            base_dir="Chess Studio",
        )
        print(archive)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
