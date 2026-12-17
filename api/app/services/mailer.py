import asyncio
import logging
import smtplib
from email.message import EmailMessage

from ..config import settings

log = logging.getLogger("mailer")


def _send_sync(to: str, subject: str, body: str):
    msg = EmailMessage()
    msg["From"], msg["To"], msg["Subject"] = settings.mail_from, to, subject
    msg.set_content(body)
    with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=15) as s:
        s.starttls()
        if settings.smtp_user:
            s.login(settings.smtp_user, settings.smtp_password)
        s.send_message(msg)


async def send(to: str, subject: str, body: str) -> None:
    if not settings.smtp_host:  # dev mode: no provider configured, print instead
        log.warning("EMAIL (not sent, SMTP_HOST empty) to=%s subject=%s\n%s", to, subject, body)
        return
    await asyncio.to_thread(_send_sync, to, subject, body)
