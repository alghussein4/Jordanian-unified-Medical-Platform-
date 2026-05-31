"""Organ-donor certificate PDF generation.

Produces a single-page A4 PDF certifying a verified donor pledge, including a
scannable QR code linking back to the donor card. Pure in-memory generation —
returns raw PDF bytes so the caller can email or stream it without touching the
filesystem.
"""
from __future__ import annotations

import io
from datetime import datetime

import qrcode
from django.conf import settings
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas

# Dark/brand palette — mirrors the platform's primary green on a deep navy.
_NAVY = colors.HexColor("#0b1220")
_PANEL = colors.HexColor("#111a2e")
_GREEN = colors.HexColor("#0e7c5a")
_GREEN_SOFT = colors.HexColor("#bfe9d8")
_INK = colors.HexColor("#eaf1ff")
_MUTED = colors.HexColor("#8aa0c6")
_BORDER = colors.HexColor("#1f2c47")


def _qr_image(data: str) -> ImageReader:
    qr = qrcode.QRCode(box_size=10, border=1)
    qr.add_data(data)
    qr.make(fit=True)
    img = qr.make_image(fill_color="#0b1220", back_color="#ffffff")
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    buf.seek(0)
    return ImageReader(buf)


def generate_donor_certificate(registration) -> bytes:
    """Render a donor certificate PDF for a DonorRegistration. Returns bytes."""
    width, height = A4
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)

    # Background
    c.setFillColor(_NAVY)
    c.rect(0, 0, width, height, fill=1, stroke=0)

    # Outer panel
    margin = 18 * mm
    panel_x = margin
    panel_y = margin
    panel_w = width - 2 * margin
    panel_h = height - 2 * margin
    c.setFillColor(_PANEL)
    c.setStrokeColor(_BORDER)
    c.setLineWidth(1.2)
    c.roundRect(panel_x, panel_y, panel_w, panel_h, 10, fill=1, stroke=1)

    # Header band
    band_h = 26 * mm
    c.setFillColor(_GREEN)
    c.roundRect(panel_x, panel_y + panel_h - band_h, panel_w, band_h, 10, fill=1, stroke=0)
    c.setFillColor(_PANEL)
    c.rect(panel_x, panel_y + panel_h - band_h, panel_w, 10, fill=1, stroke=0)
    c.setFillColor(_GREEN)
    c.rect(panel_x, panel_y + panel_h - band_h, panel_w, band_h - 10, fill=1, stroke=0)

    c.setFillColor(colors.white)
    c.setFont("Helvetica-Bold", 22)
    c.drawString(panel_x + 16 * mm, panel_y + panel_h - 17 * mm, "JUMP")
    c.setFont("Helvetica", 10)
    c.setFillColor(_GREEN_SOFT)
    c.drawString(panel_x + 36 * mm, panel_y + panel_h - 17 * mm,
                 "Jordanian Unified Medical Platform")

    # Title
    cx = width / 2
    c.setFillColor(_INK)
    c.setFont("Helvetica-Bold", 26)
    c.drawCentredString(cx, panel_y + panel_h - 50 * mm, "Certificate of Organ Donation")
    c.setFillColor(_MUTED)
    c.setFont("Helvetica", 11)
    c.drawCentredString(cx, panel_y + panel_h - 58 * mm,
                        "This certifies the voluntary organ-donation pledge of")

    # Donor name
    c.setFillColor(_GREEN_SOFT)
    c.setFont("Helvetica-Bold", 22)
    c.drawCentredString(cx, panel_y + panel_h - 74 * mm, registration.full_name or "—")

    # Divider
    c.setStrokeColor(_BORDER)
    c.setLineWidth(1)
    c.line(panel_x + 24 * mm, panel_y + panel_h - 82 * mm,
           panel_x + panel_w - 24 * mm, panel_y + panel_h - 82 * mm)

    # Details block
    organs = registration.organs_pledged or []
    organs_str = ", ".join(o.capitalize() for o in organs) if organs else "—"
    signed = registration.signed_at.strftime("%d %B %Y") if registration.signed_at else "—"
    nid = registration.national_id or ""
    nid_masked = ("•" * max(0, len(nid) - 4) + nid[-4:]) if nid else "—"

    rows = [
        ("Organs pledged", organs_str),
        ("National ID", nid_masked),
        ("Date of pledge", signed),
        ("Registration reference", f"JUMP-{registration.id:06d}"),
    ]
    ty = panel_y + panel_h - 96 * mm
    for label, value in rows:
        c.setFillColor(_MUTED)
        c.setFont("Helvetica", 10)
        c.drawString(panel_x + 24 * mm, ty, label.upper())
        c.setFillColor(_INK)
        c.setFont("Helvetica-Bold", 13)
        c.drawString(panel_x + 24 * mm, ty - 6 * mm, value)
        ty -= 16 * mm

    # QR code (links to donor card lookup)
    base = settings.FRONTEND_BASE_URL.rstrip("/")
    card_url = f"{base}/app/card/{registration.qr_token}"
    qr = _qr_image(card_url)
    qr_size = 34 * mm
    qr_x = panel_x + panel_w - 24 * mm - qr_size
    qr_y = panel_y + 30 * mm
    c.drawImage(qr, qr_x, qr_y, qr_size, qr_size, mask="auto")
    c.setFillColor(_MUTED)
    c.setFont("Helvetica", 8)
    c.drawCentredString(qr_x + qr_size / 2, qr_y - 5 * mm, "Scan to verify donor card")

    # Footer note
    c.setFillColor(_MUTED)
    c.setFont("Helvetica", 9)
    c.drawString(panel_x + 24 * mm, panel_y + 20 * mm,
                 "Issued under the Jordan Organ Transplant programme.")
    c.drawString(panel_x + 24 * mm, panel_y + 14 * mm,
                 f"Generated {datetime.now().strftime('%d %B %Y %H:%M')}  •  One donor can save up to 8 lives.")

    c.showPage()
    c.save()
    buf.seek(0)
    return buf.getvalue()
