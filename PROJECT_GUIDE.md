# JUMP — Project Guide

A plain-language tour of every folder and file in the JUMP project, and how the
pieces fit together. Read this top to bottom and you should walk away knowing
what each file does and where to look when you want to change something.

---

## 1. The big picture

JUMP is the **Jordanian Unified Medical Platform** — a website that helps Jordan
coordinate organ transplants. It has **three audiences**:

1. **The public** — citizens who want to register as organ donors.
2. **Hospital staff** — doctors, nurses, lab techs, radiologists, hospital
   coordinators who manage patients and donors.
3. **Ministry of Health (MoH)** — the national overseers who approve transplants
   and watch the country-wide numbers.

The project is split into two halves that talk to each other:

- A **backend** (Python / Django) that stores all data and exposes an API.
- A **frontend** (React / Vite) that draws the website that people see.

Plus a few helper services: PostgreSQL (database), Redis (queue), Celery
(background jobs), and a small Node.js edge proxy.

---

## 2. What's at the very top of the project

```
/
├── jump/             ← all the actual app code lives here
├── scripts/          ← helper scripts run by the Replit platform
├── attached_assets/  ← documents you uploaded (prompts, screenshots)
├── .github/          ← GitHub-related config
├── README.md         ← short project intro
├── PROJECT.md        ← original product spec
├── PROJECT_GUIDE.md  ← this file (the plain-language map)
├── replit.md         ← project README that Replit's tools read
├── requirements.txt  ← Python packages the backend needs
├── pyproject.toml    ← Python project metadata
├── uv.lock           ← exact pinned versions of Python packages
├── .env.example      ← template showing which environment variables exist
├── .gitignore        ← list of files git should ignore
├── .replit           ← Replit platform config (workflows, ports)
├── .replitignore     ← Replit-specific ignore list
├── replit.nix        ← Nix system packages (Python, Node, Redis…)
└── skills-lock.json  ← lock file for Replit's agent skills
```

The two files you'll edit by hand the most are inside `jump/`. Everything else
is configuration or documentation.

---

## 3. The `jump/` folder

```
jump/
├── backend/             ← Django + DRF API (Python)
├── frontend/            ← React + Vite website (JavaScript)
├── edge-proxy.mjs       ← tiny Node proxy for hosted environments
├── OCR_INTEGRATION.md   ← notes on the document-scanning pipeline
└── postmanREADME.md     ← how to use the Postman API tests
```

`edge-proxy.mjs` is a small Node script that bridges traffic when the hosting
environment exposes only one port. In normal development it just sits there
quietly forwarding requests.

---

## 4. The backend (Python / Django)

### 4.1 Layout

```
jump/backend/
├── manage.py            ← Django's command-line tool
├── Procfile             ← tells some hosts how to start the app
├── requirements.txt     ← (mirror of root requirements.txt)
├── celerybeat-schedule  ← runtime file Celery writes; ignore it
├── staticfiles/         ← collected CSS/JS for production; auto-generated
├── jumpmedia/           ← uploaded files (donor docs, scans) live here
├── seed/                ← reserved folder for seed data; currently empty
├── jump/                ← the Django *project* (settings, URL map)
└── apps/                ← the Django *apps* (one per feature area)
```

### 4.2 The Django project — `jump/backend/jump/`

Think of this folder as the "switchboard" — it doesn't store features, it just
wires everything together.

| File | Plain-language purpose |
|---|---|
| `settings.py` | The master settings: which database, which apps, JWT setup, CORS, Celery, etc. |
| `urls.py` | Maps every web URL to the code that handles it (e.g. `/api/v1/patients/` → patients app). |
| `celery.py` | Configures Celery, the background-job runner. |
| `asgi.py` / `wsgi.py` | Web-server entry points. Production servers load one of these. |
| `__init__.py` | Marks the folder as a Python package. Hooks Celery into Django on startup. |

### 4.3 The Django apps — `jump/backend/apps/`

Each "app" is a self-contained mini-module focused on one part of the product.
They almost all follow the same recipe:

- `models.py` — the database tables.
- `serializers.py` — converts those tables to/from JSON for the API.
- `views.py` — the API endpoints (one function per URL).
- `urls.py` — the local URL map for the app.
- `admin.py` — optional Django admin page setup.
- `apps.py` — Django boilerplate (don't usually touch).
- `migrations/` — auto-generated database "change history". Each numbered file
  describes one schema change.
- `__init__.py` — marks the folder as a Python package.

Here is what each app *does*:

| App | What it owns |
|---|---|
| **accounts** | User accounts, login (JWT), the `Hospital` model, MoH user provisioning. Has `admin_views.py` / `admin_serializers.py` for the MoH-only user-management endpoints. The `management/` folder has two seed commands (see below). |
| **common** | Shared building blocks used by every other app: permission classes (`permissions.py`), audit-log model (`audit.py`), donor-status constants (`donor_status.py`). |
| **patients** | The `Patient` record and its medical-history entries (diagnoses, meds, labs, surgeries). |
| **records** | Document uploads, the mock OCR pipeline, organ-viability assessments, and the `vision_ai.py` helper that calls Anthropic Claude for medical-image analysis. `tasks.py` runs heavy work (e.g. patient-file generation) in the background through Celery. |
| **coordination** | The transplant flow itself: deceased and living donors, waiting list, matches, brain-death confirmations, family consent, and the cold-ischemia countdown. `tasks.py` ticks down active matches every minute. |
| **intelligence** | "AI" assessments — organ suitability, recipient risk, drug-interaction checking via the public OpenFDA service. |
| **surveillance** | Country-wide stats only the MoH can see: hospital readiness, organ utilization, mortality, outbreak alerts, governorates list. |
| **portal** | The public-facing endpoints: donor registration, QR donor cards, FAQ, national stats. |
| **notifications** | An in-app inbox: a `NotificationLog` table, the bell endpoints, and `notify.py` — a tiny helper that any other app can call to drop a message in a user's inbox without crashing if something goes wrong. |

#### Special files that don't follow the standard recipe

- `apps/accounts/management/commands/seed_hospitals.py` — populates the 12
  Jordanian transplant hospitals. Run with
  `python manage.py seed_hospitals`.
- `apps/accounts/management/commands/seed_round2_demo.py` — creates demo users,
  sample applications, and notifications so the app isn't empty.
- `apps/records/vision_ai.py` — calls Anthropic Claude with an image and
  returns parsed findings; falls back to canned scenarios if Claude isn't
  available.
- `apps/notifications/notify.py` — a "fire and forget" helper that sends an
  in-app notification and silently swallows failures so the calling code never
  breaks.
- `apps/common/permissions.py` — reusable role-based access classes
  (`IsMoh`, `IsDoctor`, `IsHospitalStaff`, `RoleRequired`).
- `apps/common/audit.py` — model for the audit log (who changed what, when).
- `apps/common/donor_status.py` — the list of legal living-donor statuses.

### 4.4 How a request flows through the backend

1. The browser sends `POST /api/v1/coordination/living-donors/`.
2. `jump/urls.py` matches the prefix and forwards to
   `apps/coordination/urls.py`.
3. `coordination/urls.py` matches the rest of the URL and routes to a view in
   `coordination/views.py`.
4. The view checks permissions (using helpers from `apps/common/permissions.py`),
   validates the JSON using a serializer in `coordination/serializers.py`, and
   reads/writes the database using models in `coordination/models.py`.
5. If the view needs to do heavy work (e.g. send an email or run OCR), it
   schedules a Celery task from `coordination/tasks.py`.
6. The serializer turns the result back into JSON and the view returns it.

---

## 5. The frontend (React / Vite)

### 5.1 Layout

```
jump/frontend/
├── package.json            ← npm scripts and dependencies
├── package-lock.json       ← exact pinned versions
├── vite.config.js          ← Vite dev-server settings + the /api proxy
├── tailwind.config.js      ← Tailwind theme (colors, fonts, etc.)
├── postcss.config.js       ← PostCSS plugin list
├── index.html              ← single HTML page that loads React
├── dist/                   ← production build output (auto-generated)
├── node_modules/           ← installed dependencies (auto-generated)
└── src/                    ← all the React source code
    ├── main.jsx            ← entry point — mounts <App /> into index.html
    ├── App.jsx             ← top-level routing (URL → page)
    ├── index.css           ← global Tailwind layer + small overrides
    ├── tokens.css          ← OKLCH color and font CSS variables (the theme)
    ├── components/         ← reusable building blocks (sidebar, topbar, icons, …)
    ├── layouts/            ← page shells (auth-protected app shell, public shell)
    ├── lib/                ← non-UI helpers (api client, auth, i18n, formatting)
    └── pages/              ← one file per screen, grouped by audience
```

### 5.2 `src/lib/` — the helpers (no UI)

| File | What it does |
|---|---|
| `api.js` | A single Axios instance that talks to the backend. Adds the JWT to every request and auto-refreshes it when the server returns 401. |
| `auth.jsx` | React context that stores the logged-in user, login/logout functions, and a `useAuth()` hook. |
| `i18n.jsx` | A minimal translation system. Locked to English; exposes `useT()` returning a `t(key)` function. |
| `i18n.en.js` | English translation strings. |
| `i18n.ar.js` | Arabic translation strings. Kept on disk for future use; not loaded today. |
| `format.js` | Formatters for dates, numbers, blood types, etc. |
| `validate.js` | Small input validators (e.g. national ID, English name). |
| `countdown.js` | A React hook that ticks down the cold-ischemia clock on the screen between server updates. |

### 5.3 `src/components/` — reusable UI blocks

| File | What it draws |
|---|---|
| `UI.jsx` | A small kit of base components (Button, Card, Badge, Modal, Input, etc.) used across the app. |
| `Icons.jsx` | A library of inline SVG icons exported as React components. |
| `Sidebar.jsx` | The left navigation. The list changes depending on the user's role. |
| `Topbar.jsx` | The top bar with the user's name and the notification bell. |
| `NotificationsBell.jsx` | The bell dropdown in the topbar — fetches unread notifications. |
| `JordanMap.jsx` | A Leaflet map of Jordan's governorates used by the MoH surveillance page. |

### 5.4 `src/layouts/` — page shells

| File | What it does |
|---|---|
| `AppLayout.jsx` | The shell for logged-in pages: sidebar + topbar + outlet for the current page. Redirects to login if not authenticated. |
| `PublicLayout.jsx` | The shell for public pages (Register, FAQ): a small public header without auth. |

### 5.5 `src/pages/` — the actual screens

Pages are grouped by audience.

#### `pages/public/` — visible to anyone

| File | Page |
|---|---|
| `Landing.jsx` | The home/login page (lives at `/login`). |
| `Register.jsx` | The public donor-registration form. |
| `Faq.jsx` | A static FAQ. |
| `Card.jsx` | The QR donor card a registrant can show on their phone. |

#### `pages/hospital/` — for hospital staff

| File | Page |
|---|---|
| `Dashboard.jsx` | The doctor/nurse home screen with quick stats. |
| `Patients.jsx` | List of recipients at the user's hospital. |
| `NewPatient.jsx` | Form to add a new patient. |
| `PatientDetail.jsx` | Tabbed patient view: Overview, Labs, Imaging, Documents, Diagnoses, Donor Status. |
| `Records.jsx` | Upload and review medical documents (OCR pipeline). |
| `OcrImaging.jsx` | Imaging-specific OCR/Vision view. |
| `Intelligence.jsx` | "AI" assistant page (organ suitability, drug interactions). |
| `Donors.jsx` | List of donors and matches. |
| `NewDonor.jsx` | The new-donor flow: pathway picker + 5-step Living-Donor wizard + deceased flow. |
| `LivingDonors.jsx` | A simpler list-and-register page for living-donor profiles. |
| `BrainDeath.jsx` | Two-neurologist brain-death confirmation checklist (`/app/brain-death/:patientId`). |
| `Labs.jsx` | The hospital-capacity / labs page. |

#### `pages/moh/` — Ministry of Health only

| File | Page |
|---|---|
| `Coordination.jsx` | Match approval and living-donor approval lists. |
| `Surveillance.jsx` | National dashboard with charts and the Jordan map. |
| `Users.jsx` | Manage user accounts (create, role assignment). Auto-suggests `@jump.jo` emails. |

#### `pages/shared/` — visible to multiple roles

| File | Page |
|---|---|
| `Settings.jsx` | Account settings (password change, etc.). |

### 5.6 How a click flows through the frontend

1. The user clicks a link, e.g. "Patients".
2. React Router (configured in `App.jsx`) matches the URL `/app/patients` and
   renders `pages/hospital/Patients.jsx` inside `AppLayout.jsx`.
3. The page calls `api.get("/patients/")` from `lib/api.js`.
4. The Axios instance attaches the JWT, sends the request through Vite's
   `/api` proxy to the Django backend.
5. The backend returns JSON; the page stores it in React state and renders it.
6. Tailwind classes style everything; theme colors come from `tokens.css`.

---

## 6. Helper services and the rest of the project

### 6.1 `scripts/`

| File | Purpose |
|---|---|
| `post-merge.sh` | Auto-runs after a Replit task is merged. Applies Django migrations and re-installs frontend dependencies so the merged code keeps working. |

### 6.2 `attached_assets/`

Documents and screenshots you have shared with the project. Anything in here is
ignored by git (see `.gitignore`) so it stays local.

### 6.3 `.github/`

GitHub workflow definitions (CI). Not required to run the app.

### 6.4 The root config files

| File | What it controls |
|---|---|
| `requirements.txt` / `pyproject.toml` / `uv.lock` | Which Python packages the backend installs and at which exact versions. |
| `replit.nix` | System-level packages (Python, Node, Redis) the Replit container provides. |
| `.replit` | The Replit workflows: which command to run for Django, Vite, Celery, Redis, the edge proxy. Also which port to expose. |
| `.replitignore` | Files Replit's tooling should skip. |
| `.env.example` | Template listing every environment variable the app understands (database URL, secret keys, AI keys, etc.). |
| `.gitignore` | Files git should never track (build output, secrets, attached assets). |
| `README.md` | Quick "what is this" intro. |
| `PROJECT.md` | Original product spec / brief. |
| `replit.md` | High-level technical readme that Replit's tooling reads. |
| `skills-lock.json` | Internal lock file used by Replit's agent system. |

---

## 7. How everything is wired together

A simple request — "show me my patients" — touches almost every layer. Tracing
that single click is the easiest way to understand the whole stack:

```
Browser
  │ click "Patients"
  ▼
React Router (App.jsx)
  │ render <Patients />
  ▼
pages/hospital/Patients.jsx
  │ api.get("/patients/")
  ▼
lib/api.js (Axios instance, attaches JWT)
  │ HTTP request
  ▼
Vite dev server  ──/api proxy──▶  Django (jump/backend)
                                    │
                                    ▼
                                 jump/urls.py
                                    │
                                    ▼
                                 apps/patients/urls.py
                                    │
                                    ▼
                                 apps/patients/views.py
                                    │ check permission (apps/common/permissions.py)
                                    │ query database via models.py
                                    │ serialize via serializers.py
                                    ▼
                                 PostgreSQL
                                    │
                                    ▼
                                 JSON response
                                    │
                       (back up the chain to the browser)
                                    ▼
                            React renders the list
```

Background work (matching countdowns, OCR, patient-file generation) follows a
slightly different path:

```
View receives request
  │
  ▼
Schedules a Celery task (e.g. apps/coordination/tasks.py)
  │
  ▼
Redis queue
  │
  ▼
Celery worker picks it up and runs it
  │
  ▼
Updates the database; optionally calls notify.send(...) to drop an in-app message
```

---

## 8. Where to look when you want to change something

| You want to… | Open this |
|---|---|
| Add a new database field | The relevant app's `models.py` + run `python manage.py makemigrations` |
| Add a new API endpoint | That app's `views.py` and `urls.py`, plus a serializer if needed |
| Restrict who can call an endpoint | `apps/common/permissions.py` and the `permission_classes` on the view |
| Change the look of a page | The matching file in `src/pages/...` |
| Adjust theme colors or fonts | `src/tokens.css` and `tailwind.config.js` |
| Change the sidebar links | `src/components/Sidebar.jsx` |
| Change English text | `src/lib/i18n.en.js` |
| Add a new background job | A `tasks.py` in the relevant app, plus an entry in `jump/celery.py` if it's scheduled |
| Add a new environment variable | Document it in `.env.example` and read it in `jump/settings.py` |
| Add a new demo user | `apps/accounts/management/commands/seed_round2_demo.py` |

---

## 9. One-line summary per service

- **Redis** — in-memory queue Celery uses to pass jobs around.
- **PostgreSQL** — the actual database where everything is stored.
- **Django API** — the brain: receives requests, checks permissions, reads/writes the database.
- **Celery worker** — runs background jobs (OCR, AI, emails) so the API stays fast.
- **Celery beat** — a cron-like scheduler that fires the cold-ischemia tick every minute.
- **Vite** — the dev server that builds and serves the React frontend with hot reload.
- **Edge proxy (Node)** — optional bridge for environments that expose only one port.

That is the entire project, end to end.
