"""Transactional email helpers for the JUMP platform.

All helpers fail soft: any SMTP/connection error is swallowed and reported via
the return value so request handlers never 500 because an email could not be
delivered. Whether mail is actually sent depends on the configured backend
(see EMAIL_* in settings).
"""
from __future__ import annotations

import logging

from django.conf import settings
from django.core.mail import EmailMultiAlternatives
from django.utils.html import escape

logger = logging.getLogger(__name__)

_BRAND = "JUMP — Jordanian Unified Medical Platform"


def _wrap(title: str, inner_html: str) -> str:
    """Wrap body HTML in a neutral, email-client-safe shell."""
    return f"""\
<!DOCTYPE html>
<html>
  <body style="margin:0;padding:0;background:#0b1220;font-family:Arial,Helvetica,sans-serif;">
    <table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background:#0b1220;padding:32px 0;">
      <tr><td align="center">
        <table role="presentation" width="560" cellpadding="0" cellspacing="0"
               style="background:#111a2e;border:1px solid #1f2c47;border-radius:16px;overflow:hidden;">
          <tr><td style="background:#0e7c5a;padding:20px 28px;">
            <span style="color:#ffffff;font-size:18px;font-weight:bold;letter-spacing:.5px;">JUMP</span>
            <span style="color:#bfe9d8;font-size:12px;"> &nbsp;Jordanian Unified Medical Platform</span>
          </td></tr>
          <tr><td style="padding:28px;">
            <h1 style="margin:0 0 16px;color:#eaf1ff;font-size:20px;">{escape(title)}</h1>
            {inner_html}
          </td></tr>
          <tr><td style="padding:18px 28px;border-top:1px solid #1f2c47;">
            <p style="margin:0;color:#6b7a99;font-size:11px;line-height:1.5;">
              This is an automated message from {escape(_BRAND)}. Please do not reply.
            </p>
          </td></tr>
        </table>
      </td></tr>
    </table>
  </body>
</html>"""


def send_verification_email(*, to_email: str, full_name: str,
                            activation_url: str) -> bool:
    """Email a one-time account-activation link to the registrant.

    No credentials are included — the link proves mailbox ownership and
    activates the account. Returns True if handed to the backend without error.
    """
    subject = "Verify your email address — JUMP"
    text = (
        f"Dear {full_name},\n\n"
        "Thank you for registering with JUMP. Please verify your email address "
        "by clicking the link below to activate your account:\n\n"
        f"  {activation_url}\n\n"
        "This link expires in 72 hours. If you did not register, you can ignore "
        "this message.\n"
    )
    inner = f"""\
      <p style="color:#c3cee3;font-size:14px;line-height:1.6;">Dear {escape(full_name)},</p>
      <p style="color:#c3cee3;font-size:14px;line-height:1.6;">
        Thank you for registering with JUMP. Click the button below to verify
        your email address and activate your account.
      </p>
      <p style="margin:24px 0;">
        <a href="{escape(activation_url)}"
           style="display:inline-block;background:#0e7c5a;color:#ffffff;text-decoration:none;
                  padding:12px 22px;border-radius:10px;font-size:14px;font-weight:bold;">
          Verify email address
        </a>
      </p>
      <p style="color:#6b7a99;font-size:12px;line-height:1.6;">
        This link expires in 72 hours. If you did not register for a JUMP account,
        you can safely ignore this message.
      </p>
    """
    return _send(subject, text, _wrap(subject, inner), [to_email])


def send_donor_certificate_email(*, to_email: str, full_name: str,
                                 pdf_bytes: bytes, filename: str = "donor-certificate.pdf") -> bool:
    """Email the generated donor certificate PDF to the donor's address."""
    subject = "Your JUMP organ donor certificate"
    text = (
        f"Dear {full_name},\n\n"
        "Thank you for registering as an organ donor with JUMP. "
        "Your official donor certificate is attached to this email.\n\n"
        "Please keep it for your records and inform your family of your decision.\n"
    )
    inner = f"""\
      <p style="color:#c3cee3;font-size:14px;line-height:1.6;">Dear {escape(full_name)},</p>
      <p style="color:#c3cee3;font-size:14px;line-height:1.6;">
        Thank you for registering as an organ donor with JUMP. Your official donor
        certificate is attached to this email as a PDF.
      </p>
      <p style="color:#c3cee3;font-size:14px;line-height:1.6;">
        Please keep it for your records and inform your family of your decision —
        family consent remains important in Jordan.
      </p>
    """
    return _send(subject, text, _wrap(subject, inner), [to_email],
                 attachment=(filename, pdf_bytes, "application/pdf"))


def _send(subject, text_body, html_body, recipients, attachment=None) -> bool:
    try:
        msg = EmailMultiAlternatives(
            subject=subject,
            body=text_body,
            from_email=settings.DEFAULT_FROM_EMAIL,
            to=recipients,
        )
        msg.attach_alternative(html_body, "text/html")
        if attachment is not None:
            msg.attach(*attachment)
        msg.send(fail_silently=False)
        return True
    except Exception:
        logger.exception("Failed to send email %r to %r", subject, recipients)
        return False
