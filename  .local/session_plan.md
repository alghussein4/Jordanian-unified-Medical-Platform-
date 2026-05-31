# Objective
Run a production-scope security scan across the JUMP application and report only concrete, exploitable vulnerabilities.

# Relevant information
- Stack: Django REST Framework backend + React frontend + PostgreSQL + Redis + Celery.
- Current repl is not deployed, but scan should model a future production deployment.
- Public backend surfaces: `/api/v1/auth/login`, `/api/v1/auth/signup`, `/api/v1/hospitals`, `/api/v1/portal/register`, `/api/v1/portal/verify`, `/api/v1/portal/stats`, `/api/v1/portal/faq`, `/api/v1/portal/awareness`.
- Highest-risk production areas: `apps/accounts`, `apps/patients`, `apps/records`, `apps/coordination`, `apps/portal`, `apps/common/views.py`.
- Dev-only areas to generally ignore unless proven production-reachable: Vite dev server, `jump/edge-proxy.mjs`, seed/demo scripts, local ops helpers.
- Deterministic scans already run: SAST + HoundDog. Review manually for exploitability before reporting.

# Tasks

### T001: Auth and privileged-access review
- **Blocked By**: []
- **Details**:
  - Review login, signup, user provisioning, JWT handling, MOH-only user management, notifications, audit history, metrics exposure.
  - Focus on broken access control, privilege escalation, token misuse, public account creation, and sensitive-data exposure.
  - Files: `jump/backend/apps/accounts/*`, `jump/backend/apps/common/views.py`, `jump/backend/apps/notifications/*`.
  - Acceptance: Confirm or rule out exploitable authz/authn issues with concrete code evidence.

### T002: Clinical scoping and workflow access control review
- **Blocked By**: []
- **Details**:
  - Review patient, donor, living-donor, match, brain-death, and surveillance endpoints for cross-hospital access, IDOR, state-transition abuse, and role bypasses.
  - Files: `jump/backend/apps/patients/*`, `jump/backend/apps/coordination/*`, `jump/backend/apps/surveillance/*`.
  - Acceptance: Confirm or rule out cross-tenant/cross-role access-control vulnerabilities.

### T003: File upload, AI, and external-call review
- **Blocked By**: []
- **Details**:
  - Review document uploads, patient-file generation/import, OCR, vision, embedding, and RAG paths for unsafe file handling, unbounded processing, data leakage, SSRF/user-controlled fetches, and exposure of uploaded content.
  - Files: `jump/backend/apps/records/*`.
  - Acceptance: Confirm or rule out exploitable upload/processing/dataflow issues.

### T004: Public portal and frontend exposure review
- **Blocked By**: []
- **Details**:
  - Review portal registration/verification/card/stats/awareness flows and frontend API usage for public data exposure, weak verification, enumeration, or sensitive client-side leaks.
  - Files: `jump/backend/apps/portal/*`, `jump/frontend/src/**`.
  - Acceptance: Confirm or rule out exploitable public-surface issues.

### T005: Synthesis and reporting
- **Blocked By**: [T001, T002, T003, T004]
- **Details**:
  - Deduplicate findings, update existing vulnerabilities if any, group new findings into remediation groups, refresh `threat_model.md` if needed, and call `report_scan_complete`.
  - Acceptance: Findings are grouped, evidence-backed, and ready for user review.
