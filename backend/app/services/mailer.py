"""Tiny e-mail sender. With SMTP_HOST set it sends real e-mail; without it the message is printed in the backend terminal
("console" delivery) so the whole sign-up flow still works on a laptop with no mail server."""
import smtplib
import ssl
from email.message import EmailMessage
from typing import Literal

from ..config import settings


class MailError(Exception):
    """The SMTP server refused or could not be reached."""


def smtp_configured() -> bool:
    return bool(settings.smtp_host)


def send(to: str, subject: str, body: str) -> Literal["email", "console"]:
    if not smtp_configured():
        print(f"\n[GLT mail - SMTP not configured, printing instead]\n  To: {to}\n  Subject: {subject}\n  {body.strip()}\n", flush=True)
        return "console"
    msg = EmailMessage()
    msg["From"] = settings.smtp_from or settings.smtp_user or "no-reply@localhost"
    msg["To"] = to
    msg["Subject"] = subject
    msg.set_content(body)
    try:
        if settings.smtp_security == "ssl":
            server: smtplib.SMTP = smtplib.SMTP_SSL(settings.smtp_host, settings.smtp_port, timeout=15, context=ssl.create_default_context())
        else:
            server = smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=15)
        with server:
            if settings.smtp_security == "starttls":
                server.starttls(context=ssl.create_default_context())
            if settings.smtp_user:
                server.login(settings.smtp_user, settings.smtp_password)
            server.send_message(msg)
    except (OSError, smtplib.SMTPException) as exc:
        raise MailError(str(exc)) from exc
    return "email"


def link_base(request) -> str | None:
    """Address used inside e-mailed links. PUBLIC_URL wins. Without it, a request that itself came in on localhost / 127.0.0.1 (a local install)
    may use its own address: a spoofed Host of 127.0.0.1 only produces a link that opens on the victim's own machine, so it is safe. Any other
    host with real e-mail configured gets None (refused) rather than trusting the Host header."""
    if settings.public_url:
        return settings.public_url
    host = (request.url.hostname or "").lower()
    if host in ("localhost", "127.0.0.1", "::1") or not smtp_configured():
        return str(request.base_url).rstrip("/")
    return None
