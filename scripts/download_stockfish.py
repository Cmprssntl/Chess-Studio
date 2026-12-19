"""Download a Stockfish binary into ``engines/``.

Usage:
    ./scripts/download_stockfish.sh

Environment variables:
    STOCKFISH_VERSION  default: sf_19 (GitHub release tag)
    STOCKFISH_ASSET    default: stockfish-linux-x86-64-universal.tar.gz
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from chess_studio.engines.download import default_asset, download_stockfish  # noqa: E402


def main() -> int:
    try:
        asset = default_asset()
    except RuntimeError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    print(f"Downloading {asset} into {ROOT / 'engines'} ...")
    try:
        target = download_stockfish(ROOT / "engines", asset=asset)
    except Exception as exc:  # noqa: BLE001 - CLI feedback
        print(f"Download failed: {exc}", file=sys.stderr)
        return 1
    print(f"Installed: {target}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
