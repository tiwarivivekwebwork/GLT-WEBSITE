import hashlib
import secrets
import uuid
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


def make_admin_token() -> str:
    now = database.now()
    payload = {"typ": "admin", "sub": "admin", "jti": uuid.uuid4().hex, "iat": now, "exp": now + timedelta(seconds=settings.admin_session_seconds)}
    return jwt.encode(payload, _admin_secret(), algorithm="HS256")


def require_admin(creds: HTTPAuthorizationCredentials | None = Depends(bearer), x_admin_key: str | None = Header(default=None)) -> str:
    """Admin routes accept the session token from POST /api/admin/login (Authorization: Bearer ...).
    The raw key in an X-Admin-Key header still works too, for scripts and the /docs page."""
    if not settings.admin_key:
        raise HTTPException(503, "Admin review is disabled. Set ADMIN_KEY in .env and restart to enable it.")
    if creds is not None:
        try:
            payload = jwt.decode(creds.credentials, _admin_secret(), algorithms=["HS256"], options={"require": ["exp"]})
        except jwt.PyJWTError:
            raise HTTPException(401, ADMIN_AUTH_MESSAGE)
        if payload.get("typ") != "admin":
            raise HTTPException(401, ADMIN_AUTH_MESSAGE)
        return "admin"
    if x_admin_key is not None:
        if not admin_key_matches(x_admin_key):
            raise HTTPException(401, "Invalid admin key")
        return "admin"
    raise HTTPException(401, "Admin sign-in required.")
