#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"

if ! command -v python3 >/dev/null 2>&1; then
  echo "[ERROR] python3 is not installed."
  exit 1
fi

if [ ! -d ".venv" ]; then
  echo "Creating local virtual environment..."
  python3 -m venv .venv
fi

# shellcheck disable=SC1091
source .venv/bin/activate
if ! python3 -c "import websockets" >/dev/null 2>&1; then
  echo "Installing required packages..."
  pip install -r requirements.txt
fi

exec python3 server.py "$@"
