"""Administrator accounts: roles, authenticator-app codes (TOTP, RFC 6238), temporary passwords and the named audit trail.

Roles
* ``super_admin`` — exactly ONE. Sees everything (all pages, every admin's activity) and manages the admin accounts.
* ``admin``       — day-to-day work: reviews KYC, looks up users / orders / payments / jobs, suspends accounts, re-opens stuck jobs.
The ADMIN_KEY from .env creates the first super admin and works as a break-glass sign-in only when ADMIN_KEY_LOGIN=true.
"""
import base64
import hashlib
import hmac
import secrets
import struct
import time

from .. import db as database
from ..config import settings

SUPER, ADMIN = "super_admin", "admin"
ROLES = (SUPER, ADMIN)
ROLE_LABEL = {SUPER: "Super admin", ADMIN: "Admin"}
TEMP_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz23456789"   # no look-alike characters (0/O, 1/l/I)


# ---------- accounts ----------
def super_admin():
    return database.admins.find_one({"role": SUPER})


def any_accounts() -> bool:
    return database.admins.count_documents({}, limit=1) > 0


def key_login_allowed() -> bool:
    """The ADMIN_KEY can sign in only while no super admin exists yet, or when the owner switched it on (ADMIN_KEY_LOGIN=true)."""
    return bool(settings.admin_key) and (settings.admin_key_login or super_admin() is None)


def temp_password() -> str:
    return "".join(secrets.choice(TEMP_ALPHABET) for _ in range(14))


def public(a: dict) -> dict:
    return {"id": str(a["_id"]), "name": a["name"], "email": a["email"], "role": a["role"], "role_label": ROLE_LABEL[a["role"]], "active": bool(a.get("active", True)),
            "totp_enabled": bool(a.get("totp_enabled")), "must_change_password": bool(a.get("must_change_password")),
            "created_at": database.serialize({"x": a.get("created_at")})["x"], "last_login_at": database.serialize({"x": a.get("last_login_at")})["x"],
            "created_by": a.get("created_by_name")}


def setup_needed(a: dict) -> str | None:
    """What this admin must still do before getting in: 'password' (temporary password), '2fa' (no authenticator yet) or None."""
    if a.get("must_change_password"):
        return "password"
    if settings.admin_require_2fa and not a.get("totp_enabled"):
        return "2fa"
    return None


# ---------- authenticator codes ----------
def _fernet():
    from cryptography.fernet import Fernet

    return Fernet(base64.urlsafe_b64encode(hashlib.sha256(f"glt-admin-totp|{settings.jwt_secret}".encode()).digest()))


def seal(secret: str) -> str:
    return _fernet().encrypt(secret.encode()).decode()


def unseal(token: str) -> str:
    return _fernet().decrypt(token.encode()).decode()


def new_secret() -> str:
    return base64.b32encode(secrets.token_bytes(20)).decode().rstrip("=")


def code_at(secret: str, counter: int) -> str:
    key = base64.b32decode(secret + "=" * (-len(secret) % 8))
    digest = hmac.new(key, struct.pack(">Q", counter), hashlib.sha1).digest()
    off = digest[-1] & 0x0F
    return f"{(struct.unpack('>I', digest[off:off + 4])[0] & 0x7FFFFFFF) % 1_000_000:06d}"


def verify_code(secret: str, code: str, now: float | None = None) -> int | None:
    """The 30-second step the code belongs to (±1 step for clock drift), or None. The caller remembers the step so a code can't be used twice."""
    code = (code or "").strip().replace(" ", "")
    if not (code.isdigit() and len(code) == 6):
        return None
    step = int((now if now is not None else time.time()) // 30)
    for s in (step, step - 1, step + 1):
        if hmac.compare_digest(code_at(secret, s), code):
            return s
    return None


def otp_uri(email: str, secret: str) -> str:
    from urllib.parse import quote

    return f"otpauth://totp/GLT%20Admin:{quote(email)}?secret={secret}&issuer=GLT%20Admin&digits=6&period=30"


def qr_svg(uri: str) -> str | None:
    try:
        import segno

        return segno.make(uri, error="m").svg_inline(scale=5, border=2, dark="#0b1f4d")
    except Exception:  # noqa: BLE001 - the secret is also shown as text, so the QR is a convenience only
        return None


# ---------- named audit trail ----------
def audit(actor, action: str, *, target_type: str = "", target_id: str = "", target_label: str = "", ip: str | None = None, **detail) -> None:
    """Every admin action, with WHO did it. `actor` is the session principal (see security.AdminPrincipal)."""
    database.admin_audit.insert_one({
        "at": database.now(), "action": action, "actor_id": getattr(actor, "id", None), "actor_name": getattr(actor, "name", "—"),
        "actor_role": getattr(actor, "role", None), "via": getattr(actor, "via", None), "target_type": target_type, "target_id": target_id,
        "target_label": target_label[:120], "ip": ip, "detail": {k: v for k, v in detail.items() if v is not None},
    })
    from . import activity   # the same action also goes to the activity log, so Logs shows administrative actions too (never passwords or secrets)
    activity.log("admin", f"{getattr(actor, 'name', 'Admin')}: {action.replace('_', ' ')}{(' → ' + target_label) if target_label else ''}", "info", user=getattr(actor, "id", None), role=getattr(actor, "role", "admin"),
                 ip=ip, event=f"admin_{action}", target_type=target_type or None, target_id=target_id or None, request_id=target_id if target_type in ("job",) else None)
