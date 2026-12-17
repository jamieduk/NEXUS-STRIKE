#!/usr/bin/env bash
# NEXUS STRIKE launcher - creates a local virtualenv on first run.
set -euo pipefail
DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$DIR"
PY="$DIR/.venv/bin/python"
if [ ! -x "$PY" ]; then
    echo "[nexus-strike] Creating virtual environment (.venv)..."
    python3 -m venv "$DIR/.venv"
fi
if ! "$PY" -c "import moderngl, pygame, numpy, websockets, qrcode, PIL" >/dev/null 2>&1; then
    echo "[nexus-strike] Installing Python dependencies..."
    "$PY" -m pip install --upgrade pip >/dev/null 2>&1 || true
    "$PY" -m pip install -r "$DIR/requirements.txt"
fi
exec "$PY" "$DIR/main.py" "$@"
