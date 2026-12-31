#!/bin/sh
# Run NC Recon on this computer: ./run.sh
#
# The first run sets things up (a 250 MB download, a minute or two). No keys, no account.
# Everything stays on this computer, at http://127.0.0.1:8000, open to you only.
#
#   ./run.sh            the map, damage counts, drills and field reports
#   ./run.sh --models   also what reading imagery needs (PyTorch and more, a larger download)
#   PORT=9000 ./run.sh  another port
set -eu
cd "$(dirname "$0")"

say() { printf '\n%s\n' "$1"; }
PY=""
for p in python3.13 python3.14 python3.12 python3; do
  if command -v "$p" >/dev/null 2>&1 && "$p" -c 'import sys; sys.exit(sys.version_info < (3, 12))'; then PY=$p; break; fi
done
[ -n "$PY" ] || { say "NC Recon needs Python 3.12 or newer: https://www.python.org/downloads/"; exit 1; }
command -v npm >/dev/null 2>&1 && node -e 'process.exit(parseInt(process.versions.node) < 22 ? 1 : 0)' ||
  { say "NC Recon needs Node 22 or newer: https://nodejs.org/"; exit 1; }

NEED=pipeline/requirements.txt
[ -x pipeline/.venv/bin/python ] || { say "Setting up Python (first run only)"; "$PY" -m venv pipeline/.venv; }
LIGHT=pipeline/.venv/light.txt
grep -vE '^(torch|torchvision|onnxruntime)==' "$NEED" >"$LIGHT"
if ! cmp -s "$LIGHT" pipeline/.venv/installed.txt; then
  pipeline/.venv/bin/python -m pip install -q --disable-pip-version-check -r "$LIGHT"
  cp "$LIGHT" pipeline/.venv/installed.txt
fi
if [ "${1:-}" = "--models" ]; then
  say "Adding what reads imagery"
  if [ "$(uname -s)" = Linux ]; then   # the default Linux builds carry gigabytes for graphics cards
    pipeline/.venv/bin/python -m pip install -q --index-url https://download.pytorch.org/whl/cpu $(grep -E '^(torch|torchvision)==' "$NEED")
  fi
  pipeline/.venv/bin/python -m pip install -q --disable-pip-version-check -r "$NEED"
  (cd pipeline && PYTHONPATH=src .venv/bin/python -m terratriage.ops.model.fetch_encoder)
fi

if [ ! -f web/dist-local/index.html ] || [ -n "$(find web/src web/index.html web/package-lock.json -newer web/dist-local/index.html | head -1)" ]; then
  say "Building the app"
  (cd web && npm ci --silent --ignore-scripts --no-audit --no-fund &&
    VITE_SAME_ORIGIN=1 npx vite build --outDir dist-local --emptyOutDir --logLevel error)
fi

PORT=${PORT:-8000}
say "NC Recon: http://127.0.0.1:$PORT   (Ctrl+C stops it)"
cd pipeline
HOST=127.0.0.1 PORT=$PORT NCR_DEV_OPEN=1 NCR_WEB_DIST="$PWD/../web/dist-local" exec .venv/bin/python server.py
