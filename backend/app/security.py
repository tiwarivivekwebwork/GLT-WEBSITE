import hashlib
import secrets
import uuid
from dataclasses import dataclass
from datetime import timedelta, timezone

import bcrypt
import jwt
from fastapi import Depends, Header, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from . import db as database
from .config import settings

bearer = HTTPBearer(auto_error=False)


def client_ip(request) -> str:
    """The caller's network address. X-Forwarded-For is only believed when TRUST_PROXY=true (otherwise anyone could fake it)."""
    if settings.trust_proxy:
        fwd = request.headers.get("x-forwarded-for", "").split(",")[0].strip()
        if fwd:
            return fwd
    return request.client.host if request.client else "unknown"


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode()


def verify_password(password: str, hashed: str) -> bool:
    try:
        return bcrypt.checkpw(password.encode(), hashed.encode())
    except ValueError:
        return False


MAX_PASSWORD_BYTES = 72  # bcrypt only reads the first 72 bytes (and refuses longer input), so longer passwords are rejected up front


def ensure_password_ok(password: str) -> None:
    if len(password) < 8:
        raise HTTPException(status_code=422, detail="Password must be at least 8 characters.")
    if len(password.encode()) > MAX_PASSWORD_BYTES:
        raise HTTPException(status_code=422, detail="Password is too long (72 bytes at most — about 72 characters for plain English text).")


def make_token(user: dict) -> str:
    now = database.now()
    payload = {"sub": str(user["_id"]), "role": user["role"], "iat": now.timestamp(), "exp": now + timedelta(days=settings.jwt_days)}
    return jwt.encode(payload, settings.jwt_secret, algorithm="HS256")


def current_user(creds: HTTPAuthorizationCredentials | None = Depends(bearer)) -> dict:
    if creds is None:
        raise HTTPException(status_code=401, detail="Missing or invalid authorization header")
    try:
        payload = jwt.decode(creds.credentials, settings.jwt_secret, algorithms=["HS256"])
    except jwt.PyJWTError:
        raise HTTPException(status_code=401, detail="Invalid or expired token")
    user = database.users.find_one({"_id": database.oid(payload["sub"])})
    if not user:
        raise HTTPException(status_code=401, detail="Account no longer exists")
    if user.get("suspended"):
        raise HTTPException(status_code=403, detail="Your account has been suspended. Please contact support.")
    changed = user.get("password_changed_at")
    if changed:  # a password change or reset signs out every session that started before it
        changed_ts = (changed if changed.tzinfo else changed.replace(tzinfo=timezone.utc)).timestamp()
        if float(payload.get("iat", 0)) < changed_ts:
            raise HTTPException(status_code=401, detail="Your password was changed. Please sign in again.")
    return user


def optional_user(creds: HTTPAuthorizationCredentials | None = Depends(bearer)) -> dict | None:
    """The signed-in user, or None for visitors (and for any token that doesn't check out)."""
    if creds is None:
        return None
    try:
        return current_user(creds)
    except HTTPException:
        return None


def require_role(role: str):
    def checker(user: dict = Depends(current_user)) -> dict:
        if user["role"] != role:
            raise HTTPException(status_code=403, detail="You do not have access to this resource")
        return user

    return checker


def require_verified_advocate(user: dict = Depends(require_role("advocate"))) -> dict:
    """Advocate features that touch clients, money or seals are locked until KYC is verified."""
    status = user.get("kyc_status", "not_submitted")
    if status != "verified":
        messages = {
            "not_submitted": "Complete your KYC verification to unlock this feature.",
            "pending": "Your KYC is under review. This feature unlocks once you are verified.",
            "rejected": "Your KYC was rejected. Please re-submit your details in the Verification section.",
        }
        raise HTTPException(status_code=403, detail=messages.get(status, "KYC verification required."))
    return user


def require_advocate_translator(user: dict = Depends(require_verified_advocate)) -> dict:
    """Cases, leads and drafting are legal-practice tools: only Advocate Translators (enrolled advocates) get them."""
    from . import pricing

    if pricing.provider_of(user) != "advocate_translator":
        raise HTTPException(status_code=403, detail="This tool is available to Advocate Translator accounts only.")
    return user


# ---------- Administrator session ----------
# Completely separate from customer / advocate accounts. The administrator trades the secret ADMIN_KEY (from .env) for a
# short-lived token signed with a *different* secret, so a customer's or advocate's token can never open an admin route,
# and changing ADMIN_KEY instantly signs every admin out.
ADMIN_AUTH_MESSAGE = "Your admin session has expired or is invalid. Please sign in again."


def _admin_secret() -> str:
    return hashlib.sha256(f"glt-admin|{settings.jwt_secret}|{settings.admin_key}".encode()).hexdigest()


def admin_key_matches(candidate: str) -> bool:
    return bool(settings.admin_key) and secrets.compare_digest((candidate or "").encode(), settings.admin_key.encode())


@dataclass
class AdminPrincipal:
    """Who is behind an admin request. `via` is 'account' (a named admin) or 'key' (the break-glass ADMIN_KEY)."""
    id: str | None
    name: str
    email: str | None
    role: str          # super_admin | admin
    via: str
    scope: str = "full"  # 'setup' = signed in but must still change the temporary password / enrol an authenticator

    @property
    def is_super(self) -> bool:
        return self.role == "super_admin"


def make_admin_token(admin: dict | None = None, scope: str = "full") -> str:
    """A session token. With no `admin` this is the key sign-in (break-glass); otherwise it belongs to that named account."""
    now = database.now()
    payload = {"typ": "admin", "sub": str(admin["_id"]) if admin else "key", "role": admin["role"] if admin else "super_admin", "scope": scope,
               "jti": uuid.uuid4().hex, "iat": now, "iatf": now.timestamp(), "exp": now + timedelta(seconds=settings.admin_session_seconds)}
    return jwt.encode(payload, _admin_secret(), algorithm="HS256")


def _principal(creds: HTTPAuthorizationCredentials | None, x_admin_key: str | None, allow_setup: bool) -> AdminPrincipal:
    from .services import admin_accounts as accounts

    if not settings.admin_key and not accounts.any_accounts():
        raise HTTPException(503, "Admin review is disabled. Set ADMIN_KEY in .env and restart to enable it.")
    if creds is not None:
        try:
            payload = jwt.decode(creds.credentials, _admin_secret(), algorithms=["HS256"], options={"require": ["exp"]})
        except jwt.PyJWTError:
            raise HTTPException(401, ADMIN_AUTH_MESSAGE)
        if payload.get("typ") != "admin":
            raise HTTPException(401, ADMIN_AUTH_MESSAGE)
        sub = payload.get("sub")
        if sub in ("key", "admin"):          # ("admin" = tokens issued before accounts existed)
            if not accounts.key_login_allowed():
                raise HTTPException(401, ADMIN_AUTH_MESSAGE)
            return AdminPrincipal(None, "Admin key", None, accounts.SUPER, "key")
        try:
            admin = database.admins.find_one({"_id": database.oid(sub)})
        except HTTPException:
            admin = None
        if not admin or not admin.get("active", True):
            raise HTTPException(401, ADMIN_AUTH_MESSAGE)          # a deactivated admin loses access immediately
        valid_after = admin.get("sessions_valid_after")
        if valid_after and float(payload.get("iatf", 0)) < (valid_after if valid_after.tzinfo else valid_after.replace(tzinfo=timezone.utc)).timestamp():
            raise HTTPException(401, ADMIN_AUTH_MESSAGE)          # password changed / reset: older sessions are gone
        scope = payload.get("scope", "full")
        if scope != "full" and not allow_setup:
            raise HTTPException(403, "Finish setting up your account first: choose a new password and add the authenticator app.")
        return AdminPrincipal(str(admin["_id"]), admin["name"], admin["email"], admin["role"], "account", scope)
    if x_admin_key is not None:
        if not accounts.key_login_allowed() or not admin_key_matches(x_admin_key):
            raise HTTPException(401, "Invalid admin key")
        return AdminPrincipal(None, "Admin key", None, accounts.SUPER, "key")
    raise HTTPException(401, "Admin sign-in required.")


def require_admin(creds: HTTPAuthorizationCredentials | None = Depends(bearer), x_admin_key: str | None = Header(default=None)) -> AdminPrincipal:
    """Any signed-in administrator (admin or super admin) who has finished account setup.
    The raw key in an X-Admin-Key header still works (while key sign-in is allowed), for scripts and the /docs page."""
    return _principal(creds, x_admin_key, allow_setup=False)


def admin_any_scope(creds: HTTPAuthorizationCredentials | None = Depends(bearer), x_admin_key: str | None = Header(default=None)) -> AdminPrincipal:
    """Like require_admin, but also lets someone who still has to finish setup in (used by the password / authenticator pages only)."""
    return _principal(creds, x_admin_key, allow_setup=True)


def require_super(admin: AdminPrincipal = Depends(require_admin)) -> AdminPrincipal:
    if not admin.is_super:
        raise HTTPException(403, "Only the super admin can do this.")
    return admin
