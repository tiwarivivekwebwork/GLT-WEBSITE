"""Helpers for e-mail-verified sign-up: disposable-address screening and one-time codes (stored only as an HMAC)."""
import hashlib
import hmac
import secrets
from datetime import datetime, timezone

from ..config import settings

# Throw-away mailbox providers. Not exhaustive — it stops the common ones; extend it as you see abuse.
DISPOSABLE_DOMAINS = {
    "mailinator.com", "guerrillamail.com", "guerrillamail.net", "guerrillamail.org", "guerrillamail.biz", "sharklasers.com", "grr.la",
    "10minutemail.com", "10minutemail.net", "20minutemail.com", "tempmail.com", "temp-mail.org", "temp-mail.io", "tempmail.net",
    "tempmailo.com", "throwawaymail.com", "yopmail.com", "yopmail.net", "yopmail.fr", "getnada.com", "nada.email", "trashmail.com",
    "trashmail.net", "trashmail.de", "dispostable.com", "maildrop.cc", "mailnesia.com", "mintemail.com", "mytemp.email",
    "fakeinbox.com", "fakemail.net", "emailondeck.com", "spamgourmet.com", "spam4.me", "mailcatch.com", "moakt.com", "mohmal.com",
    "burnermail.io", "inboxkitten.com", "tempinbox.com", "tmpmail.org", "tmpmail.net", "discard.email", "discardmail.com",
    "armyspy.com", "cuvox.de", "dayrep.com", "einrot.com", "fleckens.hu", "gustr.com", "jourrapide.com", "rhyta.com", "superrito.com",
    "teleworm.us", "mailsac.com", "tempr.email", "emailfake.com", "crazymailing.com", "linshiyouxiang.net", "33mail.com", "anonaddy.me",
}


def is_disposable(email: str) -> bool:
    domain = email.rsplit("@", 1)[-1].lower()
    return any(domain == d or domain.endswith("." + d) for d in DISPOSABLE_DOMAINS)


def new_code() -> str:
    return f"{secrets.randbelow(1_000_000):06d}"


def hash_code(email: str, code: str) -> str:
    return hmac.new(settings.jwt_secret.encode(), f"{email}:{code}".encode(), hashlib.sha256).hexdigest()


def code_matches(email: str, code: str, stored_hash: str) -> bool:
    return hmac.compare_digest(hash_code(email, (code or "").strip()), stored_hash)


def aware(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
