#!/usr/bin/env bash
# One-shot local setup for the JUMP project.
# Run this from the repo root after cloning:  bash scripts/setup-local.sh
#
# Requirements (must be installed and running before this script):
#   - PostgreSQL 14+   (DATABASE_URL env var, or default localhost db)
#   - Redis 6+         (REDIS_URL env var, default redis://127.0.0.1:6379/0)
#   - Python 3.11+
#   - Node 18+

set -euo pipefail

cd "$(dirname "$0")/.."

echo ">>> [1/5] Installing Python packages…"
pip install -q -r jump/backend/requirements.txt

echo ">>> [2/5] Applying database migrations…"
( cd jump/backend && DJANGO_DEBUG=true python manage.py migrate --noinput )

echo ">>> [3/5] Seeding hospitals…"
( cd jump/backend && DJANGO_DEBUG=true python manage.py seed_hospitals )

echo ">>> [4/5] Seeding demo users + sample data…"
( cd jump/backend && DJANGO_DEBUG=true python manage.py seed_round2_demo )

echo ">>> [5/5] Installing frontend packages…"
( cd jump/frontend && npm install --no-audit --no-fund --silent )

echo ""
echo "Setup complete."
echo ""
echo "Demo login (all accounts use the same password):"
echo "  email:    ahmad.nabulsi@jump.jo   (Doctor at KHMC)"
echo "  email:    coordinator.moh@jump.jo (Ministry of Health)"
echo "  password: JumpDemo!2026"
echo ""
echo "Now start the services in separate terminals:"
echo "  cd jump/backend && DJANGO_DEBUG=true python manage.py runserver 0.0.0.0:8000"
echo "  cd jump/backend && celery -A jump worker -l info"
echo "  cd jump/backend && celery -A jump beat   -l info"
echo "  cd jump/frontend && npm run dev"
