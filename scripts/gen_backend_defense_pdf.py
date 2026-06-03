"""Generate the JUMP backend deep-dive + graduation-defense Q&A PDF."""
from reportlab.lib.pagesizes import A4
from reportlab.lib import colors
from reportlab.lib.units import mm
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.platypus import (
    SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, HRFlowable,
    PageBreak, ListFlowable, ListItem,
)

OUT = "exports/JUMP_Backend_Deep_Dive_and_Defense_Questions.pdf"

INK = colors.HexColor("#0F172A")
SUB = colors.HexColor("#475569")
ACCENT = colors.HexColor("#0E7C66")
ACCENT2 = colors.HexColor("#1D4ED8")
ACCENT_BG = colors.HexColor("#E6F4F0")
LINE = colors.HexColor("#CBD5E1")
ZEBRA = colors.HexColor("#F1F5F9")
QBG = colors.HexColor("#EEF2FF")

styles = getSampleStyleSheet()
TITLE = ParagraphStyle("TITLE", parent=styles["Heading1"], textColor=INK, fontSize=24, leading=28, spaceAfter=4)
SUBTITLE = ParagraphStyle("SUBTITLE", parent=styles["Normal"], textColor=SUB, fontSize=11, leading=15, spaceAfter=6)
H1 = ParagraphStyle("H1", parent=styles["Heading1"], textColor=ACCENT, fontSize=17, leading=21, spaceBefore=16, spaceAfter=6)
H2 = ParagraphStyle("H2", parent=styles["Heading2"], textColor=INK, fontSize=13, leading=17, spaceBefore=10, spaceAfter=4)
H3 = ParagraphStyle("H3", parent=styles["Heading3"], textColor=ACCENT2, fontSize=11.5, leading=15, spaceBefore=8, spaceAfter=3)
BODY = ParagraphStyle("BODY", parent=styles["Normal"], textColor=INK, fontSize=10, leading=15, spaceAfter=6)
BULLET = ParagraphStyle("BULLET", parent=styles["Normal"], textColor=INK, fontSize=10, leading=14)
SMALL = ParagraphStyle("SMALL", parent=styles["Normal"], textColor=SUB, fontSize=8.5, leading=12)
CELL = ParagraphStyle("CELL", parent=styles["Normal"], textColor=INK, fontSize=9, leading=12)
CELL_H = ParagraphStyle("CELL_H", parent=styles["Normal"], textColor=colors.white, fontSize=9, leading=12, fontName="Helvetica-Bold")
QSTYLE = ParagraphStyle("QSTYLE", parent=styles["Normal"], textColor=INK, fontSize=9.7, leading=13, fontName="Helvetica-Bold", spaceBefore=5, spaceAfter=1)
ASTYLE = ParagraphStyle("ASTYLE", parent=styles["Normal"], textColor=colors.HexColor("#1E293B"), fontSize=9.4, leading=13, spaceAfter=4, leftIndent=10)

story = []

def P(t, s=BODY):
    return Paragraph(t, s)

def bullets(items, style=BULLET):
    return ListFlowable(
        [ListItem(Paragraph(i, style), leftIndent=6, value=None) for i in items],
        bulletType="bullet", bulletColor=ACCENT, leftIndent=12, spaceBefore=2, spaceAfter=6,
        bulletFontSize=7)

def table(data, widths, header=True):
    rows = []
    rows.append([P(c, CELL_H) for c in data[0]])
    for r in data[1:]:
        rows.append([P(c, CELL) for c in r])
    t = Table(rows, colWidths=widths, repeatRows=1)
    ts = [
        ("BACKGROUND", (0, 0), (-1, 0), INK),
        ("GRID", (0, 0), (-1, -1), 0.4, LINE),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 5), ("RIGHTPADDING", (0, 0), (-1, -1), 5),
        ("TOPPADDING", (0, 0), (-1, -1), 5), ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
    ]
    for i in range(1, len(rows)):
        if i % 2 == 0:
            ts.append(("BACKGROUND", (0, i), (-1, i), ZEBRA))
    t.setStyle(TableStyle(ts))
    return t

# ===================== COVER =====================
story.append(Paragraph("JUMP — Backend Deep Dive", TITLE))
story.append(Paragraph("Jordanian Unified Medical Platform for Organ Transplant Coordination", SUBTITLE))
story.append(Paragraph(
    "A complete technical reference and graduation-defense preparation guide. "
    "Part 1 describes the project and its main features. Part 2 explains how the "
    "backend works in detail. Part 3 contains 220+ questions a supervisor could "
    "ask about the backend, each with a model answer.", SUBTITLE))
story.append(HRFlowable(width="100%", thickness=1.4, color=ACCENT, spaceBefore=4, spaceAfter=8))
story.append(P("<b>Tech stack at a glance:</b> Python · Django · Django REST Framework · PostgreSQL "
               "(+ pgvector) · Redis · Celery · Celery Beat · SimpleJWT · Anthropic Claude (vision OCR + RAG) · "
               "sentence-transformers (S-PubMedBERT) · Prometheus/Grafana · React (Vite) frontend.", BODY))

story.append(P("<b>One-line summary:</b> JUMP is a national platform that digitizes Jordan's organ "
               "transplant pathway end to end — from public donor registration and hospital clinical "
               "records, through brain-death confirmation and donor-recipient matching, to Ministry of "
               "Health (MOH) approval, allocation scoring, and post-transplant surveillance.", BODY))

# ===================== PART 1: FEATURES =====================
story.append(Paragraph("Part 1 — Project &amp; Main Features", H1))

story.append(Paragraph("1.1 Problem &amp; goal", H2))
story.append(P("Organ transplant coordination in Jordan involves many hospitals, the Ministry of Health, "
               "neurologists, lab/imaging staff, donors, and patients. JUMP unifies these actors on one "
               "auditable platform so that a donated organ can be matched to the right recipient quickly, "
               "safely, and within strict clinical time windows, while keeping sensitive medical data "
               "protected and properly scoped per hospital."))

story.append(Paragraph("1.2 User roles", H2))
story.append(table([
    ["Role", "Responsibility in the system"],
    ["Patient", "Public self-service: sees only their own record (read-only)."],
    ["Doctor", "Clinical management of patients/records at their own hospital."],
    ["Nurse", "Supports patient care and record-keeping at their hospital."],
    ["Lab Technician", "Enters and manages lab results / documents."],
    ["Radiologist", "Handles imaging-related records."],
    ["Neurologist", "Performs brain-death assessments (two-neurologist protocol)."],
    ["Hospital Coordinator", "Runs the transplant workflow for one hospital."],
    ["Ministry of Health (MOH)", "Nationwide oversight: approves matches, runs surveillance."],
], [42*mm, 128*mm]))

story.append(Paragraph("1.3 Feature areas", H2))
story.append(Paragraph("Public awareness &amp; donor registry", H3))
story.append(bullets([
    "Public organ-donor registration with email verification and a QR-based digital donor card.",
    "Public aggregate statistics, awareness/educational content (cached), and an FAQ.",
]))
story.append(Paragraph("Hospital clinical workflows", H3))
story.append(bullets([
    "Patient records: demographics, diagnoses, labs, vitals, medications, allergies, urgency.",
    "Document upload with AI/OCR extraction of structured clinical fields (with confidence scores).",
    "Clinical notes, medical-history timeline, and relatives/next-of-kin.",
    "Donor pathway state machine: admitted &rarr; potential donor flagged &rarr; brain-death confirmed "
    "&rarr; family consented &rarr; submitted to MOH &rarr; case closed.",
]))
story.append(Paragraph("Coordination, matching &amp; allocation", H3))
story.append(bullets([
    "Donor cases (deceased brain/cardiac, living) and a national waiting list.",
    "Organ allocation scoring for kidney and liver (e.g. MELD-style and kidney scoring), with ABO blood-type compatibility enforced.",
    "Match lifecycle: proposed &rarr; awaiting MOH &rarr; awaiting family &rarr; approved, gated by MOH approval.",
    "Cold-ischemia countdown timer with warning notifications at 50% and 20% of the time window.",
    "Brain-death confirmation requiring two distinct neurologists plus an apnea test.",
    "Living-donor application and workup approval flow (incl. MOH/JCOT-D approval).",
]))
story.append(Paragraph("Oversight, intelligence &amp; trust", H3))
story.append(bullets([
    "Surveillance: hospital readiness snapshots (ICU beds, blood supply) and outbreak alerts.",
    "AI-generated public-health insights and a clinical RAG question-answering interface over a patient's documents.",
    "Immutable audit trail of clinical/administrative actions, plus an event-driven notification system.",
    "Prometheus metrics endpoint for monitoring and alerting.",
]))

# ===================== PART 2: BACKEND =====================
story.append(PageBreak())
story.append(Paragraph("Part 2 — How the Backend Works", H1))

story.append(Paragraph("2.1 High-level architecture", H2))
story.append(P("The backend is a Django + Django REST Framework (DRF) application exposing a versioned "
               "JSON API under <b>/api/v1/</b>. PostgreSQL is the system of record (with the pgvector "
               "extension for semantic search). Redis is the message broker and cache. Celery workers run "
               "background jobs and Celery Beat schedules recurring ones. A React (Vite) single-page app is "
               "the client; it never touches the database directly — it only calls the API."))
story.append(table([
    ["Component", "Technology", "Role"],
    ["Web API", "Django + DRF", "Brain: auth, validation, business rules, DB access."],
    ["Database", "PostgreSQL + pgvector", "Permanent storage + vector similarity search."],
    ["Cache / broker", "Redis", "Celery queue, cached sessions, cached responses."],
    ["Worker", "Celery", "OCR/AI extraction, notifications, timers."],
    ["Scheduler", "Celery Beat", "Periodic tasks (e.g. cold-ischemia tick)."],
    ["Auth", "SimpleJWT", "Stateless access/refresh JWT tokens."],
    ["AI", "Anthropic Claude", "Vision OCR extraction, insights, RAG answers."],
    ["Embeddings", "sentence-transformers", "S-PubMedBERT 768-dim vectors for RAG."],
    ["Monitoring", "Prometheus / Grafana", "Metrics scraping and dashboards."],
], [34*mm, 50*mm, 86*mm]))

story.append(Paragraph("2.2 Django apps (modular design)", H2))
story.append(P("The code is split into focused Django apps under <b>jump/backend/apps/</b>, each owning one domain:"))
story.append(table([
    ["App", "Owns"],
    ["accounts", "Users, roles, hospitals, MOH-hospital assignments, auth views."],
    ["patients", "Patient clinical records, history, clinical notes, relatives, transplant profile."],
    ["records", "Document uploads, OCR/AI extraction, ExtractedField, RAG report chunks/embeddings."],
    ["coordination", "Donors, waiting list, matches, allocation scoring, brain-death, living-donor flows."],
    ["portal", "Public donor registration, verification, donor-card lookup, public stats/FAQ/awareness."],
    ["surveillance", "Hospital readiness snapshots, outbreak alerts, AI health insights."],
    ["notifications", "Event-driven notification logs (logged &rarr; sent &rarr; read)."],
    ["common", "Cross-cutting: permissions, hospital scoping, audit trail, metrics, shared tasks."],
], [34*mm, 136*mm]))

story.append(Paragraph("2.3 Request lifecycle (what happens on every call)", H2))
story.append(P("Understanding this flow lets you answer most 'how does X work' questions:"))
story.append(bullets([
    "<b>1. Routing</b> — the URL is matched in <b>jump/urls.py</b> and the app's <b>urls.py</b> to a DRF view/viewset.",
    "<b>2. Authentication</b> — SimpleJWT reads the <b>Authorization: Bearer</b> token, verifies its signature and expiry, and attaches <b>request.user</b>.",
    "<b>3. Throttling</b> — scoped rate limits are checked (e.g. login 5/min) before any work.",
    "<b>4. Permission</b> — DRF permission classes (e.g. IsMoh, IsPatient, RoleRequired) decide if the role may access the view.",
    "<b>5. Queryset scoping</b> — get_queryset() filters rows to the user's hospital (or nationwide for MOH), preventing cross-hospital access.",
    "<b>6. Serialization &amp; validation</b> — serializers validate input and shape output, exposing only allowed fields.",
    "<b>7. Business logic</b> — the view performs the action, possibly enqueuing a Celery job for slow work.",
    "<b>8. Audit</b> — sensitive actions write an immutable AuditEntry.",
    "<b>9. Response</b> — JSON is returned to the React client.",
]))

story.append(Paragraph("2.4 Authentication (JWT)", H2))
story.append(bullets([
    "Login (<b>POST /api/v1/auth/login</b>) returns an <b>access</b> token (lifetime 12 hours) and a <b>refresh</b> token (7 days).",
    "The access token is sent on every request; when it expires, the client calls <b>auth/refresh</b> for a new one.",
    "Tokens are signed with a secret key (DJANGO_JWT_SIGNING_KEY in production); they are stateless — the server does not store sessions for the API.",
    "Public signup creates users as <b>is_active=False</b>; an emailed HMAC activation token must be used before login. Self-signup can never create privileged/clinical staff accounts.",
    "Login is by <b>email + password</b>; passwords are hashed with Django's PBKDF2 (never stored in plaintext).",
]))

story.append(Paragraph("2.5 Authorization &amp; hospital scoping (the core security boundary)", H2))
story.append(P("Authority is always derived from the authenticated server-side user — never from client-supplied "
               "role or hospital IDs. Two layers enforce this:"))
story.append(bullets([
    "<b>Permission classes</b> decide <i>who can call</i> an endpoint by role (patient vs staff vs MOH).",
    "<b>Queryset scoping</b> decides <i>which rows</i> they see: hospital staff are filtered to their own hospital; "
    "MOH sees nationwide and can optionally drill into a hospital via <b>?hospital=&lt;id&gt;</b>.",
    "Detail endpoints additionally assert the object belongs to the user's hospital, blocking Insecure Direct "
    "Object Reference (IDOR) / ID-guessing.",
    "Patients resolve their own data via their linked record (<b>user.patient_record</b>) and a patient-safe "
    "serializer; operational fields (HLA, crossmatch, serology, etc.) are never exposed to patients.",
]))

story.append(Paragraph("2.6 Asynchronous processing (Celery + Redis + Beat)", H2))
story.append(bullets([
    "The API stays fast by offloading slow work: it pushes a job onto Redis and returns immediately.",
    "A <b>Celery worker</b> picks the job off the queue, does the work, and writes results to PostgreSQL.",
    "<b>Celery Beat</b> schedules recurring jobs. The flagship one, <b>tick_cold_ischemia</b>, runs every "
    "60 seconds, decrements each active match's remaining cold-ischemia window, and emits warning "
    "notifications when crossing 50% and 20% remaining (deduplicated so each threshold fires once).",
    "Document extraction (<b>generate_patient_file</b>) runs as a background task so large OCR/AI jobs never block the request.",
]))

story.append(Paragraph("2.7 Document &rarr; AI/OCR &rarr; structured data pipeline", H2))
story.append(bullets([
    "A clinician uploads a PDF/image to the <b>Document</b> model (status: uploaded).",
    "A background task converts/reads it (pdf2image + OCR) and/or sends the image to Anthropic Claude (vision) with a strict JSON-schema prompt.",
    "Extracted values are saved as <b>ExtractedField</b> rows with a <b>confidence</b> score; demographics/labs can update the Patient.",
    "Low-confidence results (below ~0.75) are flagged so a human verifies them — the system fails loudly rather than silently trusting OCR.",
    "For Q&amp;A over a patient's records (RAG): report text is split into ~200-word <b>ReportChunks</b>, embedded with "
    "S-PubMedBERT (768-dim) into a pgvector column; a question is embedded and the top-k most similar chunks "
    "(filtered to that patient) are retrieved via cosine distance and sent to the LLM to answer.",
]))

story.append(Paragraph("2.8 Reliability, security hardening &amp; observability", H2))
story.append(bullets([
    "Throttling on public/sensitive endpoints (login, signup, portal register, uploads) mitigates abuse and DoS.",
    "Upload size caps (10MB) prevent memory-exhaustion attacks.",
    "CORS/CSRF are environment-controlled; permissive settings only apply in DEBUG.",
    "An immutable audit trail records sensitive actions; a Prometheus metrics endpoint (token-protected) feeds Grafana dashboards and Alertmanager.",
    "The threat model treats all client input as untrusted and the hospital/national scope as the most important boundary.",
]))

# ===================== PART 3: QUESTIONS =====================
story.append(PageBreak())
story.append(Paragraph("Part 3 — 220+ Defense Questions (with answers)", H1))
story.append(P("Questions are grouped by theme. Each has a concise model answer. Skim the bold questions to "
               "self-test, then read the answer to confirm.", SMALL))

QA = {
"A. Project, scope &amp; requirements": [
("What is JUMP and what problem does it solve?",
 "A national platform that unifies Jordan's organ-transplant pathway — public donor registration, hospital clinical records, brain-death confirmation, donor-recipient matching, MOH approval, allocation, and surveillance — on one auditable, access-controlled system."),
("Why did you choose a web platform instead of per-hospital systems?",
 "Transplant matching is inherently national: a donor in one hospital may match a recipient in another. A unified platform enables nationwide waiting lists and MOH oversight while still scoping each hospital's private data."),
("Who are the users of the system?",
 "Patients, hospital clinical staff (doctor, nurse, lab tech, radiologist, neurologist), hospital transplant coordinators, and Ministry of Health (MOH) coordinators."),
("What organs are in scope?",
 "The system focuses on kidney and liver transplant workflows, including dedicated allocation scoring for each; a heart program flag exists but is dormant."),
("What are the core functional requirements?",
 "Manage patients/records, register donors, confirm brain death, match donors to recipients, enforce MOH approval, run allocation scoring with time limits, and keep an audit trail."),
("What are the key non-functional requirements?",
 "Security/privacy of medical data, correct hospital/national authorization, responsiveness (async heavy work), auditability, and observability."),
("What is the most important constraint in the domain?",
 "Time: organs have a limited cold-ischemia window, so the system tracks and warns on it; and strict authorization because medical data is highly sensitive."),
("How is the project split between frontend and backend?",
 "A React (Vite) SPA handles presentation; the Django/DRF backend handles all data, rules, and security. They communicate over a JSON REST API."),
("Why separate the frontend and backend?",
 "Separation of concerns, independent scaling, the ability to add other clients (e.g. mobile) against the same API, and a clear security boundary on the server."),
("What does 'system of record' mean here?",
 "PostgreSQL is the authoritative store; everything important persists there, while Redis is only a fast, ephemeral broker/cache."),
("How do you ensure data isn't lost on restart?",
 "Durable data lives in PostgreSQL with a persistent volume; Redis is treated as disposable, so a restart doesn't lose authoritative data."),
("What is the deployment topology?",
 "Separate services: the Django API, the Celery worker, Celery Beat, Redis, PostgreSQL, and the Vite frontend — each running independently and communicating over the network."),
("What would you improve with more time?",
 "Add automated test coverage for the new patient-portal fields, password-strength validators, finer-grained audit querying, and more allocation edge-case handling."),
("Is the project deployed?",
 "It runs on Replit for development and is configured for a production deployment (e.g. Railway-style services); TLS is platform-managed."),
("What does 'MOH' mean in the system?",
 "Ministry of Health — the national oversight role that sees all hospitals, approves matches, and runs surveillance."),
],
"B. Architecture &amp; tech stack": [
("What is your backend tech stack?",
 "Python, Django, Django REST Framework, PostgreSQL (with pgvector), Redis, Celery + Celery Beat, SimpleJWT, Anthropic Claude, and sentence-transformers."),
("Why Django?",
 "Mature, batteries-included framework with a strong ORM, admin, auth, and a huge ecosystem — ideal for a data-heavy, security-sensitive CRUD-plus-workflow system."),
("Why Django REST Framework?",
 "It provides serializers (validation + shaping), viewsets/routers, authentication, permissions, throttling, and pagination out of the box — exactly the API concerns we need."),
("Why PostgreSQL?",
 "ACID transactions, rich relational modeling, JSON fields for semi-structured clinical data, and the pgvector extension for embeddings — all in one database."),
("Why Redis?",
 "It's a fast in-memory store used as the Celery broker/result backend and for caching sessions and some responses."),
("Why Celery?",
 "To run slow or scheduled work (OCR/AI, timers, notifications) outside the request/response cycle so the API stays responsive."),
("What is Celery Beat?",
 "A scheduler that periodically enqueues recurring tasks (like the cold-ischemia tick every 60 seconds)."),
("How do the parts communicate end to end?",
 "Browser &rarr; Vite frontend &rarr; Django API &rarr; PostgreSQL. For background work the API enqueues to Redis, Celery consumes it and writes back to PostgreSQL; Beat posts scheduled jobs to Redis."),
("Why a modular (multi-app) Django project?",
 "Each app owns one domain (accounts, patients, records, coordination, portal, surveillance, common), which keeps boundaries clear, code testable, and permissions localized."),
("How is configuration managed?",
 "Through settings.py reading environment variables/secrets (DB URL, Redis URL, JWT key, SMTP, AI keys, metrics token), so secrets never live in code."),
("How are secrets kept out of the codebase?",
 "They're injected as environment variables/managed secrets and read at runtime; defaults exist only for DEBUG/dev."),
("Is the API versioned?",
 "Yes — everything is under /api/v1/, so future breaking changes can ship as /api/v2/ without disrupting clients."),
("What is pgvector and why use it?",
 "A PostgreSQL extension that stores vector embeddings and computes similarity (cosine distance), enabling semantic retrieval for the RAG feature without a separate vector DB."),
("Could you have used a microservices architecture?",
 "Yes, but a modular monolith is simpler to develop, deploy, and reason about for this scale; Celery already gives us asynchronous decoupling where it matters."),
("How does the frontend know the API base path?",
 "It uses a configured base URL/path; in this environment a reverse proxy routes by path, and the client uses relative URLs so it works in dev and production."),
],
"C. Django &amp; DRF fundamentals": [
("What is the difference between a Django model and a serializer?",
 "A model maps to a database table (persistence); a serializer validates incoming JSON and converts model instances to/from JSON for the API."),
("What is a DRF ViewSet vs an APIView?",
 "A ViewSet groups related actions (list/retrieve/create/update) and works with routers to generate URLs; APIView is a single lower-level endpoint."),
("How does the ORM prevent SQL injection?",
 "The ORM parameterizes queries; you build queries with Python expressions rather than string concatenation, so user input is never interpolated into raw SQL."),
("What is get_queryset() used for?",
 "To dynamically return the base set of rows a request may access — the main place we apply hospital/role scoping."),
("What is the difference between get_queryset and get_object?",
 "get_queryset returns the collection a user may access; get_object retrieves a single item from that queryset, so object lookups inherit the same scoping."),
("How do migrations work?",
 "Model changes are captured by makemigrations into migration files, then applied to the database with migrate; they version the schema."),
("What are serializer validate methods for?",
 "To enforce business rules on input (field-level validate_&lt;field&gt; or object-level validate) before anything is saved."),
("How do you expose only some model fields?",
 "By listing them explicitly in the serializer's Meta.fields and marking read-only ones, so sensitive columns are never serialized."),
("What is read_only_fields and why does it matter here?",
 "It marks fields the client cannot write. The patient-profile serializer sets read_only_fields = fields so patients can never modify their record via the API."),
("How does pagination work in DRF?",
 "A pagination class returns results in pages with counts/next/previous, limiting payload size and protecting the server."),
("What is the N+1 query problem and how do you avoid it?",
 "Fetching related rows in a loop causes many queries; we use select_related / prefetch_related to load relations efficiently."),
("How do you handle errors and return proper status codes?",
 "DRF exception handling maps validation/permission/not-found errors to 400/401/403/404 with JSON bodies; we raise appropriate exceptions in views."),
("What is the Django admin used for?",
 "An internal interface for privileged maintenance; it's a privileged surface and treated as such in the threat model."),
("What are signals and did you use them?",
 "Signals run code on model events (e.g. post_save). They're useful for side effects like audit/notifications, though explicit calls are often clearer."),
("What is a transaction and when do you need one?",
 "A unit of work that commits all-or-nothing; needed when multiple related writes must stay consistent (e.g. confirming a match and updating statuses)."),
("How do serializers help security?",
 "They are the validation gate: they reject malformed input and prevent over-posting by only accepting/returning whitelisted fields."),
("What is the difference between authentication and authorization in DRF?",
 "Authentication identifies the user (JWT); authorization (permissions + scoping) decides what that user may do and see."),
("How is the current user accessed in a view?",
 "Via request.user, populated by the authentication layer from the verified token; authority is always taken from there, not from request body."),
("What is a router in DRF?",
 "It auto-generates RESTful URLs for a ViewSet's actions, reducing boilerplate in urls.py."),
("How do you test a DRF endpoint?",
 "With DRF's APIClient/APITestCase, authenticating as a role and asserting status codes, returned fields, and scoping behavior."),
],
"D. Data model &amp; database": [
("Describe the central entities of the data model.",
 "Hospital and User (accounts); Patient with history/notes/relatives (patients); Document/ExtractedField/ReportChunk (records); Donor/WaitingListEntry/Match (coordination)."),
("What is the relationship between User and Patient?",
 "A patient login is a User with role PATIENT linked one-to-one to a Patient record (user.patient_record); clinical staff are Users linked to a Hospital."),
("How is a Patient linked to a Hospital?",
 "Patient has a foreign key to Hospital; staff see only patients whose hospital matches their own."),
("What does the donor_status field represent?",
 "A state machine for the deceased-donor pathway: admitted &rarr; potential donor flagged &rarr; brain-death confirmed &rarr; family consented &rarr; submitted to MOH &rarr; case closed."),
("What is the urgency field?",
 "A patient's clinical priority (routine, urgent, critical) influencing prioritization on the waiting list."),
("What is unos_status?",
 "A waiting-list status classification (e.g. 1A/1B/2/7) used in prioritization."),
("Why use JSON fields for some clinical data?",
 "Fields like secondary_diagnoses, current_medications, allergies, and egfr_trend are naturally list/structured data; JSONField stores them flexibly without extra tables."),
("What is a foreign key vs a one-to-one field?",
 "A foreign key is many-to-one (many patients to one hospital); one-to-one is a unique link (one User to one Patient record)."),
("How do you store who created a record?",
 "Records reference the creating user (e.g. Patient.registered_by, history.recorded_by) for accountability and the audit trail."),
("What is the Match entity?",
 "A proposed donor-recipient pairing with a status lifecycle (proposed, awaiting MOH, awaiting family, approved) and an approving MOH user."),
("What is a WaitingListEntry?",
 "It links a patient to a specific organ need and stores the labs required to rank them (e.g. bilirubin/creatinine for MELD)."),
("How are extracted document values stored?",
 "As ExtractedField rows (key, value, confidence) tied to a Document, so the original extraction is preserved alongside the patient record."),
("What is a ReportChunk and why 768 dimensions?",
 "A ~200-word slice of an OCR'd report stored with its 768-dimensional S-PubMedBERT embedding (that model's output size) for semantic retrieval."),
("How do you guarantee uniqueness, e.g. of emails?",
 "Unique constraints at the database/model level (User.email is unique), enforced by Postgres."),
("How is referential integrity handled on deletes?",
 "Through on_delete behaviors (CASCADE for owned children like history; SET_NULL for optional references like a neurologist)."),
("Why store cold-ischemia time on the match?",
 "Because it's a property of that specific donor-organ-recipient pairing and must be tracked from procurement; the timer decrements it per match."),
("How would you index this database for performance?",
 "Index frequently filtered columns (hospital_id, status, national_id), and add the pgvector index for embedding similarity."),
("What is the audit entry model?",
 "An immutable log of sensitive actions (who did what, when) used for traceability and alerting."),
("Why is brain_death_assessment_locked a field?",
 "Once two neurologists are assigned, it locks the assessment so only those two may modify it — protecting a high-stakes clinical decision."),
("How do you migrate data safely in production?",
 "Apply migrations carefully (additive first), back up, and ensure code tolerates both old and new schema during rollout."),
],
"E. Authentication (JWT)": [
("How does login work?",
 "POST /api/v1/auth/login with email+password; on success the server returns a signed access token and a refresh token."),
("What is a JWT?",
 "A JSON Web Token — a signed, self-contained token carrying claims (user id, expiry). The server verifies the signature instead of looking up a session."),
("What are the token lifetimes?",
 "Access tokens last 12 hours; refresh tokens last 7 days."),
("How does token refresh work?",
 "When the access token expires, the client posts the refresh token to auth/refresh and gets a new access token without re-entering the password."),
("Why use JWT instead of server sessions for the API?",
 "Stateless tokens scale horizontally without shared session storage and fit a decoupled SPA/API design."),
("How are tokens signed and verified?",
 "With a secret signing key (DJANGO_JWT_SIGNING_KEY in production); the server recomputes the signature to verify integrity and rejects tampered/expired tokens."),
("Where should the frontend store tokens?",
 "In memory or secure storage; the key risk is XSS, so we minimize token exposure and rely on short access-token lifetimes."),
("What happens at signup?",
 "SignupView creates an inactive user and emails an activation link; the user must activate before logging in."),
("Why are new users inactive by default?",
 "To prevent anonymous self-activation of accounts and to confirm email ownership; crucially, self-signup can never create privileged staff accounts."),
("How is the activation token generated?",
 "Using Django's token generator (HMAC-based), encoded in the activation URL and validated on the activate endpoint."),
("How are passwords stored?",
 "Hashed with Django's PBKDF2 via set_password(); plaintext passwords are never stored or logged."),
("Can a user escalate their role via the API?",
 "No — role and hospital come from the server-side user record, not from request input, and signup cannot set privileged roles."),
("What stops brute-force login?",
 "A strict throttle on the login scope (5 requests/minute)."),
("How do you log a user out with JWT?",
 "The client discards tokens; because access tokens are short-lived they expire quickly. Refresh-token blacklisting can be added for immediate revocation."),
("What claims are in your access token?",
 "Standard SimpleJWT claims like the user id and expiry; authorization details are re-derived server-side from the user record on each request."),
("How do you protect the signing key?",
 "It's an environment secret in production and never committed; rotating it invalidates existing tokens."),
("What is the difference between access and refresh tokens?",
 "The short-lived access token authorizes API calls; the longer-lived refresh token only mints new access tokens."),
("How would you support 'remember me' or longer sessions?",
 "By adjusting refresh-token lifetime or adding sliding tokens, balanced against security."),
],
"F. Authorization, roles &amp; hospital scoping": [
("How does role-based access control work?",
 "DRF permission classes check request.user.role against each view's allowed roles (e.g. IsMoh, IsPatient, RoleRequired) before the view runs."),
("What is the single most important authorization boundary?",
 "Hospital vs national scope: hospital staff may only access their own hospital's data; only MOH has nationwide access."),
("How is hospital scoping enforced technically?",
 "In get_queryset(): staff querysets are filtered by user.hospital; MOH gets all rows. Object lookups inherit this, and detail views assert same-hospital ownership."),
("What is IDOR and how do you prevent it?",
 "Insecure Direct Object Reference — guessing another record's ID. We prevent it by scoping querysets and asserting the object's hospital matches the user's."),
("How can MOH inspect a single hospital?",
 "Via an optional ?hospital=&lt;id&gt; filter applied by a scoping helper, giving MOH drill-down without breaking staff isolation."),
("How do patients access their own data?",
 "Their endpoints resolve the record from user.patient_record and use a patient-safe serializer, so they can only ever see themselves."),
("Why not trust a hospital id sent by the client?",
 "Because clients are untrusted; a malicious user could send another hospital's id. Authority must come from the authenticated user record."),
("What clinical fields are hidden from patients?",
 "Operational/matching fields like HLA typing, PRA, crossmatch dates, serologies, neurologist assignments, and donor/brain-death workflow data."),
("How do you prevent a doctor from editing another hospital's patient?",
 "The patient isn't in their scoped queryset, so update/detail lookups return 404/403; foreign-key reassignment is also guarded."),
("Which roles must belong to a hospital?",
 "The hospital-staff roles (doctor, nurse, lab tech, radiologist, neurologist, hospital coordinator) require a hospital association."),
("How is MOH-only approval enforced?",
 "Match-approval routes require the MOH permission and set the approving MOH user server-side; staff cannot self-approve."),
("Where is permission logic centralized?",
 "In apps/common/permissions.py (classes) and apps/common/scoping.py (queryset helpers), so rules are consistent and reusable."),
("How do you test authorization?",
 "By calling endpoints as each role and asserting allowed/forbidden outcomes and that cross-hospital access is blocked."),
("What is the principle of least privilege here?",
 "Each role sees and does only what its job requires; patients see themselves, staff see their hospital, MOH sees the nation."),
("Can a neurologist approve a brain-death case they weren't assigned to?",
 "No — once two neurologists are assigned the assessment locks to those two users only."),
("How do you stop privilege escalation through provisioning paths?",
 "Public/self-service paths cannot create or activate staff-equivalent accounts; privileged user creation is restricted to authorized admin flows."),
("What happens if an unauthenticated user hits a protected endpoint?",
 "They get 401 Unauthorized because no valid token is present."),
("What happens if an authenticated user lacks the role?",
 "They get 403 Forbidden from the permission class."),
("How is the audit trail tied to authorization?",
 "Sensitive actions are logged with the acting user, providing accountability even for authorized actions."),
("Is the donor-card lookup public?",
 "No — the QR donor-card endpoint is restricted to clinical staff, while only aggregate/redacted data is public."),
],
"G. Security &amp; threat model": [
("Summarize your threat model.",
 "All client input is untrusted; the key assets are clinical records, accounts/tokens, and donor data; the key boundary is hospital vs national scope; categories are spoofing, tampering, info disclosure, DoS, and privilege escalation."),
("How do you protect against SQL injection?",
 "By using the Django ORM with parameterized queries and avoiding raw SQL on user input."),
("How do you protect against XSS?",
 "The API returns JSON; the React frontend escapes output by default, and we avoid injecting raw HTML."),
("How do you handle CSRF?",
 "The JSON API uses bearer tokens (not cookies) for auth, and CSRF-trusted origins are configured; CORS is restricted outside DEBUG."),
("How do you mitigate DoS?",
 "Per-scope throttling on public/sensitive endpoints, capped upload sizes (10MB), and offloading expensive AI/OCR work to background tasks."),
("How is sensitive data limited in responses?",
 "Serializers expose only whitelisted fields; public endpoints return aggregate/redacted data; patient views exclude operational clinical fields."),
("How are secrets managed?",
 "As environment variables/managed secrets (DB, JWT key, SMTP, AI keys, metrics token); never committed or printed."),
("How is the metrics endpoint protected?",
 "Non-loopback requests must present a METRICS_SCRAPE_TOKEN, so monitoring data isn't publicly readable."),
("What is the risk with file uploads and how do you handle it?",
 "Large or malicious files; mitigated by size caps, background processing, and validating/limiting accepted content."),
("How do you prevent over-posting / mass assignment?",
 "Serializers whitelist writable fields and mark read-only ones, so clients can't set fields like role or hospital."),
("What logging precautions protect privacy?",
 "Avoid logging secrets/PII and tokens; server logs use structured logging without sensitive payloads."),
("How is transport secured?",
 "TLS/HTTPS is handled by the deployment platform; tokens and data travel encrypted."),
("What is the biggest privilege-escalation risk and your mitigation?",
 "Broken hospital scoping or MOH-only bypass; mitigated by server-side scoping in every queryset and MOH-only permission checks."),
("How do you ensure public endpoints don't leak data?",
 "They return only aggregates or redacted info (stats, FAQ, awareness), never patient identifiers or national operational data."),
("How would you respond to a suspected token leak?",
 "Rotate the signing key (invalidating tokens), force re-login, and review the audit trail for misuse."),
("Are there password strength rules?",
 "Django password validators can be enabled; in development they're relaxed, and enabling them is a noted hardening step."),
("How do you prevent enumeration on signup/verification?",
 "By throttling and returning generic responses so attackers can't probe which emails exist."),
("How does the audit trail support security?",
 "It's an immutable record of sensitive actions enabling forensic review and alerting on anomalies."),
("What is defense in depth in your app?",
 "Multiple layers: authentication, role permissions, queryset scoping, object-level checks, serializer whitelisting, throttling, and auditing."),
("How do you keep dependencies secure?",
 "Pin versions, monitor for vulnerabilities, and update; a dependency-audit/security-scan process can be run."),
],
"H. Celery, Redis &amp; background tasks": [
("Why do you need Celery at all?",
 "To run slow or scheduled work (AI/OCR, notifications, timers) without blocking the API request/response cycle."),
("What is the broker and what is the result backend?",
 "Redis is both: the broker holds the job queue, the result backend stores task outcomes."),
("What does Celery Beat do that the worker doesn't?",
 "Beat is the scheduler that decides when periodic tasks run; the worker actually executes the tasks."),
("Explain the cold-ischemia tick task.",
 "tick_cold_ischemia runs every 60 seconds, decrements each active match's remaining window, and emits warnings at 50% and 20% remaining, deduplicated so each threshold fires once."),
("How do you avoid sending duplicate warnings?",
 "By tracking which thresholds already fired for a match, so the per-minute ticker emits each warning at most once."),
("What happens if a Celery worker crashes mid-task?",
 "Depending on acknowledgement settings the job can be retried; idempotent task design prevents double effects."),
("How are tasks made idempotent?",
 "By using get_or_create / status checks so re-running a task doesn't duplicate data (as in the seed and warning logic)."),
("How does the API hand work to Celery?",
 "It calls task.delay()/apply_async, which serializes the job to Redis; the worker consumes it asynchronously."),
("What is task concurrency?",
 "The worker runs multiple processes (prefork) to handle several tasks in parallel."),
("How do you schedule a new periodic task?",
 "Add it to CELERY_BEAT_SCHEDULE with an interval/crontab; Beat will enqueue it on schedule."),
("Why not run OCR/AI synchronously in the request?",
 "It's slow and resource-heavy; doing it inline would block the request, risk timeouts, and enable DoS."),
("How do you monitor background tasks?",
 "Through worker logs, task results, and metrics; failures surface in logs and alerting."),
("What happens if Redis is down?",
 "New async jobs can't be queued and cached sessions are affected; the API's synchronous paths still work against Postgres."),
("How do you test Celery tasks?",
 "Call the task function directly in tests (eager mode) and assert its database/notification effects."),
("What other background jobs exist?",
 "Document/patient-file generation (OCR/AI extraction), notification delivery, and monitoring/canary tasks in staging."),
],
"I. Documents, OCR, AI &amp; RAG": [
("Walk through the document processing pipeline.",
 "Upload to Document &rarr; background OCR/AI extraction &rarr; ExtractedField rows with confidence &rarr; optional Patient updates &rarr; low-confidence items flagged for human review."),
("Which AI provider do you use and how?",
 "Anthropic Claude via a configured AI gateway (base URL + API key from env); images are sent with a strict structured-output (JSON schema) prompt."),
("Why a strict JSON-schema prompt?",
 "To get reliable, parseable structured output instead of free text, so fields map cleanly to the database."),
("How do you handle OCR uncertainty?",
 "Each extracted field carries a confidence score; values below ~0.75 are flagged so a clinician verifies them rather than trusting them silently."),
("What is RAG and why use it?",
 "Retrieval-Augmented Generation: retrieve the most relevant chunks of a patient's records and give them to the LLM so answers are grounded in that patient's actual documents."),
("How does your RAG retrieval work?",
 "Report text is chunked (~200 words) and embedded with S-PubMedBERT (768-dim) into pgvector; a question is embedded and the top-k nearest chunks (filtered by patient) are retrieved via cosine distance."),
("Why S-PubMedBERT specifically?",
 "It's tuned on biomedical text, producing embeddings that capture clinical semantics better than a general model."),
("How do you keep RAG answers scoped to one patient?",
 "Chunk retrieval is filtered by patient_id, so the model only ever sees that patient's content."),
("What are the risks of using an LLM on medical data?",
 "Hallucination and privacy; mitigated by grounding in retrieved records, confidence flagging, human verification, and not exposing data beyond scope."),
("Where do the AI credentials come from?",
 "From environment variables for the AI gateway; if they're missing the feature degrades gracefully with an explicit 'unavailable' error."),
("How do PDFs get processed?",
 "They're converted to images (pdf2image) and OCR'd, or sent to the vision model, then parsed into fields."),
("What image formats are supported?",
 "The common ones the vision model accepts (JPEG, PNG, GIF, WEBP)."),
("How do you prevent the AI step from blocking users?",
 "It runs as a Celery background task, so the upload returns immediately and processing happens asynchronously."),
("How is extracted data tied back to the patient?",
 "ExtractedField rows reference the Document (which references the Patient); demographics/labs can update the Patient model."),
("What happens if AI extraction fails?",
 "The document is marked failed and the error is surfaced; nothing silently corrupts the record."),
],
"J. Matching, allocation &amp; clinical workflows": [
("How are donors matched to recipients?",
 "Through allocation scoring per organ (kidney/liver) over the waiting list, constrained by ABO blood-type compatibility, producing ranked candidates."),
("What is MELD and where is it used?",
 "A liver-disease severity score computed from labs (e.g. bilirubin, creatinine, INR) used to prioritize liver candidates."),
("How is kidney allocation scored?",
 "Using kidney-specific scoring inputs (e.g. donor quality factors and recipient factors) to rank compatible candidates."),
("How is blood-type compatibility enforced?",
 "ABO compatibility logic filters the candidate list so only compatible recipients are ranked."),
("Describe the match lifecycle.",
 "proposed &rarr; awaiting MOH &rarr; awaiting family &rarr; approved, with MOH approval gating progression to procurement."),
("Why must MOH approve matches?",
 "It's the national oversight control ensuring fairness and policy compliance; hospital staff cannot self-approve."),
("What is the brain-death confirmation protocol?",
 "Two distinct neurologists plus a passing apnea test are required for completion, reflecting Jordan's two-neurologist rule."),
("Why require two different neurologists?",
 "To prevent a single point of error or abuse in an irreversible, high-stakes determination."),
("How does the living-donor workflow work?",
 "An application leads to a medical workup and approval steps (including MOH/JCOT-D approval) before donation proceeds."),
("What is cold-ischemia time and why track it?",
 "The time an organ is preserved outside the body; viability degrades with time, so the system counts down and warns before it runs out."),
("When do cold-ischemia warnings fire?",
 "At 50% and 20% of the remaining window, via the per-minute Beat task."),
("How are family consent forms handled?",
 "There's an endpoint to generate consent forms as part of the donor pathway."),
("What is the waiting list and who sees it?",
 "A ranked list of recipients by organ need; MOH sees it nationally and hospitals see their relevant entries."),
("How do you prevent tampering with clinical state transitions?",
 "Only authorized roles can trigger transitions (e.g. MOH for approvals, assigned neurologists for brain death), enforced server-side."),
("How is donor_status advanced?",
 "Through controlled actions that move it along the defined state machine, each gated by role and recorded in the audit trail."),
("What inputs drive the allocation score?",
 "Clinical labs and donor/recipient factors stored on the waiting-list entry and donor records."),
("How do you ensure allocation is reproducible?",
 "Scoring is deterministic given the same inputs, computed by allocation logic rather than ad hoc decisions."),
("What if two recipients tie on score?",
 "Tie-breaking uses defined secondary criteria (e.g. urgency/wait time) consistent with allocation policy."),
("How is a match connected to a real procurement?",
 "After approval the match proceeds to procurement; the cold-ischemia timer tracks the organ from that point."),
("Can a hospital see another hospital's donor?",
 "Coordination data is governed by the same scoping rules; nationwide visibility is an MOH function."),
],
"K. API design &amp; endpoints": [
("How is the API organized?",
 "RESTfully under /api/v1/, grouped by domain: auth, patients, records, coordination, portal, surveillance, users, history, metrics."),
("Which endpoints are public?",
 "Login, signup, hospitals list, and portal routes (register, verify, stats, FAQ, awareness)."),
("Which endpoints are privileged?",
 "User management, history/audit, metrics, and MOH-only coordination/approval and surveillance routes."),
("How does a patient fetch their dashboard data?",
 "Through /api/v1/patients/my/* endpoints (profile, history, labs, vitals, hospitals, relatives), all self-scoped."),
("How do you upload a document?",
 "POST to /api/v1/records/documents/ with the file; extraction then runs in the background."),
("How does the clinical Q&amp;A endpoint work?",
 "POST /api/v1/records/ask/ runs the RAG pipeline for the given patient and question."),
("How is the donor card looked up?",
 "GET /api/v1/portal/card/&lt;qr_token&gt;, restricted to clinical staff."),
("How are list endpoints kept safe?",
 "They're scoped by role/hospital and paginated, and only return whitelisted fields."),
("How do you return aggregate public stats without leaking data?",
 "The stats endpoint computes counts/aggregates only, never per-patient detail."),
("What HTTP methods map to what actions?",
 "GET reads, POST creates, PATCH/PUT updates, DELETE removes — following REST conventions via DRF viewsets."),
("How is input validated at the API edge?",
 "Serializers validate types, required fields, and business rules before any database write."),
("How would a client handle an expired token mid-session?",
 "It receives 401, calls auth/refresh for a new access token, and retries the request."),
("How is the awareness content kept fast?",
 "It's cached (about 15 minutes) since it's public and changes rarely."),
("How do you document the API?",
 "Through consistent REST structure and serializers; an OpenAPI/schema can be generated from DRF."),
("Why version the API from day one?",
 "So breaking changes can ship under a new version without forcing all clients to update at once."),
],
"L. Notifications, audit &amp; surveillance": [
("How does the notification system work?",
 "Events create NotificationLog entries that transition logged &rarr; sent &rarr; read, decoupling event creation from delivery."),
("What triggers notifications?",
 "Workflow events such as a match proposed by MOH or cold-ischemia threshold warnings."),
("How are emails sent?",
 "Via SMTP (e.g. Gmail) for activation and notifications, configured by environment variables."),
("What is the audit trail and why immutable?",
 "An append-only record of sensitive actions; immutability ensures it can be trusted for forensic/compliance review."),
("What does the surveillance module track?",
 "Hospital readiness snapshots (ICU beds, blood supply) and outbreak alerts that can affect transplant safety."),
("What are the AI health insights?",
 "AI-generated summaries over surveillance data to support public-health decision-making."),
("Who can read the audit history?",
 "It's a privileged surface restricted to authorized (e.g. MOH/admin) roles."),
("How do metrics fit in?",
 "A Prometheus endpoint exposes counters/gauges; Grafana visualizes them and Alertmanager can alert on anomalies."),
("How do you avoid leaking PII in notifications?",
 "Notifications reference events and minimal context, avoiding sensitive payloads where possible."),
("What are the canary tasks for?",
 "Staging tasks that intentionally exercise the alerting pipeline to verify monitoring works end to end."),
("How is a readiness snapshot produced?",
 "Periodic/recorded counts per hospital stored as HospitalReadinessSnapshot rows."),
("Why separate notifications from the action that caused them?",
 "So delivery failures don't break the core action and notifications can be retried independently."),
],
"M. Testing, deployment, DevOps &amp; performance": [
("How do you run the project locally?",
 "Via workflows that start the Django API, Celery worker, Celery Beat, Redis, and the Vite frontend."),
("How is the database migrated on deploy?",
 "By running Django migrations as part of the release/post-merge setup."),
("How do you handle environment differences (dev vs prod)?",
 "settings.py branches on DEBUG and reads environment variables, so behavior (CORS, keys, hosts) differs safely per environment."),
("How would you scale the API under load?",
 "Run multiple stateless API instances behind a load balancer (JWT makes this easy) and scale Celery workers separately."),
("What are your main performance levers?",
 "Query optimization (select_related/prefetch), pagination, caching public content, indexes, and offloading heavy work to Celery."),
("How do you monitor production health?",
 "Prometheus metrics + Grafana dashboards, plus application and worker logs."),
("How do you test the backend?",
 "Unit tests for logic and DRF API tests for endpoints, including role-based authorization and scoping tests."),
("What is your CI approach?",
 "Linting/build/test workflows (with some CI config managed via the repo) to validate changes."),
("How do you handle database backups?",
 "The managed Postgres provides backups/snapshots; durable data lives only there."),
("How do you ensure zero-downtime-ish deploys?",
 "Additive migrations and stateless API instances allow rolling updates."),
("How do you debug a failing production request?",
 "Inspect structured logs and metrics, reproduce with the same inputs, and trace through the request lifecycle."),
("How is the frontend served relative to the API?",
 "A reverse proxy routes by path; the SPA calls the API via relative URLs so it works in both dev and prod."),
("What is the role of the edge proxy in development?",
 "It routes preview traffic to the right service; it's primarily a development-facing component."),
("How would you add caching to an expensive endpoint?",
 "Cache the computed response in Redis with a TTL and invalidate on relevant writes."),
("How do you keep tests fast and reliable?",
 "Run Celery eagerly, use a test database, and isolate external calls (AI/SMTP) with mocks."),
],
"N. Tricky / 'gotcha' defense questions": [
("If you trust JWT claims, why re-check the role server-side?",
 "Because authorization must reflect the current user record; we derive role/hospital from the DB on each request rather than trusting potentially stale or forged token data."),
("A patient changes the hospital id in a request — what happens?",
 "Nothing harmful: the server ignores client-supplied scope and uses the authenticated user's record, so they still only see themselves."),
("Why store embeddings in Postgres instead of a dedicated vector DB?",
 "pgvector keeps one database to operate, supports transactional consistency with the records, and is sufficient for per-patient retrieval at this scale."),
("What happens if the AI gateway is down?",
 "Extraction/insights degrade gracefully with an explicit 'unavailable' error; core clinical workflows still function."),
("Why 12-hour access tokens and not shorter?",
 "A pragmatic balance for clinical shifts; shorter would mean more refreshes, longer would widen the leak window — refresh tokens and rotation mitigate the risk."),
("How do you stop a low-confidence OCR value from harming care?",
 "It's flagged for human verification rather than silently written as authoritative, keeping a clinician in the loop."),
("Could two neurologists collude to fake brain death?",
 "The system enforces process (two distinct users, apnea test, audit trail); it raises the bar and records accountability, though it can't replace clinical ethics."),
("Why is the metrics endpoint token-protected but stats public?",
 "Metrics expose internal operational detail; public stats are aggregate and non-sensitive by design."),
("What's the difference between authentication failing and authorization failing?",
 "Authentication failure returns 401 (we don't know who you are); authorization failure returns 403 (we know you, but you're not allowed)."),
("How do you guarantee a doctor can't read a patient from another hospital even by guessing IDs?",
 "Object lookups come from a hospital-scoped queryset and detail views assert same-hospital ownership, so unknown IDs simply aren't found."),
("Why use Celery for a 1-minute timer instead of a cron job?",
 "Beat integrates with the app, shares code/models, and the worker already provides retries, logging, and idempotency."),
("What single change would most improve security posture today?",
 "Enabling password-strength validators and adding refresh-token rotation/blacklisting for immediate revocation."),
],
}

qnum = 1
for section, items in QA.items():
    story.append(Paragraph(section, H2))
    for q, a in items:
        story.append(Paragraph("Q%d. %s" % (qnum, q), QSTYLE))
        story.append(Paragraph("A. " + a, ASTYLE))
        qnum += 1

total = qnum - 1
story.insert(  # put a count note right after the Part 3 intro
    len(story) - 2 * total - len(QA),  # rough; not critical
    Spacer(1, 0))

# Closing
story.append(Spacer(1, 8))
story.append(HRFlowable(width="100%", thickness=1, color=ACCENT, spaceAfter=6))
story.append(Paragraph("This guide contains %d defense questions with model answers across %d themes. "
                       "Tip: practice answering aloud, and be ready to point to the specific app/model/view "
                       "that implements each behavior." % (total, len(QA)), SMALL))


def footer(canvas, doc):
    canvas.saveState()
    canvas.setFont("Helvetica", 7.5)
    canvas.setFillColor(SUB)
    canvas.drawString(20 * mm, 12 * mm, "JUMP — Backend Deep Dive & Defense Questions")
    canvas.drawRightString(190 * mm, 12 * mm, "Page %d" % doc.page)
    canvas.restoreState()


doc = SimpleDocTemplate(
    OUT, pagesize=A4,
    leftMargin=18 * mm, rightMargin=18 * mm, topMargin=16 * mm, bottomMargin=18 * mm,
    title="JUMP Backend Deep Dive & Defense Questions",
)
doc.build(story, onFirstPage=footer, onLaterPages=footer)
print("wrote", OUT, "with", total, "questions")
