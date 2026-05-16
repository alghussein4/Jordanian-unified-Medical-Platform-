# JUMP — Jordanian Unified Medical Platform

## Overview

JUMP is a national organ transplant coordination platform for Jordan. It connects hospital staff (Doctors and Lab Technicians), Ministry of Health (MoH) coordinators, and the general public through three distinct interfaces:

1. **Public Donor Portal** — Citizens can register as organ donors in minutes, receive a QR-coded donor card, and browse FAQs.
2. **Hospital Staff Workspace** — Doctors and Lab Techs manage patients, upload and digitize medical records (OCR pipeline), and initiate organ coordination workflows.
3. **MoH Oversight Console** — Ministry of Health coordinators approve matches, monitor national surveillance data, manage user accounts, and access analytics.

The platform handles the full transplant lifecycle: donor registration → medical record digitization → organ viability assessment → recipient matching → cold-ischemia countdown → match approval.

---

## User Preferences

Preferred communication style: Simple, everyday language.
- **Strict no-branding policy:** absolutely no platform/vendor brand names anywhere — not in code, comments, commit messages, or file/directory names. Host-platform config files stay gitignored, never committed.

---

## System Architecture

### Backend (Django + DRF)

- **Framework:** Python 3.11, Django 5.x, Django REST Framework
- **Entry point:** `jump/backend/manage.py`, settings in `jump/backend/jump/settings.py`
- **URL routing:** `jump/backend/jump/urls.py` — all API routes live under `/api/v1/`
- **App structure:** Eight Django apps, each self-contained with models, serializers, views, and URLs:
  - `apps.accounts` — User model (custom AbstractBaseUser), Hospital model, JWT auth
  - `apps.patients` — Patient records, medical history entries
  - `apps.records` — Document uploads, OCR pipeline (mocked), organ viability assessments
  - `apps.coordination` — Donors, waiting list, matches, family consent packages, readiness scores
  - `apps.intelligence` — AI assessment stubs (suitability, recipient risk, drug interactions)
  - `apps.surveillance` — MoH-only national data: hospital readiness, organ utilization, mortality, outbreaks, governorates
  - `apps.portal` — Public donor registration, QR donor cards, FAQ
  - `apps.common` — Shared permissions, audit logging model

### Authentication & Authorization

- **JWT via `djangorestframework-simplejwt`** — access + refresh token pair
- **Custom token serializer** (`JumpTokenObtainPairSerializer`) embeds `role` and `full_name` in the JWT payload
- **Role system:** `DOCTOR`, `LAB_TECH`, `MOH`, `PATIENT`
- **Permission classes** in `apps.common.permissions`:
  - `IsMoh` — MoH-only actions (match approval, surveillance, user management)
  - `IsHospitalStaff` — DOCTOR or LAB_TECH
  - `IsDoctor` — Doctor only
  - `RoleRequired` — generic view-level role check
- **Public endpoints:** `/api/v1/portal/*`, `/api/v1/auth/login`, `/api/v1/auth/refresh`, `/api/v1/hospitals`
- **Hospital scoping:** Hospital staff can only see patients belonging to their own hospital; MoH sees all
- **Rate limiting:** Login and token refresh endpoints use `ScopedRateThrottle`; portal registration uses `AnonRateThrottle`

### Database

- **PostgreSQL 15** — required from day one, no SQLite fallback
- **Connection:** `DATABASE_URL` environment variable (falls back to `PG*` vars)
- **ORM:** Django ORM with full migrations in each app's `migrations/` folder
- **Key tables:** Hospital, User, Patient, MedicalHistoryEntry, Document, ExtractedField, ImagingFinding, OrganViabilityAssessment, Donor, WaitingListEntry, Match, FamilyConsentPackage, TransplantReadinessScore, DonorRegistration, PortalFAQ, AuditEntry, Governorate, HospitalReadinessSnapshot, OrganUtilizationStat, WaitingListMortality, OutbreakAlert
- **Note:** There is also a `lib/db` package using Drizzle ORM (TypeScript/Node.js) with PostgreSQL dialect — currently has an empty schema and is not connected to the Django backend. It is scaffolding for potential future TypeScript-based services.

### Async Tasks

- **Celery 5** with Redis as broker and result backend
- **Beat scheduler** fires `tick_cold_ischemia` every minute — decrements `time_remaining_seconds` on active matches and marks expired ones
- **REDIS_URL** environment variable (defaults to `redis://127.0.0.1:6379/0`)

### Frontend (React + Vite)

- **Framework:** React 18, plain JavaScript (TypeScript is explicitly forbidden for the frontend)
- **Bundler:** Vite, dev server on port 5000
- **Routing:** React Router v6
- **Styling:** Tailwind CSS v3 with custom OKLCH design tokens (`jump/frontend/src/tokens.css`), `@tailwindcss/forms` plugin only
- **No component libraries** — all components hand-built against design tokens
- **HTTP client:** Axios with JWT interceptors (auto-refresh on 401) in `jump/frontend/src/lib/api.js`
- **Charts:** Recharts
- **Maps:** Leaflet + react-leaflet (Jordan governorate map)
- **QR codes:** `qrcode.react`
- **i18n:** Custom English/Arabic string maps (`src/lib/i18n.en.js`, `src/lib/i18n.ar.js`) — no i18n library
- **API proxy:** Vite proxies `/api` to `http://127.0.0.1:8000` in development — no CORS issues in dev
- **Fonts:** Plus Jakarta Sans (body), Outfit (display/headings), JetBrains Mono (numbers/code), IBM Plex Sans Arabic + Noto Naskh Arabic (Arabic)

### Edge Proxy

- `jump/edge-proxy.mjs` — small Node.js proxy (optional) for hosting environments that expose traffic on a different port than the dev server

### TypeScript Workspace (Tooling Layer)

- Monorepo managed with `pnpm` workspaces
- `lib/api-spec` — OpenAPI spec + Orval codegen config (generates `lib/api-client-react` and `lib/api-zod`)
- `lib/api-client-react` — Generated React Query hooks (TypeScript) — currently only a health-check endpoint stub
- `lib/api-zod` — Generated Zod validation schemas (TypeScript)
- `lib/db` — Drizzle ORM setup targeting PostgreSQL (empty schema, placeholder)
- `scripts/` — Internal dev scripts (TypeScript, tsx)
- These TypeScript libs are tooling/scaffolding and not consumed by the React frontend (which is plain JS)

### Routing Logic

- `/` → Doctor Dashboard (authenticated hospital user), MoH Coordination screen (authenticated MoH user), or Login page (unauthenticated)
- `/portal/*` — public donor registration flow, donor card lookup, FAQ
- `/api/v1/admin/` — Django admin interface

### Audit Trail

- Every sensitive action (donor creation, match approval, portal registration, user management) writes an `AuditEntry` record via `apps.common.audit.record()` — best-effort, never raises

### Security Defaults

- `DJANGO_DEBUG` defaults to `false` — production-secure by default
- `DJANGO_SECRET_KEY` and `DJANGO_JWT_SIGNING_KEY` are required in production; the app raises `RuntimeError` at startup if absent when not in debug mode
- `ALLOWED_HOSTS`, `CSRF_TRUSTED_ORIGINS`, `CORS_ALLOWED_ORIGINS` all configurable via environment variables

### OCR / AI (Stubbed for Round 1)

- Document upload triggers a mock OCR pipeline that returns canned `extracted_fields` and `imaging_findings`
- Organ viability assessment (`MOCK_VIABILITY`) returns fixed verdicts per organ
- Intelligence endpoints (`/api/v1/intelligence/`) return hardcoded suitability scores, recipient risk, and drug interaction data with a 1-second artificial delay
- Real integrations (Google Cloud Vision for OCR, GPT-4 Vision for imaging) are planned for round 2

---

## External Dependencies

### Required Services

| Service | Purpose | Config |
|---|---|---|
| PostgreSQL 15 | Primary data store | `DATABASE_URL` env var |
| Redis 7 | Celery broker + result backend | `REDIS_URL` env var |

### Python Packages (Key)

| Package | Purpose |
|---|---|
| `Django 5.1` | Web framework |
| `djangorestframework 3.15` | REST API layer |
| `djangorestframework-simplejwt 5.5` | JWT authentication |
| `django-cors-headers 4.6` | CORS control |
| `psycopg2-binary 2.9` | PostgreSQL adapter |
| `celery 5.4` | Task queue |
| `redis 5.2` | Redis client |
| `qrcode 8.0` + `Pillow 12.2` | QR code generation for donor cards |
| `python-dotenv 1.2` | Environment variable loading |

### Node / Frontend Packages (Key)

| Package | Purpose |
|---|---|
| `react 18` + `react-dom` | UI framework |
| `react-router-dom 6` | Client-side routing |
| `vite 6` + `@vitejs/plugin-react` | Dev server + build |
| `tailwindcss 3` + `@tailwindcss/forms` | Styling |
| `axios 1.7` | HTTP client with JWT interceptors |
| `recharts 2.13` | Dashboard charts |
| `leaflet 1.9` + `react-leaflet 4.2` | Jordan governorate map |
| `qrcode.react 4` | Donor card QR rendering |

### TypeScript Tooling

| Package | Purpose |
|---|---|
| `drizzle-orm` + `drizzle-kit` | ORM for `lib/db` (placeholder schema) |
| `@tanstack/react-query` | Used by generated API client hooks |
| `zod` | Schema validation in generated code |
| `orval` | OpenAPI → TypeScript codegen |

### Planned Future Integrations (Not Yet Implemented)

- **Google Cloud Vision** — Real OCR for medical document digitization
- **GPT-4 Vision** — Medical imaging analysis and organ viability assessment
- Email sending is wired up (`django.core.mail.send_mail`) for donor verification and family notification emails — no email provider configured yet

### Running the Full Stack

Six processes must run simultaneously:
1. Redis: `redis-server --port 6379 ...`
2. Django API (port 8000): `cd jump/backend && python manage.py runserver 0.0.0.0:8000`
3. Celery worker: `cd jump/backend && celery -A jump worker -l info`
4. Celery beat: `cd jump/backend && celery -A jump beat -l info`
5. Vite frontend (port 5000): `cd jump/frontend && npm run dev`
6. Edge proxy (port 8081, optional): `node jump/edge-proxy.mjs`

Open `http://localhost:5000` — Vite proxies all `/api` calls to Django.