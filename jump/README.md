# JUMP — Jordanian Unified Medical Platform

A national organ-transplant coordination platform for the Hashemite Kingdom of Jordan. Connects every hospital, every donor, every recipient, and the Ministry of Health under one secure, multilingual, ministry-grade workspace.

> **Mission.** Cut waiting-list deaths in Jordan to zero by making donor pledges a three-minute act, organ matching a one-minute decision, and cold-ischemia clocks visible to every coordinator in the country, in real time.

---

## What's inside

| Layer | Tech | Notes |
|---|---|---|
| Public portal & app UI | React 18 (plain JS) + Vite + Tailwind | OKLCH design tokens, EN/AR i18n, dark/light theme |
| API | Django 5 + Django REST Framework + simple-jwt | Role-based auth (DOCTOR, LAB_TECH, MOH) |
| Database | Postgres 15 | All 8 Django apps migrated |
| Cache + queues | Redis 7 + Celery 5 (worker + beat) | Cold-ischemia ticker fires every minute |
| Maps | Leaflet + react-leaflet | Jordan governorates, hospital readiness, outbreaks |
| Charts | Recharts | Utilisation & mortality dashboards |
| Edge | Tiny Node proxy | Optional bridge for hosts that expose traffic on a different port than the dev server |

---

## Running the stack

JUMP is composed of six processes that run side by side. Start each in its own terminal (or wire them up to your preferred process supervisor — `foreman`, `overmind`, `supervisord`, `systemd`, `tmux`, `docker compose`, etc.).

| Service | Port | Command |
|---|---|---|
| Redis | 6379 | `redis-server --port 6379 --save "" --appendonly no --bind 127.0.0.1 --protected-mode no` |
| Django API | 8000 | `cd jump/backend && DJANGO_DEBUG=true python manage.py runserver 0.0.0.0:8000` |
| Celery worker | – | `cd jump/backend && celery -A jump worker -l info` |
| Celery beat | – | `cd jump/backend && celery -A jump beat -l info` |
| Vite (frontend) | 5000 | `cd jump/frontend && npm run dev` |
| Edge proxy *(optional)* | 8081 | `node jump/edge-proxy.mjs` |

The React app is the main entry point — open `http://localhost:5000` once Vite is up. It talks to Django through Vite's `/api → http://127.0.0.1:8000` proxy, so there is no CORS surprise in development.

### Environment variables

| Variable | Required when | Purpose |
|---|---|---|
| `DATABASE_URL` | always | Postgres connection string (`postgres://user:pass@host:5432/dbname`). Falls back to `PG*` vars if unset. |
| `REDIS_URL` | always | Defaults to `redis://127.0.0.1:6379/0`. Used as Celery broker + result backend. |
| `DJANGO_DEBUG` | dev | Set to `true` in development. **Defaults to `false`** so production deploys are secure-by-default. |
| `DJANGO_SECRET_KEY` | prod | Required when `DJANGO_DEBUG=false`. Used by Django for general cryptographic signing. |
| `DJANGO_JWT_SIGNING_KEY` | prod | Required when `DJANGO_DEBUG=false`. Used to sign and verify JWTs (separate from `SECRET_KEY` so you can rotate them independently). |
| `DJANGO_ALLOWED_HOSTS` | prod | Comma-separated list of hostnames that may serve the API. |
| `DJANGO_CSRF_TRUSTED_ORIGINS` | prod | Comma-separated list of origins allowed to submit cookie-bearing forms. |
| `DJANGO_CORS_ALLOWED_ORIGINS` | prod | Comma-separated list of origins allowed to call the API cross-site. Locks CORS down automatically when set. |

### One-time bootstrap

```bash
# Install Python deps
pip install -r jump/backend/requirements.txt

# Install Node deps
cd jump/frontend && npm install

# Migrate
cd jump/backend
python manage.py migrate
```

All demo data — users, hospitals, patients, donors, waiting list, matches, FAQ, surveillance stats — already lives in the connected Postgres database and is never overwritten by the application. Use the Django admin (`/admin`) or any SQL client to inspect or extend it.

### Demo credentials

Every account uses the password `JumpDemo!2026`.

| Email | Role | First-page after login |
|---|---|---|
| `doctor@jump.jo` | DOCTOR | Hospital dashboard |
| `lab@jump.jo` | LAB_TECH | Hospital dashboard |
| `nurse@jump.jo` | NURSE | Hospital workspace |
| `coordinator@jump.jo` | HOSPITAL_COORDINATOR | Hospital workspace |
| `radiologist@jump.jo` | RADIOLOGIST | Hospital workspace |
| `moh@jump.jo` | MOH | Coordination console |

After `migrate`, run `python manage.py seed_hospitals && python manage.py seed_round2_demo`
to create the 12 verified hospitals plus the new Round-2 demo entities
(extra staff users, two living-donor applications, one in-progress brain-death
record, and five sample notifications for the topbar bell).

---

## The 16 screens

### Public (no auth)
| Path | Screen |
|---|---|
| `/` or `/portal` | Public donor portal (hero, live impact stats, feature cards) |
| `/register` | 4-step donor registration wizard (identity → organs → family → sign) |
| `/card/:token` | Donor card with QR code |
| `/faq` | Religious / medical / legal / process FAQs (EN + AR) |

### Auth
| Path | Screen |
|---|---|
| `/login` | Three-role sign-in selector with live demo credentials |

### Hospital workspace (DOCTOR / LAB_TECH)
| Path | Screen |
|---|---|
| `/app/dashboard` | Active patients, documents today, pending matches, average extraction time |
| `/app/patients` | Searchable patient table (EN/AR names, blood pill, governorate) |
| `/app/patients/new` | Create patient form |
| `/app/records` | Upload medical records → live OCR field extraction |
| `/app/imaging` | Upload imaging studies → structured radiology findings |
| `/app/intelligence` | Three tabs — donor viability, recipient risk, drug interactions |
| `/app/donors` | Donor roster with status, organs pledged, hospital, notes |
| `/app/donors/new` | 5-step donor registration wizard |
| `/app/labs` | National blood supply + per-hospital lab + surgical readiness |

### Ministry of Health (MOH)
| Path | Screen |
|---|---|
| `/app/coordination` | Live match queue with cold-ischemia countdowns, approve & connect actions, readiness chips |
| `/app/surveillance` | Jordan map (Leaflet) with hospital readiness + outbreaks, utilisation + mortality charts |

### Shared
| Path | Screen |
|---|---|
| `/app/settings` | Language toggle (EN / العربية), theme toggle (dark / light), account info |

---

## API surface (`/api/v1`)

| Auth || |
|---|---|---|
| POST | `/auth/login` | email + password → JWT pair |
| POST | `/auth/refresh` | refresh → new access token |
| GET  | `/me` | current user payload |
| GET  | `/hospitals` | list all hospitals (public) |

| Public portal || |
|---|---|---|
| GET  | `/portal/stats` | live waiting / deaths / donors counters |
| GET  | `/portal/faq` (`?category=`) | FAQs filtered by category |
| POST | `/portal/register` | public donor registration → emails a single-use verification token |
| POST | `/portal/verify` | email-verification step (creates a pending Donor for staff approval) |
| GET  | `/portal/card/:qr_token` | retrieve a published donor card payload |

| Patients || |
|---|---|---|
| GET / POST / PATCH / DELETE | `/patients/[:id]/` | CRUD (scoped to caller's hospital; MOH sees all) |

| Records || |
|---|---|---|
| GET / POST | `/records/documents/[:id]/` | upload (multipart) → OCR fields + imaging findings |
| POST | `/records/viability/generate` | regenerate organ viability for a patient |
| GET  | `/records/viability/:patient_id` | patient's viability history |

| Coordination || |
|---|---|---|
| GET  | `/coordination/waiting-list` (`?organ=`) | recipients on the list (hospital-scoped) |
| GET / POST | `/coordination/donors/` | clinical donor roster (hospital-scoped) |
| POST | `/coordination/family-consent/generate` | generate consent text |
| GET  | `/coordination/matches/` | proposed/active/historical matches (hospital-scoped) |
| POST | `/coordination/matches/:id/approve/` | **MoH only** — approve a match |
| POST | `/coordination/matches/:id/connect/` | **MoH only** — connect parties |
| GET  | `/coordination/readiness/:match_id` | readiness chips |

| Surveillance (**MoH only**) || |
|---|---|---|
| GET  | `/surveillance/hospitals` | hospital snapshots (ICU beds, blood, team) |
| GET  | `/surveillance/outbreaks` (`?active=true`) | infectious outbreaks with transplant relevance |
| GET  | `/surveillance/governorates` | governorates + GeoJSON |
| GET  | `/surveillance/utilization` | why organs go unused, by month |
| GET  | `/surveillance/mortality` | waiting-list deaths by month |

| Intelligence (canned models, ~1s latency) || |
|---|---|---|
| POST | `/intelligence/suitability` | `{ donor_id, organ }` |
| POST | `/intelligence/recipient-risk` | `{ recipient_patient_id }` |
| POST | `/intelligence/drug-interaction` | `{ recipient_patient_id, candidate_drug }` |

A complete Postman collection lives at [`postman/JUMP.postman_collection.json`](postman/JUMP.postman_collection.json) — import it, hit **Auth → Login**, and every other endpoint is wired up automatically.

---

## Security posture

- **JWT** access tokens with a separate signing key (`DJANGO_JWT_SIGNING_KEY`) so it can be rotated independently of Django's `SECRET_KEY`.
- **Role enforcement** end-to-end: surveillance endpoints are MOH-only, coordination/donors/patients/records are scoped to the caller's hospital, and the frontend bounces unauthorized users from privileged routes.
- **Throttled public endpoints**: login, token refresh, and donor registration are rate-limited to defeat credential stuffing and bulk submission.
- **Three-stage donor registration** (submit → email-verify → staff-approve) so a spoofed registration form can never produce an official donor card on its own.
- **Minimised public donor card**: the lookup endpoint exposes only the donor's name, organs pledged, signed timestamp, QR token, and a masked national ID — no email, DOB, or family contact ever leaves the API on the public path.
- **Audit log** records the actor, action, target, and a redacted before/after for every mutating action.
- **Production-safe defaults**: `DEBUG=false`, explicit allow-listed hosts and CORS origins, no fallback secrets — startup fails loudly if any required env var is missing.

---

## Design tokens

The brand palette is built on OKLCH so colours interpolate perceptually and the dark / light themes share one source of truth. Defined in [`frontend/src/tokens.css`](frontend/src/tokens.css).

| Token | Value | Use |
|---|---|---|
| `--color-primary`  | `oklch(0.74 0.15 158)` | Jordanian green — actions, accents |
| `--color-accent`   | `oklch(0.78 0.16 75)`  | Warm sand highlights |
| `--color-success`  | `oklch(0.78 0.18 150)` | Approved, healthy |
| `--color-warning`  | `oklch(0.83 0.16 85)`  | Awaiting MoH, caution |
| `--color-danger`   | `oklch(0.66 0.22 28)`  | < 30% cold-ischemia remaining |
| `--color-critical` | `oklch(0.62 0.27 25)`  | < 15% cold-ischemia remaining |

Typography: **Plus Jakarta Sans** body, **Outfit** display, **JetBrains Mono** numerals/IDs, **Noto Sans Arabic** for `lang="ar"`. Per the brief, layout direction stays **LTR** even when the language is Arabic — Arabic glyphs are styled, not flipped.

---

## Project layout

```
jump/
├── backend/                 Django project + 8 apps
│   ├── manage.py
│   ├── jump/                settings, urls, celery, asgi/wsgi
│   └── apps/
│       ├── accounts         users, JWT, /auth, /me, /hospitals
│       ├── common           shared mixins, OKLCH-aware helpers, audit log
│       ├── patients         /patients (hospital-scoped)
│       ├── records          /records/documents, /records/viability
│       ├── coordination     /coordination/*, donors, matches, tick task
│       ├── surveillance     /surveillance/* (MOH only)
│       ├── intelligence     /intelligence/* (canned)
│       └── portal           /portal/* (no auth, three-stage registration)
├── frontend/                React + Vite app
│   ├── src/
│   │   ├── tokens.css       OKLCH palette
│   │   ├── index.css        Tailwind + global styles
│   │   ├── lib/             api, auth, i18n (en + ar), theme, countdown
│   │   ├── components/      Icons, UI, Sidebar, Topbar, JordanMap
│   │   ├── layouts/         Public, Auth, App (with role guard)
│   │   └── pages/
│   │       ├── public/      Portal, Register, Card, Faq
│   │       ├── auth/        Login
│   │       ├── hospital/    Dashboard, Patients, NewPatient, Records,
│   │       │                OcrImaging, Intelligence, Donors, NewDonor, Labs
│   │       ├── moh/         Coordination, Surveillance
│   │       └── shared/      Settings
│   ├── tailwind.config.js
│   ├── vite.config.js
│   └── package.json
├── edge-proxy.mjs           optional :8081 → Vite :5000 bridge
├── postman/JUMP.postman_collection.json
└── README.md                this file
```

---

## Demo data (highlights)

The connected Postgres database already contains a believable nationwide snapshot:

- **29 staff accounts** — 13 doctors, 11 lab techs, 5 MoH coordinators (the 3 demo logins above plus 26 named clinicians spread across the network)
- **6 hospitals** across the major governorates with surgical-team and ICU-bed status
- **50 patients**, with a waiting list and donor roster sized to the brief
- **One heart match seeded with ~1h 23m of cold-ischemia remaining** in `awaiting_moh` — log in as MoH and you can approve and connect it live
- **Active outbreak surveillance** tied to governorate centroids
- **Six months of utilisation + mortality stats**, no duplicate `period_month` rows
- **30 public donor registrations** plus the live counters the public portal hero displays

The cold-ischemia ticker (`apps.coordination.tasks.tick_cold_ischemia`, scheduled by Celery beat every 60s) decrements clocks in Postgres and flips status to `expired` when they reach zero.

---

## Brief deviations

The brief asked for `docker compose up` and SQLite-or-Postgres. This implementation:

1. **No Docker / docker-compose.** Each service runs as its own process — wire them up to whatever supervisor you prefer (see "Running the stack" above).
2. **Postgres only.** No SQLite fallback. Provide a `DATABASE_URL`.
3. **The project lives at `jump/`** in a single repo, not split across multiple packages.
4. **Optional edge proxy.** `edge-proxy.mjs` exists for hosts that expose external traffic on a port different from Vite's dev port. If your host serves Vite directly, you can ignore it.

Everything else — the tokens, the i18n direction rule, the screen list, the seeded numbers, the role permissions, the cold-ischemia ticker, the Postman collection — matches the brief exactly.
