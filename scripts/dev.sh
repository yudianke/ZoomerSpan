#!/usr/bin/env bash
# One command, no Docker: install dependencies if needed and run API (8000) + web app (3000).
#   ./scripts/dev.sh                 # demo mode, or whatever backend/.env and /settings select
#   PROVIDER_PRESET=local ./scripts/dev.sh
# Ctrl-C stops both. Needs Python 3.12+ (or uv), Node 20+ and pnpm.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
BACKEND_PORT="${BACKEND_PORT:-8000}"
FRONTEND_PORT="${FRONTEND_PORT:-3000}"
log() { printf '[dev] %s\n' "$*"; }

command -v pnpm >/dev/null || { log "pnpm not found: install it (https://pnpm.io/installation)"; exit 1; }

# Backend: venv + requirements (reinstalled when requirements.txt changes).
VENV="$ROOT/backend/.venv"
if [ ! -d "$VENV" ]; then
  if command -v uv >/dev/null; then
    log "creating $VENV with uv"
    uv venv -q --python 3.12 "$VENV"
  else
    PY="${PYTHON:-}"
    if [ -z "$PY" ]; then
      for c in python3.13 python3.12 python3.14 python3; do command -v "$c" >/dev/null && { PY="$c"; break; }; done
    fi
    [ -n "$PY" ] || { log "Python 3.12+ not found"; exit 1; }
    log "creating $VENV with $("$PY" --version)"
    "$PY" -m venv "$VENV"
  fi
fi
STAMP="$VENV/.requirements.sha"
SUM="$(shasum -a 256 "$ROOT/backend/requirements.txt" | cut -d' ' -f1)"
if [ ! -f "$STAMP" ] || [ "$(cat "$STAMP")" != "$SUM" ]; then
  log "installing backend requirements"
  if command -v uv >/dev/null; then
    uv pip install -q --python "$VENV/bin/python" -r "$ROOT/backend/requirements.txt"
  else
    "$VENV/bin/python" -m pip install -q -r "$ROOT/backend/requirements.txt"
  fi
  echo "$SUM" > "$STAMP"
fi
[ -f "$ROOT/backend/.env" ] || { cp "$ROOT/backend/.env.example" "$ROOT/backend/.env"; log "created backend/.env from the example"; }

# Frontend: dependencies.
if [ ! -d "$ROOT/frontend/node_modules" ]; then
  log "installing frontend dependencies"
  (cd "$ROOT/frontend" && pnpm install --frozen-lockfile)
fi

pids=()
cleanup() {
  trap - INT TERM EXIT
  for p in "${pids[@]:-}"; do [ -n "$p" ] && kill "$p" 2>/dev/null || true; done
  wait 2>/dev/null || true
}
trap cleanup INT TERM EXIT

log "API  http://127.0.0.1:$BACKEND_PORT  (docs /docs)"
"$VENV/bin/python" -m uvicorn app.main:app --app-dir "$ROOT/backend" --host 127.0.0.1 --port "$BACKEND_PORT" &
pids+=($!)
log "Web  http://localhost:$FRONTEND_PORT  (settings /settings)"
(cd "$ROOT/frontend" && NEXT_PUBLIC_API_URL="http://localhost:$BACKEND_PORT" exec pnpm dev --port "$FRONTEND_PORT") &
pids+=($!)

# Exit as soon as either process stops.
while kill -0 "${pids[0]}" 2>/dev/null && kill -0 "${pids[1]}" 2>/dev/null; do sleep 1; done
log "a process exited; stopping"
