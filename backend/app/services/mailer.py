"""
mailer.py - Plain SMTP email (Dec 2026, Track A: Manthan Nimodiya)

One small sender on the standard library, so any SMTP provider works and there is no extra dependency.
Configured by the SMTP_* settings; when SMTP_HOST or SMTP_FROM is unset, nothing is sent and send() returns False.
"""

import smtplib
import ssl
from email.message import EmailMessage
from typing import Iterable, Optional

from app.core.config import settings
from app.core.logging import logger


def send(to: Iterable[str], subject: str, body: str, reply_to: Optional[str] = None) -> bool:
    """Sends one plain-text email. Returns True if the server accepted it; never raises."""
    recipients = [address for address in to if address]
    if not settings.email_enabled or not recipients:
        return False
    try:
        message = EmailMessage()
        message["From"] = settings.SMTP_FROM
        message["To"] = ", ".join(recipients)
        message["Subject"] = subject
        if reply_to:
            message["Reply-To"] = reply_to
        message.set_content(body)

        security = settings.SMTP_SECURITY.lower()
        if security == "ssl":
            server = smtplib.SMTP_SSL(settings.SMTP_HOST, settings.SMTP_PORT, timeout=settings.SMTP_TIMEOUT_S,
                                      context=ssl.create_default_context())
        else:
            server = smtplib.SMTP(settings.SMTP_HOST, settings.SMTP_PORT, timeout=settings.SMTP_TIMEOUT_S)
        with server:
            if security == "starttls":
                server.starttls(context=ssl.create_default_context())
            if settings.SMTP_USERNAME:
                server.login(settings.SMTP_USERNAME, settings.SMTP_PASSWORD)
            server.send_message(message)
        return True
    except Exception as exc:   # a mail problem must never break the request that triggered it
        # The error type and server reply only: no recipient or message content in the logs.
        logger.warning(f"Email not sent ({type(exc).__name__}): {exc}")
        return False
