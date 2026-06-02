"""Generate the JUMP test-accounts + architecture PDF."""
from reportlab.lib.pagesizes import A4
from reportlab.lib import colors
from reportlab.lib.units import mm
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.enums import TA_LEFT
from reportlab.platypus import (
    SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, HRFlowable,
)

OUT = "exports/JUMP_Test_Accounts_and_Architecture.pdf"

# Brand-ish palette (dark accents on white for print legibility)
INK = colors.HexColor("#0F172A")
SUB = colors.HexColor("#475569")
ACCENT = colors.HexColor("#0E7C66")
ACCENT_BG = colors.HexColor("#E6F4F0")
LINE = colors.HexColor("#CBD5E1")
HEAD_BG = colors.HexColor("#0F172A")
ZEBRA = colors.HexColor("#F1F5F9")

styles = getSampleStyleSheet()
H1 = ParagraphStyle("H1", parent=styles["Heading1"], textColor=INK,
                    fontSize=22, leading=26, spaceAfter=2)
SUBTITLE = ParagraphStyle("SUBTITLE", parent=styles["Normal"], textColor=SUB,
                          fontSize=10.5, leading=14, spaceAfter=6)
H2 = ParagraphStyle("H2", parent=styles["Heading2"], textColor=ACCENT,
                    fontSize=14, leading=18, spaceBefore=14, spaceAfter=6)
BODY = ParagraphStyle("BODY", parent=styles["Normal"], textColor=INK,
                      fontSize=10, leading=15, alignment=TA_LEFT, spaceAfter=6)
SMALL = ParagraphStyle("SMALL", parent=styles["Normal"], textColor=SUB,
                       fontSize=8.5, leading=12)
CELL = ParagraphStyle("CELL", parent=styles["Normal"], textColor=INK,
                      fontSize=9, leading=12)
CELL_H = ParagraphStyle("CELL_H", parent=styles["Normal"], textColor=colors.white,
                        fontSize=9, leading=12, fontName="Helvetica-Bold")
MONO = ParagraphStyle("MONO", parent=styles["Normal"], textColor=INK,
                      fontSize=9, leading=12, fontName="Courier-Bold")
NOTE = ParagraphStyle("NOTE", parent=styles["Normal"], textColor=INK,
                      fontSize=9, leading=13)


def p(text, style=CELL):
    return Paragraph(text, style)


story = []

# ---- Header ----
story.append(Paragraph("JUMP — Test Accounts &amp; System Architecture", H1))
story.append(Paragraph(
    "Jordanian Unified Medical Platform for organ transplant coordination. "
    "This document lists demo logins for every user role and explains how the "
    "system's parts communicate.", SUBTITLE))
story.append(HRFlowable(width="100%", thickness=1.2, color=ACCENT, spaceAfter=8))

# ---- Login banner ----
banner = Table(
    [[p("Shared demo password for every account below:", CELL),
      p("JumpDemo!2026", MONO)]],
    colWidths=[110 * mm, 60 * mm])
banner.setStyle(TableStyle([
    ("BACKGROUND", (0, 0), (-1, -1), ACCENT_BG),
    ("BOX", (0, 0), (-1, -1), 0.6, ACCENT),
    ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
    ("LEFTPADDING", (0, 0), (-1, -1), 8),
    ("TOPPADDING", (0, 0), (-1, -1), 7),
    ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
]))
story.append(banner)
story.append(Spacer(1, 4))

# ---- Accounts table ----
story.append(Paragraph("Test accounts by user role", H2))

rows = [
    ["Role", "Email", "What this user can do"],
    ["Patient", "patient@jump.jo",
     "Sees <b>only their own</b> record: health overview, clinical summary, "
     "lab results, vitals, relatives, hospital visits. Read-only."],
    ["Doctor", "doctor@jump.jo",
     "Hospital clinician. Manages patients &amp; records at <b>their own hospital</b>, "
     "views charts, updates clinical information."],
    ["Nurse", "layla.mansour@jump.jo",
     "Hospital staff supporting patient care and records at their hospital."],
    ["Lab Technician", "lab@jump.jo",
     "Enters and manages lab results and documents at their hospital."],
    ["Radiologist", "hala.khasawneh@jump.jo",
     "Handles imaging-related records at their hospital."],
    ["Neurologist", "omar.haddad@jump.jo",
     "Provides specialist input, including brain-death assessments."],
    ["Hospital Coordinator", "khaled.awad@jump.jo",
     "Transplant coordinator for <b>one hospital</b> — manages that hospital's "
     "donor and transplant workflow."],
    ["Ministry of Health (MOH)", "moh@jump.jo",
     "<b>Nationwide oversight.</b> Sees across all hospitals, approves matches, "
     "runs national coordination and surveillance."],
]

data = [[p(rows[0][0], CELL_H), p(rows[0][1], CELL_H), p(rows[0][2], CELL_H)]]
for r in rows[1:]:
    data.append([p("<b>%s</b>" % r[0], CELL), p(r[1], MONO), p(r[2], CELL)])

tbl = Table(data, colWidths=[36 * mm, 46 * mm, 88 * mm], repeatRows=1)
ts = [
    ("BACKGROUND", (0, 0), (-1, 0), HEAD_BG),
    ("GRID", (0, 0), (-1, -1), 0.4, LINE),
    ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
    ("LEFTPADDING", (0, 0), (-1, -1), 6),
    ("RIGHTPADDING", (0, 0), (-1, -1), 6),
    ("TOPPADDING", (0, 0), (-1, -1), 6),
    ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
]
for i in range(1, len(data)):
    if i % 2 == 0:
        ts.append(("BACKGROUND", (0, i), (-1, i), ZEBRA))
tbl.setStyle(TableStyle(ts))
story.append(tbl)
story.append(Spacer(1, 4))
story.append(Paragraph(
    "Key security rule: hospital staff only see <b>their own hospital's</b> data; "
    "only the MOH sees nationwide. Patients only ever see themselves.", SMALL))

# ---- Architecture ----
story.append(Paragraph("How the system is built", H2))
story.append(Paragraph(
    "Think of the platform as a restaurant. Each part has one job:", BODY))

parts = [
    ("Web app (Django API)",
     "The kitchen + waiter. The brain of the system. It receives every request, "
     "checks who you are and what you're allowed to see, applies all medical and "
     "security rules, reads/writes the database, and returns answers."),
    ("Frontend (Vite / React)",
     "The dining room and menu — what people see and click in the browser. "
     "It only displays things; it asks the web app for all real data."),
    ("Database (Postgres)",
     "The filing cabinet. The permanent, secure store for patients, donors, "
     "records, accounts, and match decisions. Its storage volume keeps data safe "
     "across restarts."),
    ("Redis",
     "The order-ticket rail. A very fast scratchpad where the app posts background "
     "jobs and stores short-lived data."),
    ("Celery worker",
     "The back-of-house prep cook. Does slow, heavy jobs in the background "
     "(reading uploaded documents, sending notifications) so the app stays fast."),
    ("Celery Beat",
     "The alarm clock. Triggers recurring jobs on a schedule (e.g. the transplant "
     "cold-ischemia countdown, periodic health checks). It decides <b>when</b>; "
     "the worker does the work."),
]
pdata = [[p("<b>%s</b>" % name, CELL), p(desc, CELL)] for name, desc in parts]
ptbl = Table(pdata, colWidths=[44 * mm, 126 * mm])
ptbl.setStyle(TableStyle([
    ("GRID", (0, 0), (-1, -1), 0.4, LINE),
    ("VALIGN", (0, 0), (-1, -1), "TOP"),
    ("LEFTPADDING", (0, 0), (-1, -1), 6),
    ("RIGHTPADDING", (0, 0), (-1, -1), 6),
    ("TOPPADDING", (0, 0), (-1, -1), 6),
    ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
    ("BACKGROUND", (0, 0), (0, -1), ZEBRA),
]))
story.append(ptbl)

# ---- Communication flows ----
story.append(Paragraph("How the parts communicate", H2))

flows = [
    ("1. A user opens a screen",
     "The browser loads the <b>Frontend (Vite/React)</b>. The frontend then calls "
     "the <b>Web app (Django API)</b> over HTTPS to fetch the data it needs."),
    ("2. The web app authenticates &amp; authorizes",
     "The web app verifies the user's login token, determines their role and "
     "hospital, and enforces what they're allowed to see before doing anything."),
    ("3. Reading / writing data",
     "For normal requests, the web app queries or updates <b>Postgres</b> directly "
     "and returns the result to the frontend, which renders it."),
    ("4. Slow or heavy work is offloaded",
     "Instead of making the user wait, the web app drops a job onto <b>Redis</b>. "
     "A <b>Celery worker</b> picks the job off Redis, does the work, and writes "
     "results back to <b>Postgres</b>."),
    ("5. Scheduled work runs on a timer",
     "<b>Celery Beat</b> wakes up on a schedule and posts recurring jobs to "
     "<b>Redis</b>; the same <b>Celery worker</b> picks them up and runs them "
     "(e.g. the cold-ischemia countdown ticks every minute)."),
]
for title, desc in flows:
    story.append(Paragraph("<b>%s</b>" % title, NOTE))
    story.append(Paragraph(desc, BODY))

story.append(Spacer(1, 2))
story.append(Paragraph("At a glance", NOTE))
story.append(Paragraph(
    "Browser &rarr; Frontend (Vite) &rarr; Web app (Django API) &rarr; Postgres "
    "(storage).<br/>"
    "For background work: Web app &rarr; Redis (queue) &rarr; Celery worker &rarr; "
    "Postgres.<br/>"
    "On a schedule: Celery Beat &rarr; Redis &rarr; Celery worker.", BODY))

# ---- Caveat ----
story.append(Spacer(1, 6))
caveat = Table([[p(
    "<b>Note:</b> These demo passwords were set directly for testing. If the "
    "database is ever wiped and re-seeded from scratch, the passwords (and the "
    "patient's linked record, relatives, and vitals) would need to be set up "
    "again.", NOTE)]], colWidths=[170 * mm])
caveat.setStyle(TableStyle([
    ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#FFF7ED")),
    ("BOX", (0, 0), (-1, -1), 0.6, colors.HexColor("#F59E0B")),
    ("LEFTPADDING", (0, 0), (-1, -1), 8),
    ("RIGHTPADDING", (0, 0), (-1, -1), 8),
    ("TOPPADDING", (0, 0), (-1, -1), 7),
    ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
]))
story.append(caveat)


def footer(canvas, doc):
    canvas.saveState()
    canvas.setFont("Helvetica", 7.5)
    canvas.setFillColor(SUB)
    canvas.drawString(20 * mm, 12 * mm, "JUMP — Test Accounts & System Architecture")
    canvas.drawRightString(190 * mm, 12 * mm, "Page %d" % doc.page)
    canvas.restoreState()


doc = SimpleDocTemplate(
    OUT, pagesize=A4,
    leftMargin=20 * mm, rightMargin=20 * mm,
    topMargin=18 * mm, bottomMargin=18 * mm,
    title="JUMP Test Accounts & System Architecture",
)
doc.build(story, onFirstPage=footer, onLaterPages=footer)
print("wrote", OUT)
