# Threat Model

## Project Overview

JUMP is a Django REST + React application for Jordanian organ transplant coordination. It exposes public donor-registration and awareness endpoints, authenticated hospital workflows for patients/records/donors, and privileged Ministry of Health (MOH) coordination and surveillance capabilities. Production-relevant backend entry points are the Django API under `jump/backend/jump/urls.py`, background Celery tasks, and the Django admin; the React/Vite and `jump/edge-proxy.mjs` paths are primarily development-facing and should be treated as dev-only unless separately deployed.

Assumptions for future scans: only production-reachable issues should be reported; mockup/dev sandbox paths are out of scope unless proven reachable in production; Replit deployment TLS is platform-managed; this repl is currently not deployed, so future production posture should assume a normal public deployment unless visibility is explicitly private/password.

## Assets

- **Clinical records and transplant workflow data** — patient identities, histories, labs, uploaded documents, donor records, match decisions, brain-death assessments, living-donor approvals. Unauthorized access or tampering could directly affect patient privacy and care.
- **User accounts and sessions** — JWT bearer tokens, refresh tokens, staff accounts, patient accounts, and MOH-administered hospital assignments. Compromise enables impersonation and cross-hospital access.
- **Public donor-registration data** — donor identities, emails, national IDs, family-contact details, and donor-card state. Leakage or spoofing undermines trust in the donation program.
- **Audit and notification data** — audit history, notification logs, and metrics. These can expose operational or patient-sensitive details if over-broadly readable.
- **Application secrets and outbound credentials** — Django secret keys, JWT signing key, SMTP credentials, AI-provider keys, metrics scrape token, database credentials. Exposure would compromise integrity and confidentiality.

## Trust Boundaries

- **Browser / API boundary** — all client input is untrusted. The backend must authenticate, authorize, validate, and scope every request.
- **Public / authenticated / MOH boundary** — `/api/v1/portal/*`, `/api/v1/auth/login`, `/api/v1/auth/signup`, and `/api/v1/hospitals` are public; most clinical APIs require authentication; MOH-only actions must remain server-enforced.
- **Hospital / national scope boundary** — hospital staff should only access data tied to their hospital, while MOH has nationwide oversight. This is the most important authorization boundary in the application.
- **API / database boundary** — the Django API has broad database authority. Broken object scoping or unsafe query construction could expose nationwide medical data.
- **API / external-service boundary** — SMTP, AI providers, and monitoring/webhook calls cross into third-party services and must not be attacker-steerable or leak secrets.
- **Production / dev-only boundary** — Vite dev server, the edge proxy, seed/demo paths, and local-only operational tooling are generally out of scope unless reachable in production.

## Scan Anchors

- **Production entry points:** `jump/backend/jump/urls.py`, app view modules under `jump/backend/apps/*/views.py`, Celery tasks in `jump/backend/apps/**/tasks.py`.
- **Highest-risk areas:** `apps/accounts`, `apps/patients`, `apps/records`, `apps/coordination`, `apps/portal`, `apps/common/views.py`.
- **Public surfaces:** `/api/v1/auth/login`, `/api/v1/auth/signup`, `/api/v1/hospitals`, `/api/v1/portal/register`, `/api/v1/portal/verify`, `/api/v1/portal/stats`, `/api/v1/portal/faq`, `/api/v1/portal/awareness`.
- **Privileged surfaces:** `/api/v1/users/*`, `/api/v1/history/`, `/api/v1/metrics`, MOH-only coordination/match approval routes, surveillance routes, Django admin.
- **Usually dev-only:** `jump/frontend/vite.config.js`, `jump/edge-proxy.mjs`, seed scripts, local ops docs, frontend `node_modules/`.

## Threat Categories

### Spoofing

The application relies on JWT bearer authentication and role claims to separate patients, hospital staff, and MOH coordinators. Public sign-up, login, token refresh, and donor-verification flows must prevent account spoofing, token abuse, and unauthorized creation of privileged accounts. All protected endpoints must derive authority from the authenticated server-side user, not from client-supplied role or hospital identifiers.

### Tampering

Clinical and coordination workflows involve high-impact state transitions: patient urgency, donor status, brain-death confirmation, living-donor approval, match approval, and readiness tracking. The system must ensure only explicitly authorized roles can change those states, and hospital staff must never be able to modify another hospital’s records via direct object references, foreign-key reassignment, or bulk update paths.

### Information Disclosure

The system stores highly sensitive medical and donor information. API responses, audit logs, notifications, uploaded-document handling, donor-card lookups, and public portal endpoints must not leak patient data, national IDs, internal notes, or nationwide operational data beyond the minimum audience. Public endpoints should return aggregate or redacted data only.

### Denial of Service

Public auth and donor-registration endpoints can be abused for credential stuffing or bulk submissions; upload and AI-processing endpoints can be abused to exhaust CPU, memory, storage, or third-party quotas. Production guarantees include effective throttling for public endpoints, bounded upload sizes, and safe handling of expensive OCR/AI/document-processing paths.

### Elevation of Privilege

The most important privilege-escalation risk is broken hospital scoping or MOH-only enforcement. Every object lookup for patients, donors, matches, audit entries, notifications, and living-donor/brain-death workflows must be constrained by the authenticated user’s hospital or MOH role. Public self-registration and any admin/provisioning path must not allow anonymous creation or activation of staff-equivalent accounts with access to clinical data.
