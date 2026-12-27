#!/usr/bin/env bash
# pygreco_winboard.sh — Avvia WinBoard.py passando gli argomenti (macOS / Linux)
# Equivalente di pygreco_winboard.bat

set -euo pipefail

DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
export PYTHONPATH="$DIR/src"

python3 -u "$DIR/src/WinBoard.py" "$@"
