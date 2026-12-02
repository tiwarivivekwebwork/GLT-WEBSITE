"""In-app notices (and, when SMTP is configured, e-mail) for customers and translators: assignments and progress.
Sending a notice must never break the action that caused it, so every function here swallows its own errors."""
import logging

from .. import db as database
from . import activity, mailer

log = logging.getLogger("glt.notify")


def notify(user_id, title: str, body: str = "", *, kind: str = "info", job_id=None, request_id=None, email: bool = True) -> None:
    try:
        if not user_id:
            return
        database.notifications.insert_one({"user_id": user_id, "kind": kind, "title": title[:120], "body": body[:400], "job_id": str(job_id) if job_id else None,
                                           "request_id": str(request_id) if request_id else None, "read": False, "created_at": database.now()})
        if email and mailer.smtp_configured():   # real e-mail only when a mail server is set up (otherwise the in-app notice is enough)
            u = database.users.find_one({"_id": user_id}, {"email": 1})
            if u and u.get("email"):
                try:
                    mailer.send(u["email"], f"GLT: {title}", f"{body}\n\nOpen your Global Legal Translations account to see the details.")
                except mailer.MailError:
                    log.warning("Could not e-mail a notification")
    except Exception:  # noqa: BLE001
        log.debug("notify failed", exc_info=True)


def public(n: dict) -> dict:
    return {"id": str(n["_id"]), "kind": n.get("kind"), "title": n["title"], "body": n.get("body", ""), "job_id": n.get("job_id"),
            "read": bool(n.get("read")), "created_at": database.serialize({"d": n["created_at"]})["d"]}
