# JUMP — Jordanian Unified Medical Platform

National organ transplant coordination system for Jordan.

A unified backend and frontend that connects hospitals, the Ministry of Health, and the public around organ donation, transplant matching, and post-operative care.

## Stack

**Backend:** Django 5 · Django REST Framework · PostgreSQL · Redis · Celery (worker + beat) · SimpleJWT
**Frontend:** React 18 (plain JS) · Vite · Tailwind CSS · React Router v6 · Leaflet
**Infra:** Edge proxy (Node) routing the public port to Vite + Django

## Layout

```
jump/
├── backend/        Django project + 7 apps (accounts, patients, records,
│                   coordination, surveillance, intelligence, portal)
├── frontend/       React + Vite SPA — 16 screens across public, hospital, MoH
└── edge-proxy.mjs  Single public entry-point routing /api/* and the SPA
```

## Demo accounts

All passwords: `JumpDemo!2026`

| Role     | Email             | Sees                                              |
| -------- | ----------------- | ------------------------------------------------- |
| Doctor   | `doctor@jump.jo`  | Hospital dashboard, patients, records, imaging    |
| Lab Tech | `lab@jump.jo`     | Lab results entry                                 |
| MoH      | `moh@jump.jo`     | National coordination, surveillance map, users    |

## Running locally

```bash
# 1. Postgres + Redis must be running
# 2. Backend
cd jump/backend
pip install -r requirements.txt
python manage.py migrate
python manage.py seed
python manage.py runserver 0.0.0.0:8000

# 3. Celery (separate terminals)
celery -A jump worker -l info
celery -A jump beat   -l info

# 4. Frontend
cd jump/frontend && npm install && npm run dev
```

The edge proxy (`node jump/edge-proxy.mjs`) ties everything to a single public port.

## Key features

- **JWT role-based auth** with hospital scoping (doctors only see their hospital's patients)
- **Live cold-ischemia countdowns** on organ matches via Celery Beat
- **OCR + AI imaging analysis** endpoints (mocked for demo)
- **Public donor portal** — registration, donor card with QR, and FAQ
- **National surveillance** — Leaflet map of Jordan with per-governorate stats
- **Bilingual EN/AR** with RTL support and dark/light themes
- **Rate-limited auth** (5 logins/min) backed by Redis

## License

Internal demo project.
