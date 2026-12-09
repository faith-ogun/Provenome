#!/usr/bin/env bash
# One command for judges: set up, then serve the site and API on http://localhost:8000.
# Needs Python 3.11 or newer (found automatically). Node is only needed if the built site (web/dist) is missing.
set -euo pipefail
cd "$(dirname "$0")"

ok() { "$1" -c 'import sys; sys.exit(sys.version_info < (3, 11))' 2>/dev/null; }

# A stock Mac's python3 is 3.9, so look for a newer one before giving up.
PY=""
for c in ${PYTHON:-} python3.13 python3.12 python3.11 python3.14 python3; do
  if command -v "$c" >/dev/null 2>&1 && ok "$c"; then PY="$c"; break; fi
done
if [ -z "$PY" ]; then
  echo "Provenome needs Python 3.11 or newer; python3 here is $(python3 --version 2>&1 || echo missing)."
  echo "Install one (for example 'brew install python@3.13', or https://www.python.org/downloads/), then run ./run.sh again."
  exit 1
fi

# Recreate a virtual environment left over from an older Python.
if [ -d .venv ] && ! ok .venv/bin/python; then rm -rf .venv; fi
[ -d .venv ] || "$PY" -m venv .venv
.venv/bin/python -m pip install -q --disable-pip-version-check -r requirements.txt
if [ ! -f web/dist/index.html ]; then
  command -v npm >/dev/null || { echo "web/dist is missing and npm is not installed"; exit 1; }
  (cd web && npm ci --silent && npm run build --silent)
fi
echo "Provenome: http://localhost:${PORT:-8000}"
exec .venv/bin/python -m provenome serve --port "${PORT:-8000}"
