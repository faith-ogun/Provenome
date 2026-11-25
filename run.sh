#!/usr/bin/env bash
# One command for judges: set up, then serve the site and API on http://localhost:8000.
# Needs Python 3.11 or newer. Node is only needed if the built site (web/dist) is missing.
set -euo pipefail
cd "$(dirname "$0")"
PY="${PYTHON:-python3}"
[ -d .venv ] || "$PY" -m venv .venv
.venv/bin/pip install -q -r requirements.txt
if [ ! -f web/dist/index.html ]; then
  command -v npm >/dev/null || { echo "web/dist is missing and npm is not installed"; exit 1; }
  (cd web && npm ci --silent && npm run build --silent)
fi
echo "Provenome: http://localhost:${PORT:-8000}"
exec .venv/bin/python -m provenome serve --port "${PORT:-8000}"
