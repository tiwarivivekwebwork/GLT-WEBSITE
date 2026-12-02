"""Activity log: one place that records what the backend is doing, for the admin's Logs page.

Entries live in the `activity_logs` collection (Mongo deletes them after LOG_RETENTION_DAYS) and, optionally, in a rotating text
file. Logging must NEVER break the app: every function here swallows its own errors.

What is stored: request method, route (with ids as placeholders, no query string), status, duration, signed-in user id and role,
a masked network address, and event details such as token counts. What is NEVER stored: passwords, tokens, card data, request or
response bodies, document or translation text.
"""
import ipaddress
import logging
import logging.handlers
import re
import traceback

from .. import db as database
from ..config import settings

KINDS = ("request", "translation", "payment", "auth", "security", "error", "system", "admin")
LEVELS = ("info", "warn", "error")
_file_logger = logging.getLogger("glt.activity")
_file_ready = False


def mask_ip(raw: str | None) -> str | None:
    """Keep enough of the address to spot abuse, not enough to identify a household: 203.0.113.x / 2001:db8:1:2::"""
    if not raw:
        return None
    try:
        addr = ipaddress.ip_address(raw)
    except ValueError:
        return raw[:40]
    if addr.version == 4:
        return ".".join(str(addr).split(".")[:3]) + ".x"
    return ":".join(addr.exploded.split(":")[:4]) + "::"


def _setup_file() -> None:
    global _file_ready
    if _file_ready or not settings.log_to_file:
        return
    _file_ready = True
    try:
        folder = settings.upload_dir.parent / "logs"
        folder.mkdir(parents=True, exist_ok=True)
        handler = logging.handlers.RotatingFileHandler(folder / "glt-activity.log", maxBytes=5_000_000, backupCount=5, encoding="utf-8")
        handler.setFormatter(logging.Formatter("%(asctime)s %(message)s"))
        _file_logger.addHandler(handler)
        _file_logger.setLevel(logging.INFO)
        _file_logger.propagate = False
    except OSError:
        pass


def _clean(value):
    """Keep meta small and JSON-safe."""
    if isinstance(value, (int, float, bool)) or value is None:
        return value
    if isinstance(value, dict):
        return {str(k)[:40]: _clean(v) for k, v in list(value.items())[:20]}
    if isinstance(value, (list, tuple)):
        return [_clean(v) for v in list(value)[:20]]
    return str(value)[:300]


def log(kind: str, message: str, level: str = "info", *, user=None, role: str | None = None, ip: str | None = None,
        method: str | None = None, path: str | None = None, status: int | None = None, ms: float | None = None, **meta) -> None:
    try:
        event, request_id = meta.get("event"), meta.get("request_id") or meta.get("job_id")   # activity type + the transaction id, kept as real fields so they can be filtered
        doc = {"at": database.now(), "kind": kind if kind in KINDS else "system", "level": level if level in LEVELS else "info", "event": event, "request_id": str(request_id) if request_id else None,
               "message": str(message)[:500], "user": str(user) if user else None, "role": role, "ip": mask_ip(ip),
               "method": method, "path": path, "status": status, "ms": round(ms, 1) if ms is not None else None,
               "meta": _clean(meta) if meta else None}
        database.activity_logs.insert_one(doc)
        _setup_file()
        if _file_ready:
            _file_logger.info("%s %-5s %s %s", doc["kind"], doc["level"], doc["message"], f"[{status} {ms:.0f}ms]" if status and ms is not None else "")
    except Exception:  # noqa: BLE001 - logging must never take the app down
        logging.getLogger("glt").debug("activity log failed", exc_info=True)


def describe_exception(exc: BaseException) -> dict:
    """Type, message and the last few frames (file:line only — no variable values) of an unhandled error."""
    frames = traceback.extract_tb(exc.__traceback__)[-4:]
    return {"error_type": type(exc).__name__, "error": re.sub(r"\s+", " ", str(exc))[:300],
            "where": [f"{f.filename.split('app/')[-1]}:{f.lineno} in {f.name}" for f in frames]}


def account_tag(email: str | None) -> str | None:
    """A short keyed hash of an e-mail address: lets the admin see that the SAME account is being attacked, without storing the address."""
    import hashlib, hmac

    if not email:
        return None
    return hmac.new(settings.jwt_secret.encode(), email.strip().lower().encode(), hashlib.sha256).hexdigest()[:12]


def ip_tag(ip: str | None) -> str | None:
    import hashlib, hmac

    return hmac.new(settings.jwt_secret.encode(), (ip or "").encode(), hashlib.sha256).hexdigest()[:12] if ip else None


def security(event: str, message: str, level: str = "warn", **kw) -> None:
    """A security-relevant event (failed sign-in, blocked attempt, admin action…) for admin → Logs → Security.
    Never pass passwords, tokens or e-mail addresses: use account_tag() for the account."""
    log("security", message, level, event=event, **kw)
