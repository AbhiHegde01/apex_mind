"""Email delivery via SMTP (Gmail app password works for free)."""
from __future__ import annotations

import asyncio
import smtplib
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText

from ..config import settings


def _send(to: str, subject: str, html: str, text: str) -> None:
    msg = MIMEMultipart("alternative")
    msg["Subject"] = subject
    msg["From"] = settings.email_from or settings.smtp_user
    msg["To"] = to
    msg.attach(MIMEText(text, "plain", "utf-8"))
    msg.attach(MIMEText(html, "html", "utf-8"))
    with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=30) as s:
        s.starttls()
        s.login(settings.smtp_user, settings.smtp_password)
        s.sendmail(msg["From"], [to], msg.as_string())


async def send_email(to: str, subject: str, html: str, text: str = "") -> tuple[bool, str]:
    if not (settings.smtp_user and settings.smtp_password):
        return False, "SMTP not configured (set SMTP_USER / SMTP_PASSWORD in backend/.env)"
    if not to:
        return False, "No recipient email in profile"
    try:
        await asyncio.to_thread(_send, to, subject, html, text or subject)
        return True, f"Sent to {to}"
    except Exception as e:
        return False, f"SMTP error: {e}"
