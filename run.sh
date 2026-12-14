#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"

if [ ! -x .venv/bin/python ]; then
  NEED_INSTALL=1
elif ! .venv/bin/python -c "import chess, chess_widgets, PySide6" >/dev/null 2>&1; then
  NEED_INSTALL=1
else
  NEED_INSTALL=0
fi

if [ "$NEED_INSTALL" = "1" ]; then
  echo "Creating/updating virtual environment..."
  python3 -m venv .venv
  .venv/bin/pip install --upgrade pip
  echo "Installing PySide6-Essentials, python-chess and chess-widgets..."
  .venv/bin/pip install "PySide6-Essentials>=6.8" "chess>=2.0"
  # chess-widgets declares PySide6 (all addons) as a dependency; Essentials
  # contains everything the widget needs, so skip the heavy extras.
  .venv/bin/pip install --no-deps "chess-widgets>=0.5"
fi

exec .venv/bin/python -m chess_studio "$@"
