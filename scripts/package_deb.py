"""Package a PyInstaller build folder as a self-contained Debian package.

The resulting package bundles the Python runtime, PySide6, python-chess and
chess-widgets through the PyInstaller onedir output.  It installs to
``/opt/chess-studio`` with a ``/usr/bin/chess-studio`` launcher, a desktop
entry and an application icon.
"""

from __future__ import annotations

import argparse
import platform
import shutil
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def deb_architecture() -> str:
    dpkg = shutil.which("dpkg")
    if dpkg:
        try:
            return subprocess.check_output(
                [dpkg, "--print-architecture"], text=True
            ).strip()
        except (OSError, subprocess.CalledProcessError):
            pass
    machine = platform.machine().lower()
    return {
        "x86_64": "amd64",
        "aarch64": "arm64",
        "armv7l": "armhf",
        "i686": "i386",
    }.get(machine, machine)


def directory_size_kb(path: Path) -> int:
    total = 0
    for item in path.rglob("*"):
        if item.is_file() and not item.is_symlink():
            total += item.stat().st_size
    return max(1, (total + 1023) // 1024)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", required=True, help="Application version, e.g. 0.2.0")
    parser.add_argument(
        "--dist-dir",
        default=str(ROOT / "dist" / "Chess Studio"),
        help="PyInstaller onedir output folder",
    )
    parser.add_argument("--output", default=str(ROOT / "dist" / "release"))
    parser.add_argument("--architecture", default=None, help="Debian architecture override")
    args = parser.parse_args()

    dpkg_deb = shutil.which("dpkg-deb")
    if not dpkg_deb:
        parser.error("dpkg-deb is required to build the Debian package")

    dist_dir = Path(args.dist_dir).resolve()
    executable = dist_dir / "Chess Studio"
    if not executable.is_file():
        parser.error(f"missing PyInstaller output executable: {executable}")

    arch = args.architecture or deb_architecture()
    output_dir = Path(args.output).resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    package_path = output_dir / f"Chess-Studio-{args.version}-linux-{arch}.deb"

    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp) / "pkg"
        opt_dir = root / "opt" / "chess-studio"
        shutil.copytree(dist_dir, opt_dir, symlinks=True)
        installed_exe = opt_dir / "Chess Studio"
        installed_exe.chmod(installed_exe.stat().st_mode | 0o111)

        # Launcher wrapper in PATH.
        bin_dir = root / "usr" / "bin"
        bin_dir.mkdir(parents=True, exist_ok=True)
        launcher = bin_dir / "chess-studio"
        launcher.write_text(
            '#!/bin/sh\nexec "/opt/chess-studio/Chess Studio" "$@"\n',
            encoding="utf-8",
        )
        launcher.chmod(0o755)

        # Desktop entry and installed icon.
        applications = root / "usr" / "share" / "applications"
        applications.mkdir(parents=True, exist_ok=True)
        (applications / "chess-studio.desktop").write_text(
            "[Desktop Entry]\n"
            "Type=Application\n"
            "Name=Chess Studio\n"
            "Comment=Chess GUI with UCI engines, LLM and built-in engines\n"
            "Exec=/usr/bin/chess-studio\n"
            "Icon=chess-studio\n"
            "Terminal=false\n"
            "Categories=Game;BoardGame;\n"
            "Keywords=chess;stockfish;uci;llm;\n",
            encoding="utf-8",
        )
        icon_src = ROOT / "chess_studio" / "assets" / "icon.svg"
        icon_dst = (
            root / "usr" / "share" / "icons" / "hicolor" / "scalable" / "apps"
            / "chess-studio.svg"
        )
        icon_dst.parent.mkdir(parents=True, exist_ok=True)
        if icon_src.is_file():
            shutil.copy2(icon_src, icon_dst)

        # Documentation.
        docs = root / "usr" / "share" / "doc" / "chess-studio"
        docs.mkdir(parents=True, exist_ok=True)
        for name, target_name in (("README.md", "README.md"), ("LICENSE", "copyright")):
            source = ROOT / name
            if source.is_file():
                shutil.copy2(source, docs / target_name)

        control_dir = root / "DEBIAN"
        control_dir.mkdir(parents=True, exist_ok=True)
        installed_size = directory_size_kb(root)
        (control_dir / "control").write_text(
            f"Package: chess-studio\n"
            f"Version: {args.version}\n"
            f"Section: games\n"
            f"Priority: optional\n"
            f"Architecture: {arch}\n"
            f"Maintainer: Cmprssntl <Cmprssntl@users.noreply.github.com>\n"
            f"Installed-Size: {installed_size}\n"
            f"Depends: libc6, libglib2.0-0, libfontconfig1, libfreetype6, "
            f"libdbus-1-3, libegl1, libgl1, libxkbcommon-x11-0, "
            f"libxcb-cursor0, libxcb-icccm4, libxcb-image0, libxcb-keysyms1, "
            f"libxcb-render-util0, libxcb-shape0, libxcb-xinerama0, libxcb-xkb1\n"
            f"Homepage: https://github.com/Cmprssntl/Chess-Studio\n"
            f"Description: Chess GUI with UCI engines, LLM and built-in engines\n"
            f" Chess Studio is a PySide6 chess desktop application with a\n"
            f" Lichess-style board, Stockfish analysis, multiple UCI and LLM\n"
            f" engine profiles and built-in engines.  The Python runtime and\n"
            f" PySide6 libraries are bundled in this package.\n",
            encoding="utf-8",
        )
        (control_dir / "control").chmod(0o644)
        for path in root.rglob("*"):
            if path.is_dir():
                path.chmod(0o755)
            elif path.is_file() and path.stat().st_mode & 0o111:
                path.chmod(0o755)
            elif path.is_file():
                path.chmod(0o644)

        subprocess.run(
            [dpkg_deb, "--build", "--root-owner-group", str(root), str(package_path)],
            check=True,
        )
    print(package_path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
