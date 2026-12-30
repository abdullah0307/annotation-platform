#!/usr/bin/env bash
# Starts the Annotation Platform. Works from any folder:  ./run.sh
#
#   ./run.sh                 http://127.0.0.1:8000   (this computer only)
#   HOST=0.0.0.0 ./run.sh    reachable from other computers on the network
#   PORT=9000 ./run.sh       use a different port
#   ./run.sh reset-admin     set a new administrator password (keeps all data)
#
# The first run creates a private Python environment in .venv and installs the
# requirements there. Your other Python installations are not changed.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"

HOST="${HOST:-127.0.0.1}"
PORT="${PORT:-8000}"

if [ ! -x .venv/bin/python ]; then
  echo "First run: creating a private Python environment in .venv ..."
  python3 -m venv .venv
fi
.venv/bin/python -m pip install --quiet --disable-pip-version-check -r requirements.txt

if [ "${1:-}" = "reset-admin" ]; then
  shift
  exec .venv/bin/python -m app.cli reset-admin "$@"
fi

echo "Starting Annotation Platform on http://${HOST}:${PORT}  (stop with Ctrl+C)"
exec .venv/bin/python -m uvicorn app.main:app --host "$HOST" --port "$PORT"
