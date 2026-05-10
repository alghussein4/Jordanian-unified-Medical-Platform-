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

### King Hussein Medical Center (KHMC)
| Role                    | Email                          |
| ----------------------- | ------------------------------ |
| Doctor                  | `ahmad.nabulsi@jump.jo`        |
| Radiologist             | `hala.khasawneh@jump.jo`       |
| Nurse                   | `layla.mansour@jump.jo`        |
| Hospital Coordinator    | `khaled.awad@jump.jo`          |
| Neurologist             | `omar.haddad@jump.jo`          |
| Neurologist             | `sara.tarawneh@jump.jo`        |
| Lab Tech                | `nour.saleh@jump.jo`           |

### Jordan University Hospital (JUH)
| Role                    | Email                          |
| ----------------------- | ------------------------------ |
| Doctor                  | `rami.qasem@jump.jo`           |
| Hospital Coordinator    | `lina.barakat@jump.jo`         |

### Ministry of Health
| Role                    | Email                          |
| ----------------------- | ------------------------------ |
| MoH Coordinator         | `coordinator.moh@jump.jo`      |

Run `python manage.py seed_round2_demo` after `seed_hospitals` to create the
ten named staff accounts + sample living-donor / brain-death / notifications data.
Legacy generic emails (`nurse@`, `coordinator@`, `radiologist@`,
`neurologist1@`, `neurologist2@`) are removed by the same command.

## Running locally

> **Important:** A fresh clone has an empty database. You **must** run the
> seed commands below or you will not be able to log in (no users exist).

### Quick start (one command)

Make sure PostgreSQL and Redis are running, then from the repo root:

```bash
bash scripts/setup-local.sh
```

This installs Python + Node packages, applies migrations, and seeds the
hospitals + demo user accounts in one shot. After it finishes, start the
services in separate terminals:

```bash
# Terminal 1 — Django API
cd jump/backend && DJANGO_DEBUG=true python manage.py runserver 0.0.0.0:8000

# Terminal 2 — Celery worker
cd jump/backend && celery -A jump worker -l info

# Terminal 3 — Celery beat
cd jump/backend && celery -A jump beat -l info

# Terminal 4 — Frontend
cd jump/frontend && npm run dev
```

### Manual setup (if the script does not fit your workflow)

```bash
# 1. Postgres + Redis must be running
# 2. Backend
cd jump/backend
pip install -r requirements.txt
python manage.py migrate
python manage.py seed_hospitals          # 12 Jordanian hospitals — REQUIRED
python manage.py seed_round2_demo        # staff users + sample donors + notifications — REQUIRED
python manage.py runserver 0.0.0.0:8000

# 3. Celery (separate terminals)
celery -A jump worker -l info
celery -A jump beat   -l info

# 4. Frontend
cd jump/frontend && npm install && npm run dev
```

The edge proxy (`node jump/edge-proxy.mjs`) ties everything to a single public port.

### Troubleshooting login

If `python manage.py seed_round2_demo` prints `legacy users deleted: 0`
and no `user + …@jump.jo (…)` lines, the seed did not run successfully —
check the Postgres connection and re-run it. You can also verify users
exist with:

```bash
cd jump/backend && DJANGO_DEBUG=true python manage.py shell -c "from apps.accounts.models import User; print(User.objects.count(), 'users')"
```

A healthy install shows around **38 users**.

## Key features

- **JWT role-based auth** with hospital scoping; 7 roles (Doctor, Lab Tech,
  Nurse, Radiologist, Hospital Coordinator, MoH, Patient)
- **Live cold-ischemia countdowns** on organ matches via Celery Beat
- **OCR + AI imaging analysis** endpoints (mocked for demo)
- **AI patient file** — upload one or more documents; system writes
  diagnoses/labs/imaging/surgeries/alerts and returns structured JSON
- **Donor pathways** — deceased (brain or cardiac death) and living donor,
  each with its own wizard and lifecycle
- **Brain-death checklist** — two-neurologist confirmation, GCS, apnea
  test, time of declaration; auto-advances patient `donor_status`
- **Living-donor MoH approval flow** — application → workup → submit →
  MoH approve/reject (with note)
- **In-app notifications** — 14 trigger events written to a NotificationLog
  table and surfaced via a topbar bell with unread badge
- **Public donor portal** — registration, donor card with QR, and FAQ
- **National surveillance** — Leaflet map of Jordan with per-governorate stats
- **Bilingual EN/AR** with RTL support and dark/light themes
- **Rate-limited auth** (5 logins/min) backed by Redis

## License

Internal demo project.
