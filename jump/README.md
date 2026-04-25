# JUMP — Jordanian Unified Medical Platform

A national organ-transplant coordination platform for the Hashemite Kingdom of Jordan. Connects every hospital, every donor, every recipient, and the Ministry of Health under one secure, multilingual, ministry-grade workspace.

> **Mission.** Cut waiting-list deaths in Jordan to zero by making donor pledges a three-minute act, organ matching a one-minute decision, and cold-ischemia clocks visible to every coordinator in the country, in real time.

---

## What's inside

| Layer | Tech | Notes |
|---|---|---|
| Public portal & app UI | React 18 (plain JS) + Vite + Tailwind | OKLCH design tokens, EN/AR i18n, dark/light theme |
| API | Django 5 + Django REST Framework + simple-jwt | Role-based auth (DOCTOR, LAB_TECH, MOH) |
| Database | Postgres 15 (Replit-managed) | All 8 Django apps migrated |
| Cache + queues | Redis 7 + Celery 5 (worker + beat) | Cold-ischemia ticker fires every minute |
| Maps | Leaflet + react-leaflet | Jordan governorates, hospital readiness, outbreaks |
| Charts | Recharts | Utilisation & mortality dashboards |
| Edge | Tiny Node proxy | Routes the main preview pane (port 80) to Vite |

---

## Run it on Replit

The project ships with six Replit workflows that run together when you press **Run**:

| Workflow | Port | Purpose |
|---|---|---|
| Redis | 6379 | broker + cache |
| Django API | 8000 | REST API at `/api/v1/*` |
| Celery Worker | – | processes cold-ischemia ticks, OCR jobs |
| Celery Beat | – | schedules `tick_cold_ischemia` every 60s |
| Vite | 5000 | React dev server with HMR |
| Edge Proxy | 8081 | bridges the main preview pane to Vite |

Open the preview pane after the Run button finishes — the React app is the main webview. Internally, the React app talks to Django through Vite's `/api → http://127.0.0.1:8000` proxy.

### One-time bootstrap (already done in this repo)

```bash
# Install Python deps
pip install -r jump/backend/requirements.txt

# Install Node deps
cd jump/frontend && npm install

# Migrate + seed (the DATABASE_URL env var is provided by Replit)
cd jump/backend
python manage.py migrate
python manage.py seed
```

### Demo credentials

Every account uses the password `JumpDemo!2026`.

| Email | Role | First-page after login |
|---|---|---|
| `doctor@jump.jo` | DOCTOR | Hospital dashboard |
| `lab@jump.jo` | LAB_TECH | Hospital dashboard |
| `moh@jump.jo` | MOH | Coordination console |

---

## The 16 screens

### Public (no auth)
| Path | Screen |
|---|---|
| `/` or `/portal` | Public donor portal (hero, live impact stats, feature cards) |
| `/register` | 4-step donor registration wizard (identity → organs → family → sign) |
| `/card/:token` | Donor card with QR code (use `/card/demo` for a sample) |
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
| POST | `/portal/register` | public donor registration → returns QR token |
| GET  | `/portal/card/:qr_token` | retrieve a donor card payload |

| Patients || |
|---|---|---|
| GET / POST / PATCH / DELETE | `/patients/[:id]/` | CRUD |

| Records || |
|---|---|---|
| GET / POST | `/records/documents/[:id]/` | upload (multipart) → OCR fields + imaging findings |
| POST | `/records/viability/generate` | regenerate organ viability for a patient |
| GET  | `/records/viability/:patient_id` | patient's viability history |

| Coordination || |
|---|---|---|
| GET  | `/coordination/waiting-list` (`?organ=`) | recipients on the list |
| GET / POST | `/coordination/donors/` | clinical donor roster |
| POST | `/coordination/family-consent/generate` | generate consent text |
| GET  | `/coordination/matches/` | proposed/active/historical matches |
| POST | `/coordination/matches/:id/approve/` | **MoH only** — approve a match |
| POST | `/coordination/matches/:id/connect/` | **MoH only** — connect parties |
| GET  | `/coordination/readiness/:match_id` | readiness chips |

| Surveillance || |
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
│       ├── accounts         users, JWT, /auth, /me, /hospitals, seed cmd
│       ├── common           shared mixins + OKLCH-aware helpers
│       ├── patients         /patients
│       ├── records          /records/documents, /records/viability
│       ├── coordination     /coordination/*, donors, matches, tick task
│       ├── surveillance     /surveillance/*
│       ├── intelligence     /intelligence/* (canned)
│       └── portal           /portal/* (no auth)
├── frontend/                React + Vite app
│   ├── src/
│   │   ├── tokens.css       OKLCH palette
│   │   ├── index.css        Tailwind + global styles
│   │   ├── lib/             api, auth, i18n (en + ar), theme, countdown
│   │   ├── components/      Icons, UI, Sidebar, Topbar, JordanMap
│   │   ├── layouts/         Public, Auth, App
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
├── edge-proxy.mjs           routes :8081 → Vite :5000 for the preview pane
├── postman/JUMP.postman_collection.json
└── README.md                this file
```

---

## Seed data (highlights)

`python manage.py seed` populates a believable nationwide snapshot:

- **3 demo users** — doctor, lab tech, MoH coordinator
- **8 hospitals** across 7 governorates with surgical-team and ICU-bed status
- **Patients, donors, waiting list** sized to the brief (8 raw waiting + 847 anonymised national rollup)
- **One heart match seeded with ~1h 23m of cold-ischemia remaining** in `awaiting_moh` — log in as MoH and you can approve and connect it live
- **Three active outbreaks** (one critical) tied to governorate centroids
- **12 months of utilisation + mortality stats**, no duplicate `period_month` rows
- **23 877 registered donors total**, **23 deaths last month** — the same numbers the public portal hero displays

The cold-ischemia ticker (`apps.coordination.tasks.tick_cold_ischemia`, scheduled by Celery beat every 60s) decrements clocks and flips status to `expired` when they reach zero.

---

## Brief deviations (forced by the Replit environment)

The brief asked for `docker compose up` and SQLite-or-Postgres. On Replit:

1. **No Docker / docker-compose.** Each service is its own Replit workflow instead. Press **Run** and all six start in parallel.
2. **Postgres = Replit-managed Postgres** (still Postgres 15 — satisfies the spirit of the brief, no SQLite fallback used).
3. **The project lives at `jump/`** at the workspace root, intentionally outside the Replit pnpm/artifact system, because JUMP is one product, not a pnpm monorepo of artifacts.
4. **Edge proxy.** Replit's preview pane defaults to localhost:80 → 8081. A 50-line Node script bridges 8081 → Vite (5000) so the React app is the main webview. WebSockets (Vite HMR) are upgraded transparently.

Everything else — the tokens, the i18n direction rule, the screen list, the seeded numbers, the role permissions, the cold-ischemia ticker, the Postman collection — matches the brief exactly.
