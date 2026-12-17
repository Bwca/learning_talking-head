#!/usr/bin/env bash
# HOST=0.0.0.0 to reach it from the VM host's browser.
set -euo pipefail
cd "$(dirname "$0")/.."
exec .venv/bin/uvicorn server.app:app --host "${HOST:-127.0.0.1}" --port "${PORT:-8000}"
