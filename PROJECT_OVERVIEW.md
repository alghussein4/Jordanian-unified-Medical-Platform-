# JUMP — Jordanian Unified Medical Platform

## Overview

JUMP is a national organ transplant coordination platform for Jordan. It connects hospital staff (Doctors and Lab Technicians), Ministry of Health (MoH) coordinators, and the general public through three distinct interfaces:

1. **Public Donor Portal** — Citizens register as organ donors, receive a QR-coded donor card, and browse FAQs
2. **Hospital Staff Workspace** — Doctors and Lab Techs manage patients, upload/digitize medical records via an OCR pipeline, and initiate organ coordination workflows
3. **MoH Oversight Console** — Ministry of Health coordinators approve matches, monitor national surveillance data, manage user accounts, and access analytics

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
- **Async tasks:** Celery 5 with Redis as broker; beat scheduler fires `tick_cold_ischemia` every minute to decrement cold-ischemia countdowns on active matches

**Eight Django apps, each self-contained with models, serializers, views, and URLs:**

| App | Purpose |
|---|---|
| `apps.accounts` | Custom `AbstractBaseUser`, `Hospital` model, JWT auth, MoH user provisioning |
| `apps.patients` | Patient records and medical history entries; hospital-scoped access |
| `apps.records` | Document uploads, mock OCR pipeline, organ viability assessments, vision AI integration |
| `apps.coordination` | Donors, waiting list, matches, family consent packages, readiness scores, cold-ischemia ticker |
| `apps.intelligence` | AI assessment stubs — organ suitability, recipient risk, drug interactions |
| `apps.surveillance` | MoH-only national data: hospital readiness snapshots, organ utilization stats, mortality, outbreak alerts, governorates |
| `apps.portal` | Public donor registration, QR donor cards, FAQ, national stats endpoint |
| `apps.notifications` | In-app `NotificationLog` with 14 trigger events; bell endpoints (`GET /notifications/`, `GET /notifications/unread-count/`, `POST /notifications/{id}/read/`); `notify.send(...)` never raises |
| `apps.common` | Shared permission classes, audit logging model |

### Round-2 additions (May 2026)

- `seed_hospitals` mgmt command upserts the 12 verified Jordanian transplant hospitals (hospital model gained `city`, `sector`, `organs_authorized`, `heart_program_active`, `needs_verification`).
- `MohHospitalAssignment` lets one MoH coordinator oversee multiple hospitals.
- `BrainDeathConfirmation` (two-neurologist + apnea + declaration time) + `LivingDonorApplication` + `LivingDonorWorkup` with `LIVING_DONOR_STATUS` lifecycle. Patient gained `donor_status`, `is_pre_registered_donor`, `pre_registration_qr_token`, plus `pre_registered_donor_alert` on the detail response.
- `POST /api/v1/records/patient-file/generate/` — multipart upload that runs the `generate_patient_file` Celery task; persists demographics/diagnoses/meds/labs/imaging/surgeries/alerts and returns structured JSON.
- `POST /api/v1/auth/register/` — MoH-only convenience alias for creating staff accounts.
- New frontend screens: Patient Detail tabs (Overview/Labs/Imaging/Documents/Diagnoses/Donor Status) with AI patient-file button, NewDonor pathway selector + 5-step Living-donor wizard, BrainDeath checklist (`/app/brain-death/:patientId`), MoH Coordination "Living Donors" tab with Approve/Reject, topbar notification bell, role-aware Users form for the 5 hospital-staff roles.
- Run `python manage.py seed_round2_demo` after `seed_hospitals` to provision nurse/coordinator/radiologist demo users, the MoH multi-hospital assignment, sample living-donor applications, an in-progress brain-death record, and five sample notifications.

### Authentication & Authorization

- **JWT via `djangorestframework-simplejwt`** — access + refresh token pair
- **Custom token serializer** (`JumpTokenObtainPairSerializer`) embeds `role` and `full_name` in the JWT payload, plus full user object in the login response
- **Role system (7 roles):** `DOCTOR`, `LAB_TECH`, `NURSE`, `RADIOLOGIST`, `HOSPITAL_COORDINATOR`, `MOH`, `PATIENT`. The first five are grouped under `HOSPITAL_STAFF_ROLES` and require a `hospital` FK.
- **Permission classes** in `apps.common.permissions`:
  - `IsMoh` — MoH-only actions (match approval, surveillance, user management)
  - `IsHospitalStaff` — DOCTOR or LAB_TECH
  - `IsDoctor` — Doctor only
  - `RoleRequired` — generic view-level role check
- **Public endpoints:** `/api/v1/portal/*`, `/api/v1/auth/login`, `/api/v1/auth/refresh`, `/api/v1/hospitals`
- **Hospital scoping:** Hospital staff can only see patients belonging to their own hospital; MoH sees all
- **Rate limiting:** Login and token refresh use `ScopedRateThrottle`; portal registration uses `AnonRateThrottle`

### Frontend (React + Vite)

- **Framework:** React 18 with plain JavaScript (no TypeScript), Vite, Tailwind CSS 3
- **Entry point:** `jump/frontend/src/main.jsx`, HTML root at `jump/frontend/index.html`
- **Routing:** React Router v6 — `/` routes based on auth state and role (Doctor Dashboard, MoH Console, or Login)
- **API communication:** Axios instance in `jump/frontend/src/lib/api.js` with JWT interceptors for auto-refresh on 401
- **Design system:** OKLCH CSS custom properties in `tokens.css` — dark theme default, light theme available via `html.light` class. Colors map to Tailwind via `tailwind.config.js` (`bg`, `surface`, `elevated`, `border`, `text`, `muted`, `primary`, `accent`, `success`, `warning`, `danger`, `critical`)
- **Typography:** Plus Jakarta Sans (body), Outfit (display/headings), JetBrains Mono (numbers/code), IBM Plex Sans Arabic (Arabic body), Noto Naskh Arabic (Arabic headings)
- **i18n:** English and Arabic strings in `src/lib/i18n.en.js` and `src/lib/i18n.ar.js`
- **Charts:** Recharts for utilization and mortality dashboards
- **Maps:** Leaflet + react-leaflet for Jordan governorate map in Surveillance
- **Countdown:** Client-side countdown hook in `src/lib/countdown.js`; server is source of truth via Celery beat

### Vite Dev Proxy

Vite proxies `/api` → `http://127.0.0.1:8000` in development, eliminating CORS issues. An optional Node edge proxy (`jump/edge-proxy.mjs`) bridges traffic on hosting platforms that expose different ports.

### Database Schema (Key Models)

- **Hospital** — name (EN/AR), governorate, transplant authorization flag, lat/lng
- **User** — email, full_name, role, hospital FK, moh_id; extends AbstractBaseUser
- **Patient** — national_id (unique), name (EN/AR), dob, blood_type, sex, governorate, hospital FK
- **MedicalHistoryEntry** — patient FK, kind (diagnosis/medication/lab_result/radiology/surgery), title, body
- **Document** — patient FK, file upload, kind, OCR status, timestamps
- **ExtractedField** — document FK, field_key, field_value, confidence
- **ImagingFinding** — document FK, title, description, severity, confidence
- **OrganViabilityAssessment** — patient FK, document FK, organ, verdict (suitable/caution/not_suitable), rationale, confidence
- **Donor** — kind (deceased/living/pre_registered), patient FK, status, organs_pledged (JSON), hospital FK
- **WaitingListEntry** — recipient patient FK, organ_needed, urgency, hla_profile, hospital FK
- **Match** — donor FK, recipient FK, organ, status, time_remaining_seconds, match_score
- **DonorRegistration** — national_id (unique), full_name, email, organs_pledged, qr_token (unique), verification_token, coordination_donor FK
- **AuditEntry** — actor_user, action, entity_type, entity_id, before/after JSON, ip

### OCR / Vision AI Pipeline

- Documents are uploaded via `POST /api/v1/records/documents/`
- Text documents (prescriptions, lab reports, radiology) use a mock field-extraction pipeline returning canned `MOCK_FIELDS`
- Imaging documents go through `vision_ai.py` which calls Anthropic Claude with the image bytes; falls back to keyword/hash-based scenario picker if Claude is unavailable
- Organ viability assessments are generated per patient via `POST /api/v1/records/viability/generate`

### Running the Stack

Six processes must run simultaneously:

| Service | Port | Command |
|---|---|---|
| Redis | 6379 | `redis-server --port 6379 --save "" --appendonly no --bind 127.0.0.1` |
| Django API | 8000 | `cd jump/backend && DJANGO_DEBUG=true python manage.py runserver 0.0.0.0:8000` |
| Celery worker | — | `cd jump/backend && celery -A jump worker -l info` |
| Celery beat | — | `cd jump/backend && celery -A jump beat -l info` |
| Vite frontend | 5000 | `cd jump/frontend && npm run dev` |
| Edge proxy (optional) | 8081 | `node jump/edge-proxy.mjs` |

### Environment Variables

| Variable | Purpose |
|---|---|
| `DATABASE_URL` | Postgres connection string; falls back to `PG*` vars |
| `REDIS_URL` | Defaults to `redis://127.0.0.1:6379/0` |
| `DJANGO_DEBUG` | Set `true` in dev; defaults to `false` |
| `DJANGO_SECRET_KEY` | Required in production |
| `DJANGO_JWT_SIGNING_KEY` | Required in production; separate from SECRET_KEY for independent rotation |
| `DJANGO_ALLOWED_HOSTS` | Comma-separated hostnames |
| `DJANGO_CSRF_TRUSTED_ORIGINS` | Comma-separated trusted origins |
| `DJANGO_CORS_ALLOWED_ORIGINS` | Comma-separated CORS origins |

---

## External Dependencies

### Python Packages (Backend)

| Package | Purpose |
|---|---|
| `Django 5.1.x` + `djangorestframework 3.15` | Core web framework and REST API |
| `djangorestframework-simplejwt 5.5` | JWT authentication |
| `django-cors-headers 4.6` | CORS handling |
| `psycopg2-binary 2.9` | PostgreSQL adapter |
| `celery 5.4` + `redis 5.2` | Async task queue and broker |
| `qrcode 8.0` + `Pillow 12.2` | QR code generation for donor cards |
| `python-dotenv 1.2` | Environment variable loading |
| `anthropic 0.97` | Claude vision AI for medical imaging analysis |

### Frontend npm Packages

| Package | Purpose |
|---|---|
| `react 18` + `react-dom` | UI framework |
| `react-router-dom 6` | Client-side routing |
| `axios 1.7` | HTTP client with JWT interceptor |
| `recharts 2.13` | Charts for MoH surveillance dashboards |
| `leaflet 1.9` + `react-leaflet 4.2` | Jordan governorate map |
| `qrcode.react 4.0` | QR code rendering for donor cards |
| `tailwindcss 3.4` + `@tailwindcss/forms` | Utility CSS framework |

### External Services

- **PostgreSQL 15** — primary database (required from day one; no SQLite fallback)
- **Redis 7** — Celery broker and result backend; also used for rate-limiting
- **Anthropic Claude** (vision model) — medical imaging analysis via `ANTHROPIC_API_KEY`; gracefully falls back to mock scenarios when unavailable
- **SMTP** — email for donor registration verification and family notification (Django's `send_mail`; configurable via standard Django email settings)

### API Testing

A Postman collection is committed at `jump/postman/JUMP.postman_collection.json`. Set `base_url`, `email`, `password` collection variables, run Auth → Login first to auto-capture the access token, then all other requests use `Bearer {{access_token}}`.