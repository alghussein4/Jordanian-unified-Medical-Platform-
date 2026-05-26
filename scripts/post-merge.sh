#!/bin/bash
set -e

if [ -f jump/backend/manage.py ]; then
  cd jump/backend
  DJANGO_DEBUG=true python manage.py migrate --noinput
  cd - >/dev/null
fi

if [ -f jump/frontend/package.json ]; then
  cd jump/frontend
  npm install --no-audit --no-fund --silent --legacy-peer-deps
  cd - >/dev/null
fi
