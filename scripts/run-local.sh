#!/usr/bin/env bash
# One-command local launcher for the JUMP project.
# Usage (from repo root):  bash scripts/run-local.sh
#
# What it does:
#   1. Runs setup-local.sh (installs packages, migrates, seeds demo data)
#   2. Starts Django API, Celery worker, Celery beat, and Vite frontend in parallel
#   3. Streams all four logs into this terminal (each line prefixed with the service name)
#   4. On Ctrl+C, cleanly stops every service
#
# Requirements (must be installed and running before this script):
#   - PostgreSQL  (DATABASE_URL env var, or default localhost db)
#   - Redis       (REDIS_URL env var, default redis://127.0.0.1:6379/0)
#   - Python 3.11+
#   - Node 18+

set -euo pipefail

cd "$(dirname "$0")/.."

bash scripts/setup-local.sh

echo ""
echo "================================================================"
echo "  Starting all services. Press Ctrl+C to stop everything."
echo "================================================================"
echo ""

PIDS=()

cleanup() {
  echo ""
  echo ">>> Stopping all services…"
  for pid in "${PIDS[@]}"; do
    kill "$pid" 2>/dev/null || true
  done
  wait 2>/dev/null || true
  echo ">>> All services stopped."
  exit 0
}
trap cleanup INT TERM

prefix() {
  local label="$1"
  shift
  "$@" 2>&1 | sed "s/^/[${label}] /" &
  PIDS+=($!)
}

prefix "API   " bash -c "cd jump/backend && DJANGO_DEBUG=true python manage.py runserver 0.0.0.0:8000 --noreload"
prefix "WORKER" bash -c "cd jump/backend && DJANGO_DEBUG=true celery -A jump worker -l info"
prefix "BEAT  " bash -c "cd jump/backend && DJANGO_DEBUG=true celery -A jump beat -l info"
prefix "WEB   " bash -c "cd jump/frontend && npm run dev"

sleep 3
echo ""
echo "================================================================"
echo "  App should be available shortly at:  http://localhost:5173"
echo "  Login:  ahmad.nabulsi@jump.jo  /  JumpDemo!2026"
echo "================================================================"
echo ""

wait
