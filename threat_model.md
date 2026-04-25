# Threat Model

## Project Overview

JUMP is a national organ-transplant coordination platform with a public donor portal, hospital staff workspace, and Ministry of Health oversight console. The production-relevant application is the Django 5 + Django REST Framework backend in `jump/backend` and the React frontend in `jump/frontend`, using JWTs (`simplejwt`) for API authentication, PostgreSQL for primary storage, and Redis/Celery for background jobs.

This threat model treats the mockup sandbox as non-production. It assumes `NODE_ENV=production` at deploy time and platform-managed TLS for inbound traffic. Dev-only surfaces such as Vite HMR, the edge proxy, demo seed flows, and local-only bootstrap behavior are out of scope unless future scans show they are reachable in production.

## Assets

- **Clinical and patient records** — patient identities, national IDs, DOBs, blood types, medical history, uploaded documents, OCR fields, imaging findings, and viability assessments. Exposure would disclose highly sensitive medical data.
- **Transplant coordination data** — donors, waiting-list entries, compatibility scores, readiness state, and match approval history. Tampering or unauthorized disclosure could directly affect care decisions.
- **User accounts and API sessions** — hospital and MoH user credentials, JWT access tokens, refresh tokens, and role claims. Compromise would allow impersonation and lateral access to national data.
- **Public donor-registration data** — names, national IDs, contact details, pledge choices, family contact data, and donor-card tokens. Exposure would reveal sensitive personal and family information.
- **Application secrets and platform credentials** — Django secret key, database credentials, Redis URL, and deployment configuration. Compromise would enable broad service takeover.
- **Audit trail** — records of donor creation, match approval, and portal registration. This data supports accountability for sensitive actions and must remain trustworthy.

## Trust Boundaries

- **Browser/mobile client to Django API** — all user-controlled input crosses this boundary. The API must authenticate, authorize, validate, and rate-limit requests because the client is untrusted.
- **Public to authenticated boundary** — `/api/v1/portal/*`, `/api/v1/auth/login`, `/api/v1/auth/refresh`, and `/api/v1/hospitals` are intentionally public; the rest of `/api/v1/*` should require an authenticated principal and often additional role checks.
- **Hospital staff to MoH boundary** — MOH users can approve matches and access national surveillance data. Hospital roles should not gain MoH-only powers, and lower-privilege roles should not inherit staff capabilities.
- **Authenticated user to patient-specific data boundary** — authenticated status alone is insufficient for access to arbitrary patient records, donor data, or match data. Access must be limited by role and business ownership.
- **Django API to PostgreSQL/Redis** — the backend has broad data-layer access, so missing authorization or unsafe queries at the API layer can expose national datasets.
- **Django API to media storage** — uploaded medical files cross from authenticated workflows into server-hosted file storage. Direct file serving must preserve the same authorization guarantees as the API.

## Scan Anchors

- **Production entry points**: `jump/backend/jump/urls.py`, especially `/api/v1/auth/*`, `/api/v1/portal/*`, `/api/v1/patients/*`, `/api/v1/records/*`, `/api/v1/coordination/*`, `/api/v1/intelligence/*`, `/api/v1/surveillance/*`, plus `/admin/`.
- **Highest-risk code areas**: `jump/backend/apps/*/views.py`, `jump/backend/apps/common/permissions.py`, `jump/backend/apps/*/serializers.py`, `jump/backend/jump/settings.py`.
- **Public vs authenticated vs admin**: portal/auth/hospitals are public; most API endpoints are authenticated; surveillance and match-approval actions are intended to be MoH-only.
- **Usually dev-only**: `jump/edge-proxy.mjs`, Vite/HMR files under `jump/frontend`, seed/demo content under management commands, local workflow wiring in `.replit` unless deployment reachability is proven.

## Threat Categories

### Spoofing

Authentication depends on JWT issuance in `apps.accounts` and token validation in DRF. Public login and refresh endpoints must resist credential stuffing and token abuse. Every protected endpoint must rely on server-side authentication, not frontend route gating or role hints in local storage.

Required guarantees:
- All non-public API endpoints MUST require a valid server-validated JWT.
- JWT signing secrets MUST come from deployment secrets, and the backend MUST fail closed if they are absent in production.
- Privileged actions MUST verify the caller's role on the backend.
- Public auth endpoints MUST have practical defenses against brute-force and credential-stuffing attacks.

### Tampering

The platform processes donor registrations, patient records, wait-list state, and match approvals. Attackers must not be able to modify medical or coordination data outside their authorized role or hospital scope. Audit records for sensitive workflows must remain consistent with actual state changes.

Required guarantees:
- Match approval and other workflow-changing operations MUST be enforced server-side by role.
- Writes to patient, donor, record, and match objects MUST be scoped by role and business ownership, not just by authentication.
- Public donor-registration flows MUST verify ownership or consent strongly enough that anonymous callers cannot create official-looking donor artifacts for other people.
- Uploaded files and structured medical outputs MUST be bound to the correct patient and not be modifiable through unrelated object references.

### Information Disclosure

This application stores highly sensitive medical and personal information. The biggest disclosure risks are overbroad querysets, missing object-level authorization, public access to uploaded media, overexposed serializers, and tokenized lookup endpoints that reveal more than intended.

Required guarantees:
- API responses containing patient, donor, wait-list, or match data MUST be limited to authorized users and authorized records.
- Tokenized public card flows MUST return only the minimum fields needed for their use case.
- Uploaded medical files MUST NOT become publicly downloadable merely because they are stored under a web-served media path.
- Audit entries and logs MUST minimize PII and redact reusable tokens unless those values are strictly required for the audit purpose.
- Error handling and audit data MUST avoid leaking unnecessary sensitive fields.

### Denial of Service

The app exposes public login and donor-registration endpoints and performs expensive record-processing and coordination workflows. Unthrottled public or authenticated endpoints can be abused for brute force, spam, or resource exhaustion.

Required guarantees:
- Public auth and registration endpoints MUST enforce appropriate throttling or equivalent anti-abuse controls.
- Endpoints that trigger CPU, database, or file-processing work MUST have practical abuse controls.
- Background or scheduled tasks MUST not let untrusted callers amplify resource consumption without authorization.

### Elevation of Privilege

The key privilege boundary is between public users, authenticated users, hospital staff, and MoH coordinators. Frontend route hiding is not a security control. Object-level access failures or role gaps could let lower-privilege users read or act on nationwide transplant data.

Required guarantees:
- Staff-only and MoH-only capabilities MUST be enforced in backend permissions, not only in the React app.
- Authenticated users MUST NOT gain access to arbitrary patients, documents, donors, or match records solely by knowing an ID.
- Hospital-scoped workflows MUST enforce organization ownership on both reads and writes.
- MoH-only actions such as national surveillance and match approval MUST remain inaccessible to lower-privilege roles even if they call the API directly.
