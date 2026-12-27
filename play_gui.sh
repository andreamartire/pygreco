#!/usr/bin/env bash
# play_gui.sh — Avvia l'interfaccia web di pygreco (macOS / Linux)
# Equivalente di play_gui.bat

set -euo pipefail

# Cartella contenente questo script
DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
export PYTHONPATH="$DIR/src"

# Apre l'interfaccia nel browser predefinito
open "http://127.0.0.1:8765"

# Avvia il server web (python3 di sistema)
python3 -u "$DIR/src/WebGui.py"
