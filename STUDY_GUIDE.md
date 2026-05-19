# JUMP — Complete Study Guide

> A line-by-line, folder-by-folder, "why-did-we-choose-this" walkthrough of the
> Jordanian Unified Medical Platform, written for the project owner who needs
> to defend every decision in detail.

**How to use this document**

1. Read Part 1 (Big Picture) end-to-end. It is short and explains the whole
   system in plain English.
2. Read Part 2 (Tech Stack & Why) so you can defend each choice.
3. Skim Parts 3–6 (the file-by-file tours). You don't need to memorize them —
   you need to be able to find any file fast and know what's in it.
4. Read Part 7 (Request Lifecycles) so you can narrate "what happens when a
   user does X."
5. Read Part 8 (Medical / Domain Glossary). Most "gotcha" questions come from
   here.
6. Drill Part 9 (Q&A Bank, 200+ questions). Speak the answers out loud.

---

## Table of contents

1. [Big picture — what JUMP is and who uses it](#1-big-picture)
2. [The full tech stack and why each piece was chosen](#2-tech-stack-and-why)
3. [How the project runs (workflows, ports, proxy)](#3-how-the-project-runs)
4. [Root of the repository — every file explained](#4-root-of-the-repository)
5. [Backend deep dive (`jump/backend/`)](#5-backend-deep-dive)
   - [5.1 The `jump/` Django project package](#51-the-jump-django-project-package)
   - [5.2 The Django apps under `apps/`](#52-the-django-apps)
   - [5.3 Cross-cutting concerns: auth, audit, notifications, Celery](#53-cross-cutting-concerns)
   - [5.4 Migrations, seed data, management commands](#54-migrations-seed-management)
6. [Frontend deep dive (`jump/frontend/`)](#6-frontend-deep-dive)
   - [6.1 Entry points, routing, layouts](#61-entry-points-routing-layouts)
   - [6.2 `src/lib/` — the toolbox](#62-srclib--the-toolbox)
   - [6.3 `src/components/` — reusable UI](#63-srccomponents--reusable-ui)
   - [6.4 `src/pages/` — every screen](#64-srcpages--every-screen)
   - [6.5 Styling: Tailwind, tokens, dark-only theme](#65-styling-tailwind-tokens-dark-only-theme)
7. [Request lifecycles (login, patient creation, donor matching)](#7-request-lifecycles)
8. [Medical and domain glossary](#8-medical-and-domain-glossary)
9. [Q&A bank — 200+ rehearsal questions](#9-qa-bank)
10. [Things that always confuse newcomers](#10-things-that-always-confuse-newcomers)

---

## 1. Big picture

### What is JUMP?

**JUMP** (Jordanian Unified Medical Platform) is a **national organ-transplant
coordination system** for Jordan. It is one application with **three audiences**:

| Audience | What they do on JUMP |
|---|---|
| **Hospital staff** — doctors, nurses, lab techs, radiologists, neurologists, transplant coordinators | Register patients, upload medical documents, run OCR/AI on imaging, register donors (deceased or living), run brain-death checklists, view labs, look at matches their patients are part of. |
| **Ministry of Health (MoH) coordinators** | See the national waiting list, approve organ-allocation matches, oversee living-donor approvals, monitor hospital readiness on the surveillance map, provision new user accounts. |
| **The public / patients** | Pre-register as an organ donor through the public portal, generate a QR donor card, read the FAQ. Logged-in patients have a personal dashboard with their labs, vitals, history, and the hospitals that have access to them. |

### Why "unified"?

Today, Jordan's transplant data lives in spreadsheets, paper folders, and
separate hospital systems. JUMP unifies four things into one platform:

1. **Identity** — one account per person across every hospital.
2. **Records** — labs, imaging, surgeries, and documents in one timeline.
3. **Allocation** — one national waiting list and one matching engine
   (kidney via KDPI/KAS, liver via MELD-Na/PELD), so MoH controls fairness.
4. **Surveillance** — one live map of hospital readiness, ICU capacity, blood
   availability, and outbreak alerts.

### Why two organs only (kidney + liver)?

The platform supports **kidney** and **liver** in production. Heart is
modelled in the schema (`heart_program_active` on `Hospital`) but **off by
default** because Jordan's national heart-transplant program is currently
dormant. This is a real-world clinical constraint, not a technical limit.

### What is the demo data?

- ~12 real Jordanian hospitals (King Hussein Medical Center, Jordan
  University Hospital, etc.) with GPS coordinates.
- ~38 user accounts across all 7 roles (doctor, lab tech, nurse, radiologist,
  neurologist, hospital coordinator, MoH coordinator) plus 4 patient accounts.
- 10 named demo patients with full histories, plus sample donors,
  living-donor applications, brain-death cases, and notifications.
- All demo passwords are `JumpDemo!2026`.

---

## 2. Tech stack and why

The stack is deliberately conservative. Every choice is justified below.

### Backend

| Choice | What it is | Why this and not something else |
|---|---|---|
| **Python 3.11** | The language. | Mature, huge medical/scientific ecosystem (numpy, torch, tesseract bindings). Most ML/OCR libraries are Python-first. |
| **Django 5.1** | Full-stack web framework. | Batteries included: ORM, migrations, admin, auth, sessions, CSRF. Hospital-scale projects benefit from a strict ORM and admin out of the box. We never have to hand-write a query builder, migration runner, or admin panel. |
| **Django REST Framework (DRF) 3.15** | REST API layer on top of Django. | Industry standard. Gives us serializers, generic views, viewsets, permissions, throttling, content negotiation. The alternative (FastAPI) would be faster per request but would force us to write the ORM, migrations, admin, and auth ourselves. |
| **PostgreSQL 16** | The database. | ACID, mature, JSON support (we store HLA profiles and authorized-organs lists as JSON columns), and **`pgvector`** for the AI/RAG embeddings we use in the records pipeline. MySQL would not give us pgvector. |
| **Redis 7** | In-memory key/value store. | Triple-duty: (1) **Celery broker**, (2) **cache**, (3) **session backend** via `cached_db` so a Redis restart never logs hospital users out. |
| **Celery 5.4** (worker + beat) | Background job and scheduler. | We need *two* things async: long-running jobs (OCR a PDF, run an AI patient-file generation) and a *scheduler* that ticks every 60s for cold-ischemia countdowns. Celery's worker + beat split does both. |
| **SimpleJWT 5.5** | JWT auth for DRF. | Stateless tokens (access 12h, refresh 7d). Suits an SPA where the browser holds the token and we don't want session round-trips. Throttled to **5 logins/min** and **10 refreshes/min** at the rate-limit layer. |
| **django-cors-headers** | CORS middleware. | Needed because the SPA and API can be served from different hosts in production. In dev we let Vite proxy `/api` so CORS is moot, but the package is here for prod. |
| **whitenoise 6.7** | Static-file serving in production. | Django doesn't serve static files in production by default. Whitenoise gives us compressed, hashed, immutable static files without nginx. |
| **gunicorn 21** | Production WSGI server. | Battle-tested. We don't pick uvicorn because we don't need ASGI (no websockets in the API). |
| **psycopg2-binary 2.9** | Postgres driver for Python. | The reference driver. |
| **Anthropic SDK 0.97 (Claude)** | LLM for the "AI patient file" feature. | Best long-context model for clinical document summarization. Calls are mocked when no API key is set so demos don't fail. |
| **pytesseract + pdf2image** | OCR pipeline. | Tesseract is the dominant open-source OCR engine; pdf2image rasterizes PDFs for it. The platform must work without paid OCR services. |
| **sentence-transformers + transformers + torch** | Embedding model for RAG. | We chunk extracted text and store vectors in `pgvector` so the LLM can pull only the relevant chunks. |
| **qrcode 8.0 + Pillow 12** | Donor-card QR generation, image processing. | Standard. |

### Frontend

| Choice | What it is | Why this and not something else |
|---|---|---|
| **React 18 (plain JavaScript, no TypeScript)** | UI library. | React is the dominant SPA library. Plain JS was an explicit project requirement — the codebase has no `.ts`/`.tsx` files anywhere. This keeps the build trivial and lowers the barrier for clinical contributors. |
| **Vite 6** | Dev server + bundler. | Instant cold start, ESM-first, HMR over WebSocket. The alternative (CRA / webpack) is slower and is now unmaintained. |
| **React Router 6** | Client-side routing. | The standard. Allows the nested layout pattern we use (`/app/*` rendered inside `AppLayout`, public pages inside `PublicLayout`). |
| **Tailwind CSS 3.4** | Utility-first CSS. | Lets us style without authoring CSS files. Combined with our token system (`tokens.css`) we get a consistent dark theme without ever picking a hex code in component code. |
| **@tailwindcss/forms** | Form-element reset. | Makes native `<input>`, `<select>`, etc. styleable. |
| **axios 1.7** | HTTP client. | Interceptor model is cleaner than `fetch` for what we need: attach a Bearer token to every request and automatically retry on 401 after a token refresh. |
| **react-leaflet 4 + leaflet 1.9** | Map rendering. | Leaflet is the dominant open-source map library; react-leaflet wraps it. Used in the MoH **Surveillance** page to render Jordan's governorates. We do not use Google Maps because of licensing and offline-friendly tiles. |
| **qrcode.react 4** | Render QR codes inline as SVG. | Used on the donor card page so the QR is crisp at any size. |
| **recharts 2.13** | Charts. | Composable React-first chart library. Used on dashboards. |
| **ESLint 9 + flat config** | Linter. | Catches dead code, hook misuse, and bad React patterns before they ship. |

### Infra

| Choice | What it is | Why |
|---|---|---|
| **Replit workflows (6 of them)** | Process supervisor. | Each long-running process is its own named workflow: Redis, Django API, Celery Worker, Celery Beat, Vite, Edge Proxy. This lets us restart any one without touching the others. |
| **Edge proxy (`edge-proxy.mjs`, 53 lines)** | Pure-Node HTTP/WS proxy from `:8081` to Vite on `:5000`. | Replit exposes one public port; the edge proxy forwards everything to Vite, which in turn proxies `/api` to Django. This single-entrypoint design also tunnels Vite's HMR WebSocket transparently. |

### What we explicitly did **not** choose, and why

- **No TypeScript** — explicit project requirement; tooling must stay simple.
- **No light theme / no new color tokens** — explicit project requirement;
  the platform is dark-only with a fixed token system in `tokens.css`.
- **No new branding** — explicit; the platform is a public-sector tool, not a
  product. The UI stays neutral.
- **No GraphQL** — REST is simpler, plays well with DRF generic views, and
  every screen has a well-defined endpoint anyway.
- **No Redux / Zustand** — the data is request-bound. We use React Context
  only for *auth* and *i18n* (two values that truly are global).
- **No nginx in dev** — the Node edge proxy is 53 lines and good enough.

---

## 3. How the project runs

### The six workflows (defined in `.replit`)

```
┌─────────────────────────────────────────────────────────────┐
│  Replit launches all six in parallel when you click "Run":  │
├─────────────────────────────────────────────────────────────┤
│  Redis          → redis-server :6379                        │
│  Django API     → manage.py runserver 0.0.0.0:8000          │
│  Vite           → npm run dev (binds :5000)                 │
│  Celery Worker  → celery -A jump worker -l info             │
│  Celery Beat    → celery -A jump beat -l info               │
│  Edge Proxy     → node jump/edge-proxy.mjs (binds :8081)    │
└─────────────────────────────────────────────────────────────┘
```

### Port map

| Internal port | What's there | External port |
|---|---|---|
| 5000 | Vite dev server | 5000 (also reachable via 8081→5000) |
| 6379 | Redis | not exposed |
| 8000 | Django API | 8000 |
| 8081 | Edge proxy | **80** (the main public entry point) |

### The request pipeline (top to bottom)

```
Browser
   │  GET https://<host>/app/dashboard
   ▼
Edge proxy (port 80 → 8081, Node, 53 lines)
   │  forwards EVERYTHING to 127.0.0.1:5000
   ▼
Vite dev server (port 5000)
   │  serves the SPA HTML+JS for any non-/api path
   │  proxies /api/* to 127.0.0.1:8000
   ▼
Django (port 8000)
   │  routes /api/v1/* into the right app
   ▼
PostgreSQL  ⟷  Redis (cache, sessions, Celery broker)
                  ▲
                  │ schedules tick-cold-ischemia every 60s
                  │
            Celery Beat ──── enqueues ───▶ Celery Worker
                                              │
                                              ▼
                                       executes the task
                                       (decrements timers,
                                       writes notifications)
```

### Why three separate ports (proxy → Vite → Django)?

- The hosting platform only exposes **one** public port. Edge proxy collapses
  that into a single entrypoint.
- Vite handles HMR for the SPA *and* proxies `/api` to Django so the browser
  sees one origin (no CORS in dev).
- Django runs on its own port so it can be restarted independently and so
  Celery workers can talk to it via the database/Redis without going through
  HTTP.

### How HMR (hot reload) survives the proxy

Vite's HMR runs over WebSocket. The edge proxy listens for HTTP `Upgrade`
events and tunnels them transparently to Vite (`server.on("upgrade", ...)`
in `edge-proxy.mjs`). Without this, edits would not auto-refresh the browser.

---

## 4. Root of the repository

This is the top level — what you see when you open the project. Each entry
below is its actual purpose, not just a guess.

```
artifacts-monorepo/
├── .agents/           Custom skills the agent is allowed to use (skill files).
├── .cache/            Tool cache. Ignore.
├── .config/           Editor/runtime config. Ignore.
├── .git/              Git internals. Never edit by hand.
├── .github/           GitHub-only configuration (workflows folder, etc.).
├── .local/            Per-session agent state (skills, plans). Not shipped.
├── .pythonlibs/       The installed Python venv. Auto-managed.
├── .upm/              Replit package-manager metadata.
├── artifacts/         Reserved by the pnpm-workspace template; unused here.
├── attached_assets/   Files you've dropped into the chat (screenshots, etc.).
├── jump/              ★ The actual application. Everything ships from here.
├── postman/           Postman collection for hand-testing the API.
├── scripts/           Shell helpers (setup-local.sh, post-merge.sh).
│
├── .env.example       Sample env vars for a fresh clone.
├── .gitguardian.yaml  Secret-scanning config.
├── .gitignore         Files git must ignore (.replit, node_modules, etc.).
├── .replit            Replit workflow + port config. THE most important
│                      infra file in the repo.
├── .replitignore      Files Replit's preview iframe must not serve.
├── replit.nix         Nix packages installed in the container (tesseract,
│                      libjpeg, freetype, etc. — needed for OCR + Pillow).
├── pyproject.toml     Python project metadata (PEP 621).
├── uv.lock            Lockfile from `uv`, the fast Python installer.
├── requirements.txt   Pinned Python deps mirrored at the root for tools that
│                      don't read pyproject.toml.
├── skills-lock.json   Agent skill version pins.
│
├── README.md          Public docs (install, demo accounts, key features).
├── PROJECT.md         Internal project notes.
├── PROJECT_GUIDE.md   Older long-form guide.
├── PROJECT_OVERVIEW.md  Original architecture summary.
├── JUMP_Demo_Accounts.pdf  Printable handout with demo credentials.
```

### Each root file in one sentence

| File | Purpose |
|---|---|
| `.replit` | Declares the 6 workflows, the run button, deployment target, port mapping, and Nix packages. Without this, "Run" does nothing. |
| `replit.nix` | Lists Nix packages that must exist in the container (tesseract for OCR; libjpeg/freetype/etc. for Pillow). |
| `.env.example` | Documents which env vars exist (`DATABASE_URL`, `REDIS_URL`, `DJANGO_SECRET_KEY`, etc.). You copy it to `.env` locally and fill in values. |
| `.gitignore` | Lists files git must never track. |
| `.gitguardian.yaml` | Configures the secret-scanner (so the dev secret key in `settings.py` is allowed-listed). |
| `pyproject.toml` | Modern Python project metadata; what `uv` and `pip` consult. |
| `uv.lock` | Deterministic Python lockfile. |
| `requirements.txt` | Legacy pinned list of Python deps. We keep it for tools that don't speak `uv`. |
| `scripts/setup-local.sh` | One-shot: installs Python + Node deps, migrates, seeds. |
| `scripts/post-merge.sh` | Runs automatically after the platform merges a task branch (re-installs deps, re-migrates). |
| `postman/` | Postman collection so you can hit the API by hand without a UI. |

---

## 5. Backend deep dive

The backend lives in `jump/backend/`. The shape:

```
jump/backend/
├── manage.py                Django entry point ("python manage.py …").
├── requirements.txt         Same deps as the root file (mirror for `cd`-based workflows).
├── Procfile                 Heroku-style process declarations.
├── celerybeat-schedule      Beat's on-disk schedule cache. Auto-generated.
│
├── jump/                    ★ The Django project package (settings, urls, celery).
├── apps/                    ★ Nine Django apps that contain all features.
├── seed/                    JSON/Python data used by management commands.
├── staticfiles/             Where `collectstatic` writes for production.
└── jumpmedia/               Uploaded medical files (PDFs, images). git-ignored.
```

### 5.1 The `jump/` Django project package

Inside `jump/backend/jump/`:

| File | Purpose |
|---|---|
| `__init__.py` | Loads the Celery `app` so Django sees it on import. |
| `settings.py` | All Django configuration (see deep dive below). |
| `urls.py` | Top-level URL router — mounts each app under `api/v1/…`. |
| `celery.py` | Boots the Celery `app` named `"jump"`, autodiscovers tasks. |
| `wsgi.py` | Sync entry point used by `gunicorn`. |
| `asgi.py` | Async entry point. Present but unused (no websockets). |

#### `settings.py` — the big one

Worth memorizing in chunks because every quirky behavior in the app traces
back here.

- **Debug + secret keys**
  `DEBUG = os.environ["DJANGO_DEBUG"] == "true"`. If `DEBUG` is false you
  **must** set `DJANGO_SECRET_KEY` and `DJANGO_JWT_SIGNING_KEY` or Django
  refuses to start (we raise `RuntimeError`). In dev, a hardcoded `_DEV_*`
  secret is used so a fresh clone runs without surprise env errors.

- **`ALLOWED_HOSTS`** opens to `*` in dev (because the Replit host header is
  unpredictable) and is restrictive in prod (defaults to `localhost`).

- **`INSTALLED_APPS`** — DRF + SimpleJWT + corsheaders + our nine
  `apps.*` packages.

- **Database** — `_database_from_env()` parses `DATABASE_URL` if present
  (Neon, Supabase, etc.), otherwise falls back to discrete `PG*` env vars.
  If hostname contains `"neon"`, SSL is forced.

- **Auth** — `AUTH_USER_MODEL = "accounts.User"` (custom model, see
  §5.2.1). `AUTH_PASSWORD_VALIDATORS` is empty because validation lives at
  the serializer layer for finer control.

- **Time zone** — `Asia/Amman`, `USE_TZ = True`. All timestamps are stored
  in UTC in Postgres but display in Amman time.

- **Upload limits** — `DATA_UPLOAD_MAX_MEMORY_SIZE = 10 MB`. Anything
  bigger is rejected before reaching a view. This protects the AI pipeline
  from oversized PDFs.

- **DRF defaults** —
  - All endpoints require auth unless overridden.
  - JSON renderer only (no browsable API in prod).
  - Throttles: `anon` 60/min, `user` 300/min, `login` 5/min,
    `token_refresh` 10/min, `portal_register` 5/hour.

- **SimpleJWT** — access token 12h, refresh 7d, header `Bearer …`.

- **Redis** wired three times:
  1. As the `default` cache backend.
  2. As the session store (`cached_db` so a Redis crash doesn't log out
     hospital users).
  3. As the Celery broker and result backend.

- **Celery Beat schedule** — one entry: run
  `apps.coordination.tasks.tick_cold_ischemia` every **60 seconds**. This is
  what keeps every active match's countdown moving.

- **CORS** — open in DEBUG, locked down in production via an env-var
  allowlist.

#### `urls.py` — the API map

```python
api/v1/                        → apps.accounts.urls  (login, refresh, me, hospitals, users, neurologists)
api/v1/auth/refresh            → throttled JWT refresh
api/v1/                        → apps.patients.urls
api/v1/records/                → apps.records.urls
api/v1/coordination/           → apps.coordination.urls
api/v1/surveillance/           → apps.surveillance.urls
api/v1/intelligence/           → apps.intelligence.urls
api/v1/portal/                 → apps.portal.urls
api/v1/notifications/          → apps.notifications.urls
admin/                         → Django admin
```

Plus `static(MEDIA_URL, …)` so uploaded files are servable in dev.

#### `celery.py`

Eight lines. Sets `DJANGO_SETTINGS_MODULE`, creates `Celery("jump")`, reads
config from Django settings with the `CELERY` namespace, and tells Celery to
autodiscover `tasks.py` in every installed app.

### 5.2 The Django apps

Every app is a directory under `jump/backend/apps/`. **Every app follows the
same anatomy**, which is the standard Django convention — once you understand
this, you understand all nine of them.

#### The Django-app anatomy (memorize this once)

```
apps/<name>/
├── __init__.py        Makes the folder a Python package. Usually empty.
├── apps.py            Tiny class that registers the app with Django.
├── models.py          Database tables, as Python classes. ORM lives here.
├── admin.py           Registers models with the Django /admin/ panel.
├── serializers.py     DRF serializers — convert models ↔ JSON, validate input.
├── views.py           DRF views — receive HTTP, call serializers, return JSON.
├── urls.py            Maps URL paths in this app to its views.
├── migrations/        Auto-generated DB-migration scripts. Tracked in git.
├── management/        Custom `python manage.py …` commands (seed scripts).
├── tasks.py           Celery background tasks (only if the app has any).
├── services/          Pure-Python business logic (no DB or HTTP coupling).
└── __pycache__/       Python bytecode cache. NOT tracked in git (the
                        screenshot you saw with .cpython-311.pyc files
                        is auto-generated and safe to delete any time).
```

So when you see `admin_serializers.py` or `admin_views.py` in `accounts/`,
those are just extra serializer/view files split out so the main files don't
get huge. They obey the same anatomy.

Now the nine apps, in dependency order.

#### 5.2.1 `apps.common` — shared building blocks

| File | What's in it |
|---|---|
| `models.py` | `AuditEntry` — one row per "thing that happened" (who did what to which entity, before/after JSON). |
| `audit.py` | The `record(...)` helper. Every important view calls this so the audit trail stays consistent. |
| `permissions.py` | DRF permission classes: `IsMoh`, `IsHospitalStaff`, `IsPatient`, etc. Imported everywhere. |
| `donor_status.py` | The canonical list `DONOR_PATIENT_STATUS`. Single source of truth so coordination/patients agree. |

Used by **every** other app. Has no own URLs.

#### 5.2.2 `apps.accounts` — identity and authentication

The hub. Anything to do with users, hospitals, or tokens.

| File | What's in it |
|---|---|
| `models.py` | `Hospital` (name_en/ar, governorate, sector, lat/lng, `is_transplant_authorized`, JSON `organs_authorized`); custom `User` (`email` username, role, FK to `Hospital`); `MohHospitalAssignment` (many-to-many between MoH coordinators and hospitals). |
| `serializers.py` | `UserSerializer`, `HospitalSerializer`, `JumpTokenObtainPairSerializer` (the JWT login serializer — adds `user` to the response so the SPA gets identity + tokens in one round-trip). |
| `admin_serializers.py` | `UserAdminCreateSerializer` (provisioning by MoH; generates a default password if none supplied). |
| `views.py` | `LoginView` (throttled), `ThrottledTokenRefreshView`, `MeView` (returns the authed user), `HospitalListView` (open to all so the public Register page can show hospitals), `RegisterView` (MoH-only user provisioning), `NeurologistsAtMyHospitalView` (used by the brain-death wizard). |
| `admin_views.py` | `UserAdminViewSet` — full CRUD on users, MoH-only. |
| `urls.py` | Wires `auth/login`, `auth/refresh`, `auth/register/`, `me`, `hospitals`, `accounts/neurologists/`, `accounts/moh-assignments/`, plus the router for `/users/`. |
| `management/` | `seed_hospitals`, `seed_demo`, `seed_round2_demo` etc. (see §5.4). |

**Why a custom User model?** Because Django's default user has `username +
first_name + last_name`. We need `email`, `full_name`, `role`, and a FK to
`Hospital`. Subclassing `AbstractBaseUser + PermissionsMixin` is the
recommended way.

**Why a 7-role enum and not Django groups?** Roles are mutually exclusive
and drive scoping logic (a doctor at hospital A can only see patients at A).
A simple `CharField` is easier to query and reason about than groups.

#### 5.2.3 `apps.patients` — patient records

| Concept | Detail |
|---|---|
| `Patient` | Demographics, blood type, national ID, donor status, hospital relationships. |
| `MedicalHistoryEntry` | Free-text history entries (diagnoses, surgeries) tied to a patient. |
| `Relative` | Family contacts (used for consent flows and HLA crossmatch). |
| Views | List/create patients (scoped to the caller's hospital), patient detail, "my labs/vitals/relatives" for logged-in patients. |
| `management/` | `seed_patients` — creates the 10 named demo patients. |

#### 5.2.4 `apps.records` — documents, OCR, AI patient file

This is the biggest single app because it owns the AI pipeline.

| File | Purpose |
|---|---|
| `models.py` | `Document` (uploaded PDF/image), `ExtractedField`, `ImagingFinding`, `ImagingDocument`, `ReportChunk` (vector-embedded chunks for RAG using `pgvector`). |
| `serializers.py` | DRF serializers for the above + the `generate_patient_file` request/response shapes. |
| `views.py` | Upload, list, retrieve documents; "generate patient file" endpoint that kicks off the Celery job. |
| `tasks.py` | `generate_patient_file(patient_id, document_ids, user_id)` — async pipeline: download bytes → OCR → chunk + embed → call Claude → write structured history rows. |
| `vision_ai.py` | The image-analysis helpers. Wraps the LLM with safe fallbacks (returns a synthetic finding when no API key is configured so demos still work). |
| `services/` | Pure logic that doesn't touch DB or HTTP (chunking, prompt assembly). |

**Why a separate `tasks.py`?** Because OCR + LLM calls can take 30+ seconds.
We must not block an HTTP request. Celery hands the work off so the view
returns immediately with a job id.

**Why `pgvector`?** So we can store the embedding of each text chunk in the
same Postgres database as everything else, and query "nearest neighbours to
this question vector" without standing up a separate vector DB (Pinecone,
Weaviate, etc.).

#### 5.2.5 `apps.coordination` — donors, waiting list, matching, brain death

The heart of the platform.

| Concept | Detail |
|---|---|
| `Donor` | Deceased (brain or cardiac death), living, or pre-registered. Stores donor age, weight, comorbidities, HCV status, **HLA profile** (JSON). |
| `WaitingListEntry` | One row per (recipient, organ). Stores recipient labs (creatinine, bilirubin, INR, sodium, albumin), urgency, `cpra` (kidney sensitization), `dialysis_start_date`, etc. |
| `Match` | A donor↔recipient candidate with a cold-ischemia countdown and one of seven statuses (`proposed`, `awaiting_moh`, `awaiting_family`, `approved`, `connected`, `expired`, `cancelled`). |
| `BrainDeathConfirmation` | Two-neurologist checklist: GCS, apnea test, time of declaration. |
| `LivingDonorApplication`, `LivingDonorWorkup`, `LivingDonorProfile` | The full living-donor flow (apply → workup → submit → MoH approve/reject). |
| `services/` | The matching engine: **KDPI** for kidney, **MELD-Na/PELD** for liver. Returns ranked lists. |
| `tasks.py` | `tick_cold_ischemia` runs every 60s — decrements every active match's timer, marks expired ones, and fires "50% remaining" / "20% remaining" notifications (dedupe-aware). |
| `views.py` | All donor/match/brain-death/living-donor endpoints. |

**Why model brain death as its own table and not a boolean on Patient?**
Because brain death is a *protocol*, not a state — two neurologists, a GCS,
an apnea test, an exact declaration timestamp. Storing it as a separate row
gives us auditability ("who confirmed, when") and supports edits without
mutating the patient record.

#### 5.2.6 `apps.surveillance` — national public-health view

| Concept | Detail |
|---|---|
| `HospitalReadinessSnapshot` | Periodic snapshot of ICU beds, OR availability, blood-bank stock per hospital. |
| `Governorate` | One row per Jordanian governorate with GeoJSON or a simplified polygon. |
| `OutbreakAlert` | Disease alerts that affect transplant decisions (e.g. CMV outbreak). |

The MoH "Surveillance" page renders the Leaflet map of Jordan and overlays
these rows.

#### 5.2.7 `apps.intelligence` — decision support

| Concept | Detail |
|---|---|
| `SuitabilityAssessment` | "Is this donor suitable for this recipient?" Stored AI/rule output. |
| `DrugInteractionCheck` | Nephrotoxic/immunosuppression alerts. |

Surfaced on the hospital "Intelligence" page.

#### 5.2.8 `apps.portal` — public donor registry

| Concept | Detail |
|---|---|
| `DonorRegistration` | A public-facing pledge: name, national ID, organs pledged, QR token. |
| Views | Open `POST /portal/register` (rate-limited 5/hour by IP), `GET /portal/card/<token>` to render the verified donor card. |

This is the **only** part of the API that is truly public (no JWT required).

#### 5.2.9 `apps.notifications` — auditable in-app alerts

| Concept | Detail |
|---|---|
| `NotificationLog` | Every notification ever fired (sender, recipients, event name, payload, read state). 14 trigger events are wired across the platform. |
| `notify.py` | The `send(event, recipient_user, *, sender_user, extra_context, …)` helper. Has audience-resolver helpers (`doctors_at`, `all_moh`, `role_at`, `send_to_many`). All `sender_user` / `extra_context` args are **keyword-only** to keep call sites readable. |
| Views | List notifications, unread count badge, mark-read endpoint. |

The frontend bell icon polls `notifications/unread-count/` every 30s.

### 5.3 Cross-cutting concerns

#### Auth flow (end-to-end)

1. Browser POSTs `email + password` to `/api/v1/auth/login`.
2. `LoginView` (subclass of SimpleJWT's `TokenObtainPairView`) uses our
   `JumpTokenObtainPairSerializer`, which validates the password and **also
   appends the `user` payload** to the response.
3. Response: `{ access, refresh, user: { id, email, full_name, role,
   hospital_id, … } }`.
4. SPA stores `access` (12h), `refresh` (7d), and `user` in `localStorage`.
5. The axios request interceptor attaches `Authorization: Bearer <access>`
   to every subsequent request.
6. When the API returns 401, the response interceptor calls
   `/api/v1/auth/refresh` once, retries the original request with the new
   access token, and only logs the user out if refresh also fails.
7. The `login` endpoint is throttled to **5/min/IP**. Refresh is
   **10/min/IP**.

#### Permission scoping (the rule that drives most "why can't I see this?" bugs)

- **MoH** sees everything nationally.
- **Hospital staff** see only rows whose `hospital_id` equals theirs.
- **Patients** see only their own data.

This is enforced inside every view's `get_queryset()`, not in middleware.
That way each endpoint can be specific about what "scoped" means for its
table (some are scoped via `hospital`, some via `attending_user`, etc.).

#### Audit trail

`apps.common.audit.record(request, action, entity, entity_id, *, before=None,
after=None)` writes an `AuditEntry` row. Every state-changing view calls it.
`before` and `after` are keyword-only so the call sites stay readable.

#### Celery topology

- **Worker** consumes tasks from Redis and runs them.
- **Beat** reads `CELERY_BEAT_SCHEDULE` from settings and pushes scheduled
  tasks onto Redis.
- The only scheduled task today is `tick_cold_ischemia` every 60 seconds.
- On-demand tasks (`generate_patient_file`) are queued from views via
  `.delay()`.

### 5.4 Migrations, seed data, management commands

- **Migrations** (`apps/*/migrations/`) are Django's schema-as-code. Every
  schema change is a new numbered file (`0001_initial.py`, `0002_…`).
  *Never* edit a migration after it has been applied to a shared DB.
- **`seed/`** at the backend root holds JSON fixtures (hospitals,
  governorates, etc.) consumed by management commands.
- **Management commands** live in `apps/<app>/management/commands/*.py`:
  | Command | Effect |
  |---|---|
  | `seed_hospitals` | Loads the 12 real Jordanian hospitals with GPS. **Required** for a fresh clone. |
  | `seed_round2_demo` | Creates the named staff accounts + sample donors/notifications. **Required** for login to work in demos. |
  | `seed_demo` | Older comprehensive demo (10 patients with histories). |
  | `seed_patients` | Just the 10 demo patients. |

You run them like `python manage.py seed_hospitals`.

---

## 6. Frontend deep dive

The frontend lives in `jump/frontend/`.

```
jump/frontend/
├── index.html              The SPA shell.
├── package.json            Deps + scripts.
├── vite.config.js          Vite config + the /api proxy to Django.
├── tailwind.config.js      Tailwind setup + color tokens.
├── postcss.config.js       PostCSS plugins (autoprefixer, tailwindcss).
├── eslint.config.js        Flat-config ESLint rules.
├── node_modules/           Installed deps. Auto-managed. The huge folder you
│                            saw with @babel, @vitejs, @types, axios, etc.
│                            **This is normal** — every npm project has one,
│                            and it's git-ignored. Never edit anything inside.
└── src/
    ├── main.jsx            React entry point: mounts <App/> + providers.
    ├── App.jsx             ★ Route table (see §6.1).
    ├── index.css           Tailwind directives + global resets.
    ├── tokens.css          ★ All CSS custom properties (the theme).
    ├── layouts/            Shells that wrap groups of pages.
    ├── pages/              One file per screen.
    ├── components/         Reusable UI pieces.
    └── lib/                JS utilities: auth, api client, i18n, etc.
```

### `node_modules/` — what those folders actually are

Almost every screenshot of a "what is all this stuff" moment is
`node_modules/`. Here is the truth:

- **It is the cache of every npm package** your `package.json` depends on,
  plus every package *those* packages depend on. `axios` alone pulls in
  `follow-redirects`, `form-data`, etc.
- **You never edit it.** It is rebuilt by `npm install`.
- **It is git-ignored.** Your repo does not ship with it.
- Folders that start with `@` (`@babel`, `@vitejs`, `@tailwindcss`) are
  **scoped packages** — npm's way of grouping packages by publisher.
- Strange names like `array.prototype.flat`, `call-bind`, `available-typed-arrays`
  are **polyfills/utility shims** that other libraries use internally. They
  are not yours to think about.

You can safely delete `node_modules` at any time; `npm install
--legacy-peer-deps` will recreate it.

### `__pycache__/` — what those `.cpython-311.pyc` files are

Same idea on the Python side. When Python imports `accounts/models.py`, it
compiles the source to bytecode and stores it in `accounts/__pycache__/models.cpython-311.pyc`
so the next import is faster. You never edit `.pyc` files. They are
git-ignored. You can delete `__pycache__/` any time — Python re-creates it
on the next import.

### 6.1 Entry points, routing, layouts

#### `main.jsx`

The 10-line bootstrap. Imports React, the root component, the providers
(`AuthProvider`, `I18nProvider`), and the Tailwind CSS. Calls
`createRoot(...).render(<Providers><App/></Providers>)`.

#### `App.jsx`

The route table. Three top-level zones:

- **Bare routes** (no layout): `/` (decides where to send you), `/login`,
  `/portal` (legacy redirect).
- **Public layout** (`PublicLayout`): `/register`, `/faq`.
- **App layout** (`AppLayout`): everything under `/app/*` — dashboard,
  patients, donors, brain-death, coordination, surveillance, etc.

The `RootRedirect` component reads `useAuth().user` and sends:
- MoH → `/app/coordination`
- Patient → `/app/patient/dashboard`
- Anyone else (hospital staff) → `/app/dashboard`
- Not logged in → renders `<Landing />`

Anything that doesn't match goes to `/`.

#### Layouts

| File | What it draws |
|---|---|
| `layouts/AppLayout.jsx` | Sidebar (role-filtered), Topbar (logo, notifications bell, user menu), and the `<Outlet/>` for page content. Renders only when the user is logged in (redirects to `/login` otherwise). |
| `layouts/PublicLayout.jsx` | Light marketing wrapper for `Register` and `Faq`. |

### 6.2 `src/lib/` — the toolbox

| File | Purpose |
|---|---|
| `api.js` | The axios instance + token storage. Three exported helpers: `setSession`, `clearSession`, `getStoredUser`. Two interceptors: request (attach Bearer) and response (auto-refresh on 401 and retry once). All API calls go through `api`. |
| `auth.jsx` | The `AuthProvider` + `useAuth()` hook. Holds the current `user` in React state and exposes `login(email, password)` and `logout()`. The `EMPTY_AUTH` fallback prevents crashes during Vite HMR (this was the fix for the spurious 403 bug). |
| `i18n.jsx` | The translation hook `useT()`. Currently locked to English (the Arabic strings are in `i18n.ar.js`, retained for future re-enablement). `t(key, fallback)` returns the English string. |
| `i18n.en.js` | English strings (key → text). |
| `i18n.ar.js` | Arabic strings — present but not loaded. |
| `countdown.js` | The `useCountdown(seconds)` hook used by match timers. Ticks every second client-side; the server is the source of truth via Celery Beat. |
| `format.js` | Date/number formatters (`fmtDate`, `fmtDateTime`, etc.) so we don't have inconsistent date strings across pages. |
| `validate.js` | Form validators (email, national ID, etc.). |

### 6.3 `src/components/` — reusable UI

| File | What it is |
|---|---|
| `UI.jsx` | The component kit: `Button`, `Card`, `Field`, `Input`, `Select`, `Textarea`, `Badge`, `Modal`, `Toast`, `EmptyState`, etc. Anything reused on more than one page lives here so the look is consistent. |
| `Sidebar.jsx` | Left nav. Filters items by `user.role` (a patient sees Dashboard/Profile/Hospitals/Relatives; a doctor sees Patients/Records/Imaging/Donors/etc.; MoH sees Coordination/Surveillance/Users). |
| `Topbar.jsx` | Logo, page title, user menu, notifications bell mount. |
| `NotificationsBell.jsx` | Polls `/api/v1/notifications/unread-count/` every 30s, shows the badge, opens a panel with the latest items, marks them read. |
| `JordanMap.jsx` | The Leaflet map wrapper used on the Surveillance page. Loads governorate polygons and overlays readiness snapshots. |
| `Icons.jsx` | Inline SVG icons (so we don't pull a 200KB icon-font dep). |

### 6.4 `src/pages/` — every screen

Pages are grouped by **audience**, not feature, because each role's
navigation is different.

#### `pages/public/` — the unauthenticated front door

| File | Screen |
|---|---|
| `Landing.jsx` | Marketing landing page + the **login form** (left side hero, right side login box). |
| `Register.jsx` | Public donor pre-registration form (national ID, organs pledged). On success the user gets their QR donor card. |
| `Card.jsx` | The donor card page rendered from a token (`/app/card/:token`). QR code + plain summary. Printable. |
| `Faq.jsx` | Frequently asked questions for the public. |

#### `pages/hospital/` — for clinical staff

| File | Screen |
|---|---|
| `Dashboard.jsx` | KPIs and quick actions for hospital users. |
| `Patients.jsx` | Searchable list of the hospital's patients. |
| `NewPatient.jsx` | Patient-creation form. |
| `PatientDetail.jsx` | Full patient view: demographics, history, labs, documents, donor status, brain-death / living-donor entry points. |
| `Records.jsx` | Document inbox: upload, list, view OCR/AI output, generate AI patient file. |
| `OcrImaging.jsx` | Upload an image, see AI-derived findings. |
| `Intelligence.jsx` | Suitability assessments and drug-interaction checks. |
| `Donors.jsx` | List of donors registered at this hospital. |
| `NewDonor.jsx` | Donor-registration wizard (deceased brain/cardiac or living). |
| `LivingDonors.jsx` | Living-donor application + workup pipeline. |
| `BrainDeath.jsx` | Two-neurologist confirmation checklist (GCS, apnea test, declaration time). Auto-advances `Patient.donor_status` when complete. |
| `Labs.jsx` | Lab results view (lab techs). |

#### `pages/moh/` — for the Ministry of Health

| File | Screen |
|---|---|
| `Coordination.jsx` | National waiting list + match approval/rejection. |
| `AllocationPanel.jsx` | The detail panel used inside Coordination. |
| `Surveillance.jsx` | Jordan map + hospital readiness + outbreak alerts. |
| `Users.jsx` | MoH-only user provisioning (create accounts, assign roles, assign hospitals). |

#### `pages/patient/` — for patients themselves

| File | Screen |
|---|---|
| `Dashboard.jsx` | Personal overview: latest labs, vitals, upcoming appointments. |
| `Profile.jsx` | Editable demographics, donor preferences. |
| `Hospitals.jsx` | Which hospitals currently have access to this patient's record. |
| `Relatives.jsx` | Family contacts (used for HLA crossmatch and consent). |

#### `pages/shared/`

| File | Screen |
|---|---|
| `Settings.jsx` | Per-user settings (language, password change). |

### 6.5 Styling: Tailwind, tokens, dark-only theme

- **`tokens.css`** defines every color as a CSS custom property
  (`--color-bg`, `--color-primary`, etc.). The theme is dark by default and
  there is no light mode.
- **`tailwind.config.js`** maps Tailwind utility classes (`bg-bg`,
  `text-muted`, `border-border`, `bg-primary`) to those CSS variables. That
  way pages never hardcode a hex code — they say `className="bg-surface
  text-text border-border"` and the token system decides what those mean.
- **Fonts**: Plus Jakarta Sans (body), Outfit (display), JetBrains Mono
  (code), Noto Sans Arabic (Arabic). All loaded via system + Google Fonts.
- **No new color tokens may be added** — this is an explicit project rule
  to keep the palette stable.

---

## 7. Request lifecycles

Concrete walkthroughs of "what happens when a user does X."

### 7.1 A doctor logs in

```
1. Doctor opens https://<host>/
2. Edge proxy → Vite → SPA loads
3. RootRedirect sees no user in localStorage → renders <Landing/>
4. Doctor submits the login form: POST /api/v1/auth/login
       body: { email, password }
5. Edge proxy → Vite (proxies /api) → Django
6. apps.accounts.views.LoginView runs JumpTokenObtainPairSerializer
       - validates password
       - issues a 12h access token and a 7d refresh token
       - attaches the user object to the response
7. SPA stores { access, refresh, user } in localStorage
8. SPA re-renders → RootRedirect now sees user → Navigate to /app/dashboard
9. AppLayout mounts → Sidebar shows role-appropriate items
10. Dashboard.jsx calls GET /api/v1/patients/ (axios attaches Bearer)
11. patients.views filter by request.user.hospital → returns scoped list
12. Dashboard renders KPIs.
```

### 7.2 The doctor uploads a medical PDF and asks the AI to summarize it

```
1. POST /api/v1/records/documents/ with multipart file
       - DRF MultiPartParser reads the upload
       - 10MB cap from settings rejects oversized files
       - records.views creates Document row, stores file under jumpmedia/
2. Doctor clicks "Generate patient file"
3. POST /api/v1/records/generate-patient-file/
       - records.views enqueues records.tasks.generate_patient_file.delay(...)
       - returns immediately with a task id
4. Celery Worker picks up the task from Redis
5. Task runs:
       - pdf2image rasterizes PDF pages
       - pytesseract OCRs each page
       - sentence-transformers embeds text chunks
       - pgvector ReportChunk rows store the vectors
       - Anthropic Claude is called with relevant chunks
       - structured JSON (diagnoses, labs, imaging, surgeries, alerts) is
         parsed and written back as MedicalHistoryEntry rows
       - apps.notifications.notify.send("patient_file_generated", …)
         creates a NotificationLog row for the doctor
6. The doctor's notifications bell polls every 30s, sees the unread badge,
   opens the panel, and clicks through to the patient's updated timeline.
```

### 7.3 A donor match expires

```
1. Celery Beat (every 60s) enqueues apps.coordination.tasks.tick_cold_ischemia
2. Celery Worker runs it:
       - Atomically decrements time_remaining_seconds by 60 on every active match
       - Marks any whose timer hit zero as status="expired"
3. Outside the transaction it inspects pre-tick snapshots:
       - If a match crossed the 50% threshold → fires cold_ischemia_warning_50pct
       - If a match crossed the 20% threshold → fires cold_ischemia_warning_20pct
       - Dedupes via NotificationLog (one per match per threshold)
4. Targets are computed via notify.doctors_at, notify.all_moh, etc.
5. Frontend countdown ticks once per second client-side (useCountdown), but
   the server timer is the source of truth — refreshing the page always
   shows the canonical value.
```

### 7.4 An MoH coordinator approves a kidney allocation

```
1. MoH opens /app/coordination → fetches the proposed matches.
2. The coordination service ranks candidates with KDPI for kidney
   (or MELD-Na for liver) using donor + recipient data.
3. MoH clicks "Approve" → POST /api/v1/coordination/matches/<id>/approve/
4. coordination.views.MatchApproveView:
       - permission_classes = [IsAuthenticated, IsMoh]
       - records before/after via audit.record(...)
       - updates status to "approved"
       - notify.send("match_approved", …) → both hospitals' doctors get an alert
5. Both hospitals see the match jump status; cold-ischemia timer keeps ticking.
```

---

## 8. Medical and domain glossary

Plain definitions of every clinical term you might be asked about.

| Term | Meaning |
|---|---|
| **Cold ischemia time** | The clock that starts the moment an organ is removed from the donor and ends when it is reperfused in the recipient. Every organ has a viability window (e.g. kidney ≈ 24–36h, liver ≈ 12h). The platform tracks this per-match. |
| **KDPI** (Kidney Donor Profile Index) | A score from 0–100% that summarizes how "average" a kidney is. Computed from donor age, height, weight, ethnicity, hypertension, diabetes, cause of death (CVA), serum creatinine, HCV status, DCD vs not. Lower = better. |
| **KAS** (Kidney Allocation System) | The U.S. allocation algorithm that combines KDPI with the recipient's EPTS (Estimated Post-Transplant Survival). We use a Jordan-adapted variant. |
| **EPTS** | Recipient survival score (age, time on dialysis, prior transplants, diabetes). |
| **MELD-Na** | Liver-allocation score from bilirubin, INR, creatinine, sodium. Higher = sicker = higher priority. |
| **PELD** | Pediatric MELD for liver allocation in children. |
| **HCC exception points** | Extra MELD points granted for hepatocellular carcinoma, because labs alone understate urgency. |
| **HLA** (Human Leukocyte Antigen) | Tissue-typing profile (A, B, DR loci). Closer match = better. Stored as JSON in `Donor.donor_hla_profile`. |
| **CPRA** (Calculated Panel-Reactive Antibody) | A 0–100% score for recipient sensitization. Higher = harder to match. |
| **DCD** (Donation after Circulatory Death) | A donor whose heart has stopped. Different cold-ischemia window than brain-death donors. Tracked via `Donor.kind = "deceased_cardiac"`. |
| **DBD** (Donation after Brain Death) | A donor declared brain-dead while circulation continues mechanically. Tracked via `Donor.kind = "deceased_brain"`. |
| **GCS** (Glasgow Coma Scale) | 3–15 score for level of consciousness. 3 = no response (one of the criteria for brain-death). |
| **Apnea test** | The bedside test that confirms no spontaneous breathing — required for brain-death declaration. |
| **MELD-Na 1A status** | Fulminant liver failure with <7 days expected survival → automatic top priority. |
| **Crossmatch** | Lab test that mixes donor cells with recipient serum to detect preformed antibodies. A *positive* crossmatch is a contraindication. |
| **Pre-registered donor** | A member of the public who pledged organs via the JUMP portal. Stored as `Donor.kind = "pre_registered"` until the moment they become an eligible donor. |
| **Living donor** | Someone donating an organ (kidney lobe or liver lobe) while alive. The flow is application → workup → submit → MoH approval. |
| **Brain-death confirmation** | A *protocol*, not a checkbox: two neurologists, GCS, apnea test, declaration timestamp. Modeled as its own table for auditability. |
| **Family consent package** | The bundle of forms the family signs before donation proceeds. |
| **Hospital sector** | One of `military` (e.g. King Hussein Medical Center), `public` (MoH), `university` (Jordan University Hospital), `private`, or `independent`. Drives reporting and access policies. |

---

## 9. Q&A bank

These are the kinds of questions you should be able to answer in one or two
sentences. Drill them out loud. Each block is grouped by topic and goes from
basic ("what is this folder?") to advanced ("why this choice and not the
alternative?").

### A. Project basics (1–20)

1. **What does JUMP stand for?**
   Jordanian Unified Medical Platform.
2. **What problem does it solve?**
   It unifies organ-transplant coordination across Jordan's hospitals,
   MoH, and the public into one platform — identity, records, allocation,
   surveillance.
3. **Who uses it?**
   Hospital staff (7 roles), MoH coordinators, and the public (donor
   registration + patient portal).
4. **How many roles are there?**
   Seven: Doctor, Lab Tech, Nurse, Radiologist, Neurologist, Hospital
   Coordinator, MoH Coordinator. Patients are an 8th user type but
   functionally a separate audience.
5. **Which organs does it support?**
   Kidney and liver. Heart is modelled but disabled because Jordan's heart
   program is currently dormant.
6. **What is the demo password?**
   `JumpDemo!2026`.
7. **How many demo users exist after seeding?**
   About 38.
8. **What's the public entry point in dev?**
   Port 80 → edge proxy on 8081 → Vite on 5000 → API on 8000.
9. **What language is the backend?**
   Python 3.11.
10. **What language is the frontend?**
    Plain JavaScript (no TypeScript anywhere). This is an explicit project
    rule.
11. **What framework powers the API?**
    Django 5 + Django REST Framework.
12. **What framework powers the UI?**
    React 18 + Vite + Tailwind, with React Router 6.
13. **What database?**
    PostgreSQL 16, with the `pgvector` extension for embeddings.
14. **What's Redis used for?**
    Three things at once: cache, session store (`cached_db`), and Celery
    broker/result backend.
15. **What does Celery do?**
    Runs background jobs (OCR + AI patient file) and scheduled jobs
    (`tick_cold_ischemia` every 60s).
16. **Why two Celery processes?**
    `worker` runs tasks; `beat` schedules them. They're separate so you
    can scale each independently and so one crashing doesn't stop the
    other.
17. **What is the edge proxy?**
    A 53-line Node script that forwards every request from port 8081 to
    Vite on 5000 and tunnels HMR websockets transparently.
18. **What runs in production?**
    Gunicorn serves Django; Whitenoise serves static files; the same
    Vite-built SPA assets are served by Whitenoise or a CDN.
19. **Is the system bilingual?**
    The Arabic strings exist (`i18n.ar.js`) but the app is currently
    locked to English. RTL layout is supported in the layout system.
20. **Is there a light theme?**
    No. Explicitly dark-only.

### B. Repository structure (21–35)

21. **What's the difference between `apps/` and `jump/` inside the backend?**
    `jump/` is the Django **project** (settings, root urls, celery boot).
    `apps/` is the collection of feature **apps**.
22. **Why one Django project and many apps?**
    Django convention. Each app is a self-contained feature with its own
    models, urls, views — easy to add/remove, easy to reason about.
23. **What's in `jump/backend/seed/`?**
    JSON data consumed by management commands (e.g. the 12 hospitals).
24. **What's `jumpmedia/`?**
    Uploaded medical files (PDFs, images). Git-ignored. In prod this
    would move to S3/Azure Blob.
25. **What's `staticfiles/`?**
    Where `collectstatic` writes the compressed/hashed static bundle for
    production. Whitenoise serves from here.
26. **What's `__pycache__/`?**
    Python's bytecode cache. Auto-generated per `.py` file. Never edited.
    Git-ignored. The `.cpython-311` in the filename is just the Python
    version it was compiled with.
27. **What's `node_modules/`?**
    The folder npm installs every dependency into. Rebuilt by
    `npm install`. Git-ignored. The folders with `@` prefixes are scoped
    npm packages (publisher namespaces).
28. **What's `replit.nix`?**
    Lists Nix packages (tesseract, libjpeg, freetype, …) that must exist
    in the container — the *OS-level* deps Pillow and OCR need.
29. **What's `.replit`?**
    The Replit config: the six workflows, port mapping, run button,
    deployment target.
30. **What's `pyproject.toml`?**
    Modern PEP-621 Python project metadata. Read by `uv` and `pip`.
31. **Why both `pyproject.toml` and `requirements.txt`?**
    For tool compatibility. Some tools (`uv`, IDEs) prefer pyproject,
    others (some CI systems) still expect requirements.txt.
32. **What's `uv.lock`?**
    The deterministic lockfile generated by `uv`. Pins every transitive
    dep.
33. **What's `scripts/setup-local.sh`?**
    One-shot installer: Python + Node deps, migrations, seeds.
34. **What's `scripts/post-merge.sh`?**
    Runs automatically by the platform after a task is merged (re-install,
    re-migrate). Configured via `[postMerge]` in `.replit`.
35. **What's `postman/`?**
    Postman collection so the backend can be hand-tested without the SPA.

### C. Backend — Django basics (36–60)

36. **What's `manage.py`?**
    Django's CLI entry point. Every `python manage.py …` command runs
    through it.
37. **What's `settings.py`?**
    The single source of truth for Django config: installed apps,
    middleware, DB, auth, DRF, JWT, Redis, Celery, throttles.
38. **What's `urls.py` at the project level?**
    The root URL router that mounts each app under `api/v1/...`.
39. **What's `wsgi.py` vs `asgi.py`?**
    WSGI is the sync server interface (used by gunicorn); ASGI is the
    async one (would be used if we had websockets — currently unused).
40. **What's the role of `__init__.py` inside `jump/`?**
    Imports the Celery `app` so Django sees Celery as soon as it boots.
41. **What's an "app" in Django?**
    A self-contained Python package with its own models, urls, views,
    migrations.
42. **How many apps does this project have?**
    Nine: `common`, `accounts`, `patients`, `records`, `coordination`,
    `surveillance`, `intelligence`, `portal`, `notifications`.
43. **What's in `models.py`?**
    Python classes that map to database tables. Django's ORM auto-creates
    SQL from these.
44. **What's a migration?**
    A numbered script in `apps/<app>/migrations/` that applies a schema
    change (create table, add column, etc.). Generated by `makemigrations`,
    applied by `migrate`.
45. **Can I edit a migration after it's been applied?**
    Almost never — only if you can re-migrate every existing DB. In
    practice you create a *new* migration.
46. **What's a serializer?**
    A DRF class that converts a model instance to JSON (and validates
    incoming JSON before saving it).
47. **What's a view?**
    A DRF class (or function) that accepts an HTTP request, talks to
    models/serializers, returns a Response.
48. **What's the difference between `generics.ListAPIView` and
    `ViewSet`?**
    Generic views are single-endpoint shortcuts (list, retrieve, create,
    update, destroy individually). A ViewSet bundles all of those for a
    resource and is wired via a router.
49. **What's a router?**
    Maps a ViewSet to RESTful URLs automatically (`GET /users/` list,
    `POST /users/` create, `GET /users/<id>/` retrieve, etc.).
50. **What's in `admin.py`?**
    Registrations that make a model editable in the Django `/admin/`
    panel.
51. **What's a custom user model and why do we have one?**
    `accounts.User` subclasses `AbstractBaseUser`. We use email instead of
    username, plus a `role` and FK to `Hospital`.
52. **How is auth done?**
    JWT via `djangorestframework-simplejwt`. 12h access, 7d refresh,
    Bearer header.
53. **What protects login from brute force?**
    DRF `ScopedRateThrottle` with `login: 5/minute` and
    `token_refresh: 10/minute`.
54. **How are permissions enforced?**
    `permission_classes` on each view, mostly `IsAuthenticated` plus
    custom (`IsMoh`, `IsHospitalStaff`, …) from `apps.common.permissions`.
55. **How is hospital scoping done?**
    Inside each view's `get_queryset()`, e.g.
    `qs.filter(hospital=self.request.user.hospital)` for hospital staff.
56. **What's the audit trail?**
    `apps.common.audit.record(...)` writes one `AuditEntry` row per
    state-changing action with `before`/`after` JSON.
57. **Why are `before`/`after` kwargs keyword-only?**
    To keep call sites readable and to fix the Pylint
    too-many-positional-arguments warning without breaking anything (all
    callers already passed them by name).
58. **What's the file-upload limit?**
    10 MB per request — `DATA_UPLOAD_MAX_MEMORY_SIZE` and
    `FILE_UPLOAD_MAX_MEMORY_SIZE` both 10 MB.
59. **What renderers are enabled?**
    JSON only. No browsable API in prod.
60. **What time zone does the platform use?**
    `Asia/Amman`. Timestamps are stored UTC but displayed Amman-local.

### D. Backend — apps deep-dive (61–95)

61. **What's `apps.common`?**
    The shared kit: `AuditEntry`, the `record()` helper, permission
    classes, donor-status enum. Imported by everyone.
62. **What's `apps.accounts` for?**
    Identity: `Hospital`, `User`, `MohHospitalAssignment`. Owns login,
    refresh, user CRUD, hospital listing.
63. **Why a `MohHospitalAssignment` table?**
    Because the relationship is many-to-many (one MoH coordinator
    oversees several hospitals; one hospital may have multiple MoH
    contacts).
64. **What does `apps.patients` store?**
    Patient demographics, medical-history entries, relatives, lab/vital
    series.
65. **What is `apps.records` responsible for?**
    Document uploads, OCR, AI-driven patient file generation, RAG search
    via pgvector.
66. **Why a separate `tasks.py` in records?**
    OCR + LLM calls can take >30s. They must run async via Celery so
    HTTP requests return immediately.
67. **What's `vision_ai.py`?**
    The image-analysis helpers wrapping the LLM with safe fallbacks
    (returns a synthetic finding when no API key is configured).
68. **What's `pgvector` used for here?**
    Storing vector embeddings of OCR chunks so the LLM gets only the
    relevant context per question.
69. **What's `apps.coordination`?**
    The transplant engine: `Donor`, `WaitingListEntry`, `Match`,
    `BrainDeathConfirmation`, all living-donor models, the matching
    services, and the cold-ischemia tick task.
70. **What are the donor kinds?**
    `deceased_brain`, `deceased_cardiac`, `living`, `pre_registered`, and
    a legacy `deceased` value kept for back-compat.
71. **What are the match statuses?**
    `proposed`, `awaiting_moh`, `awaiting_family`, `approved`,
    `connected`, `expired`, `cancelled`.
72. **What does cold-ischemia tracking look like?**
    `Match.time_remaining_seconds` starts at the organ-specific window
    and is decremented by 60 every minute by `tick_cold_ischemia`.
73. **What triggers the 50%/20% notifications?**
    The same Celery tick task. It snapshots remaining-time before the
    decrement, computes thresholds against `cold_ischemia_window_seconds`,
    and uses `NotificationLog` to dedupe.
74. **How is brain death modelled?**
    As its own table (`BrainDeathConfirmation`) with two neurologist
    FKs, GCS, apnea test result, declaration timestamp. Not a boolean on
    `Patient`.
75. **Why?**
    Auditability and protocol fidelity — brain death is a process with
    multiple checks, not a state.
76. **How does kidney allocation rank candidates?**
    KDPI on the donor side, EPTS-like priority on the recipient side
    (HLA match, CPRA sensitization, dialysis time, urgency).
77. **How does liver allocation rank candidates?**
    MELD-Na for adults / PELD for children, plus HCC exception points
    and the 1A "fulminant" override.
78. **What's `apps.surveillance`?**
    National public-health view: hospital readiness snapshots, governorate
    polygons, outbreak alerts. Powers the Leaflet map.
79. **What's `apps.intelligence`?**
    AI decision-support: suitability assessments and drug-interaction
    checks.
80. **What's `apps.portal`?**
    The public donor pre-registration endpoint (rate-limited 5/hour),
    plus the QR-token donor card.
81. **What's `apps.notifications`?**
    The `NotificationLog` table, the `notify.send()` helper, and the
    bell/unread-count endpoints. 14 trigger events are wired across the
    system.
82. **Why are `sender_user` and `extra_context` keyword-only on
    `notify.send`?**
    Same reason as `audit.record` — readability + Pylint compliance.
    Verified safe because every caller already uses kwargs.
83. **Where do management commands live?**
    `apps/<app>/management/commands/<name>.py`.
84. **Name two seed commands and what they do.**
    `seed_hospitals` (12 real Jordanian hospitals with GPS coords);
    `seed_round2_demo` (named staff accounts + sample donors +
    notifications).
85. **What happens if you skip the seeds?**
    No users exist → you can't log in. The README warns about this.
86. **What's the AI patient-file pipeline (in 1 sentence)?**
    Upload → Celery → OCR (tesseract) → chunk + embed
    (sentence-transformers) → store vectors (pgvector) → call Claude →
    write structured history rows + fire a notification.
87. **What happens if no Anthropic key is set?**
    The vision_ai layer returns mock findings so demos still work.
88. **What's `Hospital.organs_authorized`?**
    A JSON list of organ codes (`"kidney"`, `"liver"`) the hospital is
    licensed to transplant.
89. **Why `heart_program_active = False` by default?**
    Jordan's heart-transplant program is currently dormant. It must be
    explicitly enabled by an MoH admin.
90. **What's `Hospital.needs_verification`?**
    A flag meaning the data was sourced from a secondary reference and
    should be confirmed before going live.
91. **What's the `donor_status` field on a patient?**
    The patient's own donor stance (registered, pending, declined, etc.)
    — separate from `Donor` rows (those represent an active medical
    case).
92. **What's the family-consent package?**
    A bundle of forms generated for the family of a deceased donor.
    Tracked in coordination and surfaced as a notification trigger.
93. **What's a living-donor workup?**
    A series of clinical evaluations the applicant must clear before MoH
    can approve. Each evaluation is one `LivingDonorWorkup` row.
94. **What does MoH approve/reject look like in the API?**
    `POST /coordination/living-donors/<id>/approve/` or `…/reject/` with
    an optional note. Writes audit + notification.
95. **Why is the matching engine in `services/` and not `views.py`?**
    To keep business logic pure (no DB or HTTP coupling) so it can be
    tested in isolation.

### E. Frontend basics (96–125)

96. **What's `index.html`?**
    The SPA shell. One `<div id="root">` and a `<script
    type="module" src="/src/main.jsx">`.
97. **What's `main.jsx`?**
    Mounts React, wraps `<App/>` in `AuthProvider` and `I18nProvider`,
    imports Tailwind.
98. **What's `App.jsx`?**
    The route table.
99. **What's `react-router-dom` doing?**
    Client-side routing — switching screens without a page reload.
100. **Where do role-based redirects live?**
     In `RootRedirect` inside `App.jsx`. MoH → coordination, patient →
     patient dashboard, everyone else → hospital dashboard.
101. **What's the difference between `AppLayout` and `PublicLayout`?**
     `AppLayout` requires login and renders the sidebar/topbar shell.
     `PublicLayout` is a thin marketing wrapper for `Register` and `Faq`.
102. **How does the user "log in"?**
     `auth.jsx`'s `login()` posts to `/api/v1/auth/login`, stores access
     + refresh + user in localStorage, and updates React state.
103. **Why localStorage and not cookies?**
     Because the API is stateless JWT-based; cookies would force CSRF
     handling and reduce flexibility for non-browser clients.
104. **How does the SPA attach the JWT?**
     An axios request interceptor adds `Authorization: Bearer …` from
     localStorage to every call.
105. **What happens on 401?**
     The axios response interceptor calls `/auth/refresh` once,
     retries the original request with the new token, and only logs the
     user out if refresh also fails.
106. **Why is there an `EMPTY_AUTH` fallback in `auth.jsx`?**
     During Vite HMR, the context can transiently be the default value.
     `useAuth()` returning a usable shape prevents destructure-crashes
     and was the actual fix for a spurious 403 on the Living Donors page.
107. **What does the i18n hook return today?**
     `{ lang: "en", setLang: noop, t(key, fallback) }`. The app is
     locked to English; Arabic strings exist for future re-enabling.
108. **Where are translations defined?**
     `src/lib/i18n.en.js` and `i18n.ar.js`.
109. **What's `countdown.js`?**
     `useCountdown(seconds)` — ticks down once per second client-side.
     Server is the source of truth via Celery Beat.
110. **What's `format.js`?**
     Shared date/number formatters so every screen renders dates
     identically.
111. **What's `validate.js`?**
     Shared form validators (email, national ID, etc.).
112. **What's `components/UI.jsx`?**
     The component kit — Button, Card, Field, Input, Modal, Toast,
     Badge, EmptyState. Anything used more than once goes here.
113. **What does `components/Sidebar.jsx` do?**
     Renders the left nav with items filtered by `user.role`.
114. **What does `components/Topbar.jsx` do?**
     Renders the page header with the notifications bell and user menu.
115. **What does `NotificationsBell.jsx` do?**
     Polls `/notifications/unread-count/` every 30s and renders the
     badge + dropdown.
116. **Why poll instead of websocket?**
     The whole backend is sync (WSGI). Polling every 30s on one tiny
     endpoint is cheaper than standing up a websocket layer.
117. **What's `JordanMap.jsx`?**
     A Leaflet wrapper used on the Surveillance page to draw
     governorate polygons and overlay readiness data.
118. **What's `Icons.jsx`?**
     Inline SVG icons — avoids pulling in a heavy icon-font dep.
119. **How is Tailwind configured?**
     `tailwind.config.js` sets `darkMode: "class"`, declares the four
     font families, and maps color utility classes to CSS custom
     properties from `tokens.css`.
120. **Why CSS custom properties for colors?**
     So we have a single source of truth (`tokens.css`) and components
     can't hardcode colors. Adding new color tokens is explicitly
     forbidden by project rule.
121. **Why no light mode?**
     Explicit project requirement — the platform is dark-only.
122. **Why no TypeScript?**
     Explicit project requirement — keep the build trivial and lower the
     bar for clinical contributors.
123. **How are pages organized?**
     By audience: `pages/public/`, `pages/hospital/`, `pages/moh/`,
     `pages/patient/`, `pages/shared/`.
124. **How many screens are there roughly?**
     ~25 pages total (4 public, ~12 hospital, ~4 MoH, 4 patient,
     1 shared).
125. **How is the running-app preview served?**
     Vite at port 5000 → edge proxy at 8081 → public port 80.

### F. Pages — what does each screen do (126–155)

126. **`Landing.jsx`?** Marketing hero + login box.
127. **`Register.jsx`?** Public donor pre-registration form.
128. **`Card.jsx`?** Renders the donor card with QR from a token.
129. **`Faq.jsx`?** Public FAQ.
130. **`Dashboard.jsx` (hospital)?** Role-aware KPIs and quick actions.
131. **`Patients.jsx`?** Searchable list of the hospital's patients.
132. **`NewPatient.jsx`?** Patient-creation form.
133. **`PatientDetail.jsx`?** Full patient view: demographics, history,
     labs, documents, donor status, brain-death entry point.
134. **`Records.jsx`?** Document inbox + AI patient-file trigger.
135. **`OcrImaging.jsx`?** Upload an image and view AI findings.
136. **`Intelligence.jsx`?** Suitability assessments + drug interactions.
137. **`Donors.jsx`?** Donors registered at this hospital.
138. **`NewDonor.jsx`?** Donor registration wizard (deceased / living).
139. **`LivingDonors.jsx`?** Application + workup pipeline.
140. **`BrainDeath.jsx`?** Two-neurologist confirmation checklist.
141. **`Labs.jsx`?** Lab results view (lab techs).
142. **`Coordination.jsx`?** National waiting list + match approval.
143. **`AllocationPanel.jsx`?** The detail panel used by Coordination.
144. **`Surveillance.jsx`?** Map of Jordan + readiness + outbreak alerts.
145. **`Users.jsx`?** MoH-only user provisioning.
146. **Patient `Dashboard.jsx`?** Personal overview.
147. **Patient `Profile.jsx`?** Editable demographics + donor stance.
148. **Patient `Hospitals.jsx`?** Which hospitals have access to me.
149. **Patient `Relatives.jsx`?** Family contacts.
150. **`Settings.jsx`?** Per-user settings (password change, etc.).
151. **Which page would a doctor land on after login?**
     `/app/dashboard`.
152. **Which page would an MoH coordinator land on?**
     `/app/coordination`.
153. **Which page would a patient land on?**
     `/app/patient/dashboard`.
154. **Where does the QR donor card live?**
     `/app/card/:token`.
155. **Where do the matching rankings render?**
     Inside `Coordination.jsx` / `AllocationPanel.jsx`.

### G. Auth, security, scoping (156–175)

156. **Where are tokens stored on the client?**
     `localStorage`: `jump.access`, `jump.refresh`, `jump.user`.
157. **How long are tokens valid?**
     Access 12h, refresh 7d.
158. **What signs the tokens?**
     `DJANGO_JWT_SIGNING_KEY`. In dev a fallback is used; in prod the
     env var is mandatory.
159. **What's the login rate limit?**
     5 per minute per IP.
160. **What's the refresh rate limit?**
     10 per minute per IP.
161. **What's the portal registration rate limit?**
     5 per hour per IP.
162. **How is brute-force on the password defended?**
     Login throttle + bcrypt password hashing via Django's defaults.
163. **How is XSS handled?**
     React escapes by default; we never use `dangerouslySetInnerHTML`.
164. **How is CSRF handled for the API?**
     Not applicable — JWT in Authorization header, not cookies. (CSRF
     middleware is still installed because Django admin uses sessions.)
165. **What's CORS configuration?**
     Closed by default. Open in DEBUG, allow-listed in prod via
     `DJANGO_CORS_ALLOWED_ORIGINS`.
166. **How is file-upload abuse prevented?**
     10 MB cap rejects oversized payloads before any view runs.
167. **How are MoH-only endpoints protected?**
     `permission_classes = [IsAuthenticated, IsMoh]`.
168. **How is hospital scoping enforced?**
     Inside `get_queryset()` of every hospital-scoped view.
169. **What about patient self-scoping?**
     Patient endpoints filter by `request.user` (the patient).
170. **Who can register new users?**
     Only MoH (`auth/register/` requires `IsMoh`).
171. **What happens if a hospital staffer has no `hospital_id` set?**
     They get empty querysets — they cannot see other hospitals'
     patients by accident.
172. **What's the audit trail?**
     `AuditEntry` rows written by `apps.common.audit.record()` on every
     state-changing view.
173. **Are passwords ever logged?**
     No — serializers mark password fields `write_only`.
174. **Can a doctor see another hospital's patients?**
     No. Cross-hospital views are MoH-only.
175. **Can a patient see their own records?**
     Yes, only their own — via the patient endpoints under
     `/api/v1/patients/my/...`.

### H. Async, Celery, and notifications (176–195)

176. **Why Celery and not threads?**
     Threads share the request lifecycle and would block worker
     processes. Celery moves work to a separate pool.
177. **What is "Beat"?**
     The scheduler. It enqueues periodic tasks at fixed intervals.
178. **What's the only scheduled task today?**
     `apps.coordination.tasks.tick_cold_ischemia` every 60 seconds.
179. **Why decrement by 60 every minute and not 1 every second?**
     Less DB pressure. The frontend tweens the visual countdown
     per-second client-side via `useCountdown`.
180. **What happens to a match when its timer hits 0?**
     The same tick marks it as `expired`.
181. **How are 50% / 20% warnings deduped?**
     The tick checks `NotificationLog` for an existing row with the same
     `(case_id, case_type, trigger_event)` before sending.
182. **Why are notifications fired *outside* the DB transaction?**
     So a notify failure can't roll back the timer decrement.
183. **What does `notify.send()` do?**
     Resolves the audience, writes a `NotificationLog` row, and (in a
     real deployment) would call the email/SMS providers.
184. **What are the audience helpers in `notify.py`?**
     `doctors_at`, `all_moh`, `role_at`, `send_to_many`.
185. **How does the bell get the count?**
     Polls `/api/v1/notifications/unread-count/` every 30s.
186. **What was the recent serializer change to `JumpTokenObtainPairSerializer`?**
     Added abstract `create`/`update` stubs that raise
     `NotImplementedError`. Pylint required them; login doesn't use them
     (it uses `validate()`).
187. **What was the change to `vision_ai.py`?**
     Added `raise X from e` / `raise X from None` everywhere — proper
     exception chaining for readable tracebacks.
188. **Why use `from None`?**
     To intentionally hide a noisy internal exception when re-raising as
     a cleaner one.
189. **What's the `eslint-disable-next-line react-hooks/exhaustive-deps`
     for?**
     Marks a useEffect whose dependency on `t` is intentional — we do
     not want to re-fetch when the locale changes.
190. **Why is `react-hooks/set-state-in-effect` disabled globally?**
     It's an opinionated, not-recommended rule. The fetch + setLoading
     pattern is used throughout and rewriting would be pure churn.
191. **What does the cold-ischemia "warning_50pct" notification mean
     clinically?**
     The match's organ has burned half its viability window — it's a
     soft alert to start preparing logistics.
192. **And "warning_20pct"?**
     Hard alert — viability is running out; decisions must be made.
193. **How is a new notification trigger added?**
     Add a `trigger_event` string, choose recipients via the helpers in
     `notify.py`, call `notify.send()` from the relevant view/task.
194. **How would we move notifications to real-time push?**
     Add channels (Django Channels) + WebSocket fan-out, or use a
     service worker + Web Push API. Not done today because polling is
     enough at this scale.
195. **What happens if Redis goes down?**
     Celery cannot enqueue or run jobs; the cache misses fall through to
     Postgres; sessions stay alive because of `cached_db`. The web app
     keeps serving reads.

### I. Operational and "why" questions (196–215)

196. **Why nine Django apps instead of one?**
     Each is a self-contained feature with its own models. Smaller
     surfaces = easier reviews and easier scaling teams.
197. **Why a custom user model?**
     Email login + role + hospital FK can't be expressed cleanly with
     Django's default user.
198. **Why JWT instead of session cookies?**
     Stateless, friendly to non-browser clients (Postman, mobile in the
     future), no CSRF surface in the API.
199. **Why PostgreSQL specifically?**
     ACID, JSON columns, pgvector. We rely on all three.
200. **Why Redis specifically?**
     One process gives us cache, sessions, and Celery broker — fewer
     moving parts.
201. **Why React and not Vue or Svelte?**
     React is the dominant SPA library — biggest hiring pool and best
     ecosystem (react-leaflet, recharts, react-router).
202. **Why Tailwind and not CSS Modules / styled-components?**
     Utility-first lets us iterate fast and keep a strict token system.
     Token-bound utilities prevent ad-hoc color creep.
203. **Why Vite and not Next.js?**
     We don't need SSR. The app is an SPA behind a JWT-authed API. Vite
     is faster and simpler.
204. **Why Leaflet and not Google Maps?**
     Licensing-free, offline-friendly tiles, mature React wrapper.
205. **Why Recharts and not D3?**
     Recharts is React-native; D3 would force us to manage DOM directly.
206. **Why no GraphQL?**
     Every screen has a known REST endpoint; GraphQL adds tooling cost
     without obvious benefit at this scale.
207. **Why no Docker locally?**
     Replit gives us declared workflows and Nix packages. Adding Docker
     would duplicate that.
208. **Why no nginx in dev?**
     The 53-line Node edge proxy does the one job we need.
209. **What's our test strategy?**
     Hand testing via Postman + the SPA today. Adding pytest + Vitest is
     a follow-up.
210. **What's our deployment target?**
     Replit autoscale (declared in `.replit`). Equivalent to any
     container platform.
211. **How would we move to AWS/GCP?**
     Same image. Postgres → RDS, Redis → ElastiCache, the worker/beat
     as long-running services, the API + SPA behind a load balancer.
212. **How is HTTPS handled?**
     Terminated at the hosting platform's load balancer.
213. **How are secrets managed?**
     Environment variables (Replit Secrets in dev). `.env.example`
     documents the names.
214. **What's the disaster recovery story?**
     Postgres has automated backups (managed by hosting); media files
     would live in S3 in prod; Celery jobs are idempotent (the cold
     ischemia tick can run twice with no harm).
215. **What's on the roadmap?**
     Real-time push, more organs once policy supports them, Arabic
     re-enabling, automated tests, multi-region read replicas.

---

## 10. Things that always confuse newcomers

- **"What's all this stuff in `node_modules/`?"**
  It is npm's cache. You did not write it; you do not edit it; it is not in
  git. Delete it any time — `npm install` rebuilds it.

- **"What are those `.cpython-311.pyc` files?"**
  Python's bytecode cache. Same idea — auto-generated, not edited, not in
  git, safe to delete.

- **"Why is there both `requirements.txt` at the root and inside
  `jump/backend/`?"**
  Tools that run `cd jump/backend && pip install -r requirements.txt` need
  it locally; tools that run at the repo root prefer the top-level copy.
  Same content.

- **"Why is `.replit` a config file and not a script?"**
  Because Replit's platform reads it. It declares workflows and ports
  declaratively so you don't have to run `nohup …` for every process.

- **"Why so many migrations?"**
  Every schema change in development becomes a migration file forever. The
  count is a healthy sign of an evolving model.

- **"Why is there a Django admin?"**
  Free, secure CRUD UI for our models — useful for support staff and
  occasional manual edits. We don't ship it as the main UI; the React SPA is
  the user-facing product.

- **"Why are there both `apps/coordination/services/` and
  `apps/coordination/tasks.py`?"**
  `services/` is pure business logic (no DB, no HTTP); `tasks.py` is the
  Celery wrapper around it. Splitting them lets us test the logic without
  spinning up a broker.

- **"Why is the API at `/api/v1/...`?"**
  Version prefix in the URL is the most operationally simple way to release
  v2 alongside v1 in the future without breaking clients.

- **"Why do I have to seed before I can log in?"**
  The DB is empty after `migrate`. Users only exist after `seed_round2_demo`
  runs. The README warns about this.

- **"Why is Arabic in the codebase if the app is English-only right now?"**
  We built the i18n plumbing so Arabic can come back later without rewriting
  components. The strings file (`i18n.ar.js`) is intentionally retained.

---

*End of guide. ~6,000 lines of reading. You're now able to defend every file
in this project.*
