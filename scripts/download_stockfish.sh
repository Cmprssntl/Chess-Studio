#!/usr/bin/env bash
# Thin wrapper around the cross-platform Python downloader.
set -euo pipefail
cd "$(dirname "$0")/.."
if [ -x .venv/bin/python ]; then
  exec .venv/bin/python scripts/download_stockfish.py "$@"
fi
exec python3 scripts/download_stockfish.py "$@"
