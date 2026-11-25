"""Forgotten password: an e-mailed, single-use, time-limited link.

Security properties (each one is covered by a test):
* the response never reveals whether an e-mail address has an account;
* only a keyed hash of the token is stored, so a database leak does not give anyone a working link;
* a link works once, expires after RESET_TOKEN_MINUTES, and a newer link replaces older ones;
* resetting signs out every existing session and lifts a sign-in lockout (the owner proved they control the mailbox);
* requests are limited per account and per address; links are built from PUBLIC_URL, never from the Host header.
"""
import hashlib
import hmac
import secrets
from datetime import timedelta

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from .. import db as database
from .. import pricing
from ..config import settings
from ..security import client_ip, ensure_password_ok, hash_password, verify_password
from ..services import activity, mailer, signup

router = APIRouter(prefix="/api/auth", tags=["password reset"])


def _hash(token: str) -> str:
    return hmac.new(settings.jwt_secret.encode(), f"pwreset:{token}".encode(), hashlib.sha256).hexdigest()


def _base_url(request: Request) -> str | None:
    if settings.public_url:
        return settings.public_url
    if mailer.smtp_configured():
        return None                      # real e-mail but no PUBLIC_URL: refuse rather than trust the Host header
    return str(request.base_url).rstrip("/")   # local testing: the link is only printed in the backend terminal


def _status(rec: dict | None) -> str:
    if not rec:
        return "invalid"
    if rec.get("used"):
        return "used"
    if signup.aware(rec["expires_at"]) <= database.now():
        return "expired"
    return "valid"


MESSAGES = {
    "invalid": "This reset link isn't valid. It may have been copied incorrectly — please request a new one.",
    "expired": "This reset link has expired. For your security links only work for a short time — please request a new one.",
    "used": "This reset link has already been used or was replaced by a newer one. Please request a new one if you still need to reset your password.",
}


class ForgotBody(BaseModel):
    email: str = Field(max_length=254)


class ResetBody(BaseModel):
    token: str = Field(min_length=10, max_length=200)
    password: str = Field(max_length=200)


@router.post("/forgot-password")
def forgot_password(body: ForgotBody, request: Request):
    email = body.email.strip().lower()
    ip = client_ip(request)
    acct, ipt = activity.account_tag(email), activity.ip_tag(ip)
    hour_ago = database.now() - timedelta(hours=1)
    generic = {"ok": True, "expires_in_minutes": settings.reset_token_minutes,
               "message": f"If an account exists for that email, we've sent a link to reset the password. It works for {settings.reset_token_minutes} minutes."}
    if "@" not in email:
        raise HTTPException(422, "Please enter a valid email address.")
    if database.activity_logs.count_documents({"kind": "security", "meta.event": "password_reset_requested", "meta.ip_tag": ipt, "at": {"$gte": hour_ago}}) >= settings.reset_max_per_ip_hour:
        raise HTTPException(429, "Too many reset requests from this network. Please try again in an hour.")
    base = _base_url(request)
    if base is None:
        raise HTTPException(503, "Password reset by e-mail isn't set up on this server yet. Please contact support.")
    activity.security("password_reset_requested", "Password reset requested", ip=ip, account=acct, ip_tag=ipt)

    user = database.users.find_one({"email": email})
    if not user:
        return generic                  # same answer as for a real account
    if database.password_resets.count_documents({"user_id": user["_id"], "created_at": {"$gte": hour_ago}}) >= settings.reset_max_per_hour:
        return generic                  # silently ignored: don't let the form be used to flood someone's inbox

    token = secrets.token_urlsafe(32)
    now = database.now()
    database.password_resets.update_many({"user_id": user["_id"], "used": False}, {"$set": {"used": True, "superseded_at": now}})
    ttl = timedelta(minutes=settings.reset_token_minutes)
    database.password_resets.insert_one({"_id": _hash(token), "user_id": user["_id"], "created_at": now, "expires_at": now + ttl,
                                         "purge_at": now + ttl + timedelta(days=1), "used": False})
    link = f"{base}/reset-password?token={token}"
    try:
        mailer.send(email, "Reset your Global Legal Translations password",
                    f"Hello {user.get('name') or 'there'},\n\nWe received a request to reset your password. Open this link to choose a new one:\n\n{link}\n\n"
                    f"The link works once and expires in {settings.reset_token_minutes} minutes. If you didn't ask for this, you can ignore this email — your password stays the same.")
    except mailer.MailError:
        database.password_resets.delete_one({"_id": _hash(token)})
        activity.security("password_reset_mail_failed", "Could not send the password reset e-mail", "error", ip=ip, account=acct)
    return generic


@router.get("/reset-password/check")
def check_reset_token(token: str):
    """Lets the reset page say 'expired' or 'invalid' before the person types a new password."""
    rec = database.password_resets.find_one({"_id": _hash(token[:200])})
    status = _status(rec)
    out = {"status": status, "message": MESSAGES.get(status, "")}
    if status == "valid":
        out["minutes_left"] = max(1, int((signup.aware(rec["expires_at"]) - database.now()).total_seconds() // 60))
    return out


@router.post("/reset-password")
def reset_password(body: ResetBody, request: Request):
    ensure_password_ok(body.password)
    ip = client_ip(request)
    key = _hash(body.token)
    rec = database.password_resets.find_one({"_id": key})
    status = _status(rec)
    if status != "valid":
        activity.security("password_reset_rejected", f"Password reset refused ({status} link)", ip=ip, ip_tag=activity.ip_tag(ip))
        return JSONResponse(status_code=400, content={"detail": MESSAGES[status], "code": status})
    user = database.users.find_one({"_id": rec["user_id"]})
    if not user:
        return JSONResponse(status_code=400, content={"detail": MESSAGES["invalid"], "code": "invalid"})
    if verify_password(body.password, user["password_hash"]):
        raise HTTPException(422, "That is your current password. Please choose a different one.")   # the link is not used up
    now = database.now()
    # Claim the link atomically so two parallel submissions can't both win
    if not database.password_resets.find_one_and_update({"_id": key, "used": False, "expires_at": {"$gt": now}}, {"$set": {"used": True, "used_at": now}}):
        return JSONResponse(status_code=400, content={"detail": MESSAGES["used"], "code": "used"})
    database.users.update_one({"_id": user["_id"]}, {"$set": {"password_hash": hash_password(body.password), "password_changed_at": now, "lockout_cleared_at": now}})
    database.password_resets.update_many({"user_id": user["_id"], "used": False}, {"$set": {"used": True, "superseded_at": now}})
    activity.security("password_reset_completed", "Password was reset", "info", ip=ip, user=user["_id"], role=user["role"], account=activity.account_tag(user["email"]))
    try:
        mailer.send(user["email"], "Your Global Legal Translations password was changed",
                    f"Hello {user.get('name') or 'there'},\n\nYour password was just changed. If this was you, no action is needed.\n"
                    "If it wasn't, reset your password again straight away and contact support.")
    except mailer.MailError:
        pass                            # a mail outage must never undo the reset
    kind = "customer" if user["role"] == "customer" else pricing.provider_of(user)
    return {"ok": True, "portal": kind, "message": "Your password has been changed. Please sign in with your new password."}
