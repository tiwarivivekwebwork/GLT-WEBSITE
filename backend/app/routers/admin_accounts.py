"""Administrator accounts: first-time setup, sign-in (password + authenticator code), own password / authenticator, and — for the
single super admin — creating and managing the other admins and reading the full audit trail."""
import hashlib
import hmac
import secrets
from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from pymongo.errors import DuplicateKeyError

from .. import db as database
from ..config import settings
from ..security import (AdminPrincipal, admin_any_scope, admin_key_matches, client_ip, ensure_password_ok, hash_password, make_admin_token,
                        require_admin, require_super, verify_password)
from ..services import activity, mailer, signup
from ..services import admin_accounts as accounts
from .admin import throttle

router = APIRouter(prefix="/api/admin", tags=["admin accounts"])
GENERIC_LOGIN_ERROR = "Incorrect email or password."


def _clean_name(name: str) -> str:
    name = " ".join((name or "").split())
    if not 2 <= len(name) <= 80:
        raise HTTPException(422, "Please enter the person's full name.")
    return name


def _clean_email(email: str) -> str:
    email = (email or "").strip().lower()
    if "@" not in email or len(email) > 254 or " " in email:
        raise HTTPException(422, "Please enter a valid email address.")
    return email


def _session(admin: dict) -> dict:
    need = accounts.setup_needed(admin)
    return {"token": make_admin_token(admin, "setup" if need else "full"), "admin": accounts.public(admin), "setup_required": need,
            "expires_in": settings.admin_session_seconds}


def _principal_of(admin: dict) -> AdminPrincipal:
    return AdminPrincipal(str(admin["_id"]), admin["name"], admin["email"], admin["role"], "account")


@router.get("/status")
def status():
    """Public: what the sign-in page should show (first-time setup, or sign-in; and whether the key option is offered)."""
    have_key = bool(settings.admin_key)
    return {"enabled": have_key or accounts.any_accounts(), "setup_required": have_key and accounts.super_admin() is None,
            "key_login": accounts.key_login_allowed(), "two_factor_required": settings.admin_require_2fa}


class SetupBody(BaseModel):
    key: str = Field(max_length=500)
    name: str = Field(max_length=120)
    email: str = Field(max_length=254)
    password: str = Field(max_length=200)


@router.post("/setup", status_code=201)
def setup(body: SetupBody, request: Request):
    """Creates THE super admin. Needs the ADMIN_KEY from .env, and works only while no super admin exists."""
    if not settings.admin_key:
        raise HTTPException(503, "Set ADMIN_KEY in .env and restart to create the first super admin.")
    ip = client_ip(request)
    if throttle.wait(ip):
        raise HTTPException(429, "Too many incorrect attempts. Please try again later.")
    if not admin_key_matches(body.key):
        throttle.failed(ip)
        activity.security("admin_setup_failed", "Super-admin setup refused: wrong key", ip=ip)
        raise HTTPException(401, "Invalid admin key")
    if accounts.super_admin():
        raise HTTPException(409, "A super admin already exists. Sign in with that account.")
    name, email = _clean_name(body.name), _clean_email(body.email)
    ensure_password_ok(body.password)
    doc = {"name": name, "email": email, "password_hash": hash_password(body.password), "role": accounts.SUPER, "active": True, "totp_enabled": False,
           "must_change_password": False, "created_at": database.now(), "created_by_name": "First-time setup"}
    try:
        doc["_id"] = database.admins.insert_one(doc).inserted_id
    except DuplicateKeyError:
        raise HTTPException(409, "That email already has an admin account.")
    throttle.succeeded(ip)
    accounts.audit(_principal_of(doc), "super_admin_created", target_type="admin", target_id=str(doc["_id"]), target_label=name, ip=ip)
    activity.security("admin_setup", "The super admin account was created", "info", ip=ip, role="admin")
    return {"ok": True, "message": "Super admin created. Sign in with your email and password — you'll be asked to add an authenticator app."}


class LoginBody(BaseModel):
    email: str = Field(max_length=254)
    password: str = Field(max_length=200)
    code: str | None = Field(default=None, max_length=12)


@router.post("/auth/login")
def login(body: LoginBody, request: Request):
    email = (body.email or "").strip().lower()
    ip, tag = client_ip(request), activity.account_tag(email)
    key = f"acct:{tag}"
    wait = max(throttle.wait(ip), throttle.wait(key))
    if wait:
        activity.security("admin_login_blocked", "Admin sign-in blocked: too many incorrect attempts", ip=ip, account=tag)
        raise HTTPException(429, f"Too many incorrect attempts. Please try again in {max(1, round(wait / 60))} minute(s).")

    def refuse(event: str, message: str, detail: str = GENERIC_LOGIN_ERROR):
        throttle.failed(ip); throttle.failed(key)
        activity.security(event, message, ip=ip, account=tag, role="admin")
        raise HTTPException(401, detail)

    admin = database.admins.find_one({"email": email})
    if not admin or not admin.get("active", True) or not verify_password(body.password, admin["password_hash"]):
        refuse("admin_login_failed", "Failed admin sign-in: credentials not accepted")
    if admin.get("totp_enabled"):
        if not body.code:
            return {"needs_code": True}
        step = accounts.verify_code(accounts.unseal(admin["totp_secret_enc"]), body.code)
        if step is None or step <= int(admin.get("last_totp_step", 0)):     # wrong, or a code that was already used
            refuse("admin_code_failed", "Failed admin sign-in: authenticator code not accepted", "That code isn't right, or it was already used. Wait for the next code and try again.")
        database.admins.update_one({"_id": admin["_id"]}, {"$set": {"last_totp_step": step}})
    throttle.succeeded(ip); throttle.succeeded(key)
    database.admins.update_one({"_id": admin["_id"]}, {"$set": {"last_login_at": database.now()}})
    out = _session(admin)
    activity.security("admin_login_ok", "Admin signed in", "info", ip=ip, account=tag, role="admin")
    if not out["setup_required"]:
        accounts.audit(_principal_of(admin), "login", ip=ip)
    return out


# ---------- Forgotten password (any admin account, including the super admin) ----------
# Same safeguards as the customer reset: e-mailed single-use link, keyed hash stored, short life, generic answer, rate limits, every session ended.
# The authenticator stays in force: an e-mailed link alone never lets anyone in. (A lost phone is the super admin's job to reset, or the server key's.)
# Tokens use their own hash prefix, so an admin link can't be used on the customer page or the other way round.
def _rhash(token: str) -> str:
    return hmac.new(settings.jwt_secret.encode(), f"adminpwreset:{token}".encode(), hashlib.sha256).hexdigest()


def _reset_status(rec: dict | None) -> str:
    if not rec or rec.get("scope") != "admin":
        return "invalid"
    if rec.get("used"):
        return "used"
    if signup.aware(rec["expires_at"]) <= database.now():
        return "expired"
    return "valid"


RESET_MESSAGES = {"invalid": "This reset link isn't valid. Please request a new one.", "expired": "This reset link has expired. Please request a new one.",
                  "used": "This reset link was already used or replaced by a newer one. Please request a new one if you still need it."}


class AdminForgotBody(BaseModel):
    email: str = Field(max_length=254)


@router.post("/auth/forgot-password")
def admin_forgot(body: AdminForgotBody, request: Request):
    email = _clean_email(body.email)
    ip = client_ip(request)
    tag, ipt = activity.account_tag(email), activity.ip_tag(ip)
    hour_ago = database.now() - timedelta(hours=1)
    generic = {"ok": True, "expires_in_minutes": settings.reset_token_minutes,
               "message": f"If an administrator account exists for that email, we've sent a link to reset the password. It works for {settings.reset_token_minutes} minutes."}
    if database.activity_logs.count_documents({"kind": "security", "meta.event": "admin_reset_requested", "meta.ip_tag": ipt, "at": {"$gte": hour_ago}}) >= settings.reset_max_per_ip_hour:
        raise HTTPException(429, "Too many reset requests from this network. Please try again in an hour.")
    base = mailer.link_base(request)
    if base is None:
        raise HTTPException(503, "Password reset by e-mail isn't set up on this server yet (PUBLIC_URL is missing). Ask the super admin, or use the server's admin key.")
    activity.security("admin_reset_requested", "Admin password reset requested", ip=ip, account=tag, ip_tag=ipt, role="admin")
    admin = database.admins.find_one({"email": email})
    if not admin or not admin.get("active", True):
        return generic
    if database.password_resets.count_documents({"user_id": admin["_id"], "scope": "admin", "created_at": {"$gte": hour_ago}}) >= settings.reset_max_per_hour:
        return generic
    token, now = secrets.token_urlsafe(32), database.now()
    ttl = timedelta(minutes=settings.reset_token_minutes)
    database.password_resets.update_many({"user_id": admin["_id"], "scope": "admin", "used": False}, {"$set": {"used": True, "superseded_at": now}})
    database.password_resets.insert_one({"_id": _rhash(token), "user_id": admin["_id"], "scope": "admin", "created_at": now, "expires_at": now + ttl, "purge_at": now + ttl + timedelta(days=1), "used": False})
    try:
        mailer.send(email, "Reset your GLT administrator password",
                    f"Hello {admin.get('name') or 'there'},\n\nWe received a request to reset your administrator password. Open this link to choose a new one:\n\n{base}/admin?reset={token}\n\n"
                    f"The link works once and expires in {settings.reset_token_minutes} minutes. You will still need your authenticator code to sign in. If you didn't ask for this, ignore this email — your password stays the same.")
    except mailer.MailError:
        database.password_resets.delete_one({"_id": _rhash(token)})
        activity.security("admin_reset_mail_failed", "Could not send the admin password reset e-mail", "error", ip=ip, account=tag, role="admin")
    return generic


@router.get("/auth/reset-password/check")
def admin_reset_check(token: str):
    rec = database.password_resets.find_one({"_id": _rhash(token[:200])})
    st = _reset_status(rec)
    out = {"status": st, "message": RESET_MESSAGES.get(st, "")}
    if st == "valid":
        out["minutes_left"] = max(1, int((signup.aware(rec["expires_at"]) - database.now()).total_seconds() // 60))
    return out


class AdminResetBody(BaseModel):
    token: str = Field(min_length=10, max_length=200)
    password: str = Field(max_length=200)


@router.post("/auth/reset-password")
def admin_reset(body: AdminResetBody, request: Request):
    ensure_password_ok(body.password)
    ip, key = client_ip(request), _rhash(body.token)
    rec = database.password_resets.find_one({"_id": key})
    st = _reset_status(rec)
    if st != "valid":
        activity.security("admin_reset_rejected", f"Admin password reset refused ({st} link)", ip=ip, ip_tag=activity.ip_tag(ip), role="admin")
        raise HTTPException(400, RESET_MESSAGES[st])
    admin = database.admins.find_one({"_id": rec["user_id"]})
    if not admin or not admin.get("active", True):
        raise HTTPException(400, RESET_MESSAGES["invalid"])
    if verify_password(body.password, admin["password_hash"]):
        raise HTTPException(422, "That is your current password. Please choose a different one.")
    now = database.now()
    if not database.password_resets.find_one_and_update({"_id": key, "used": False, "expires_at": {"$gt": now}}, {"$set": {"used": True, "used_at": now}}):
        raise HTTPException(400, RESET_MESSAGES["used"])
    database.admins.update_one({"_id": admin["_id"]}, {"$set": {"password_hash": hash_password(body.password), "must_change_password": False, "sessions_valid_after": now, "password_changed_at": now}})
    database.password_resets.update_many({"user_id": admin["_id"], "scope": "admin", "used": False}, {"$set": {"used": True, "superseded_at": now}})
    tag = activity.account_tag(admin["email"])
    throttle.succeeded(f"acct:{tag}")            # the owner proved they control the mailbox: lift a sign-in lockout
    activity.security("admin_reset_completed", "Admin password was reset by e-mail", "info", ip=ip, account=tag, role="admin")
    accounts.audit(_principal_of(admin), "password_reset_by_email", ip=ip)
    try:
        mailer.send(admin["email"], "Your GLT administrator password was changed", "Your administrator password was just changed. If this wasn't you, contact the super admin straight away.")
    except mailer.MailError:
        pass
    return {"ok": True, "message": "Your password has been changed. Sign in with the new password and your authenticator code."}


@router.get("/me")
def me(admin: AdminPrincipal = Depends(admin_any_scope)):
    if admin.via == "key":
        return {"id": None, "name": admin.name, "email": None, "role": admin.role, "role_label": accounts.ROLE_LABEL[admin.role], "via": "key", "setup_required": None,
                "totp_enabled": False, "active": True}
    doc = database.admins.find_one({"_id": database.oid(admin.id)})
    return {**accounts.public(doc), "via": "account", "setup_required": accounts.setup_needed(doc)}


def _account(admin: AdminPrincipal) -> dict:
    if admin.via != "account":
        raise HTTPException(400, "Signing in with the admin key has no personal password. Use an admin account.")
    return database.admins.find_one({"_id": database.oid(admin.id)})


class PasswordBody(BaseModel):
    current_password: str = Field(max_length=200)
    new_password: str = Field(max_length=200)


@router.post("/me/password")
def change_password(body: PasswordBody, request: Request, admin: AdminPrincipal = Depends(admin_any_scope)):
    doc = _account(admin)
    ip = client_ip(request)
    if not verify_password(body.current_password, doc["password_hash"]):
        activity.security("admin_password_change_failed", "Admin password change refused: wrong current password", ip=ip, role="admin")
        raise HTTPException(400, "Your current password isn't right.")
    ensure_password_ok(body.new_password)
    if verify_password(body.new_password, doc["password_hash"]):
        raise HTTPException(422, "The new password is the same as the current one.")
    now = database.now()
    database.admins.update_one({"_id": doc["_id"]}, {"$set": {"password_hash": hash_password(body.new_password), "must_change_password": False, "sessions_valid_after": now, "password_changed_at": now}})
    accounts.audit(admin, "password_changed", ip=ip)
    return _session(database.admins.find_one({"_id": doc["_id"]}))


@router.post("/me/2fa/begin")
def begin_2fa(admin: AdminPrincipal = Depends(admin_any_scope)):
    doc = _account(admin)
    if doc.get("totp_enabled"):
        raise HTTPException(409, "An authenticator app is already set up. Ask the super admin to reset it if you changed phones.")
    secret = accounts.new_secret()
    database.admins.update_one({"_id": doc["_id"]}, {"$set": {"totp_pending_enc": accounts.seal(secret)}})
    uri = accounts.otp_uri(doc["email"], secret)
    return {"secret": secret, "uri": uri, "qr_svg": accounts.qr_svg(uri)}


class CodeBody(BaseModel):
    code: str = Field(max_length=12)


@router.post("/me/2fa/confirm")
def confirm_2fa(body: CodeBody, request: Request, admin: AdminPrincipal = Depends(admin_any_scope)):
    doc = _account(admin)
    if not doc.get("totp_pending_enc"):
        raise HTTPException(409, "Start the authenticator setup first.")
    step = accounts.verify_code(accounts.unseal(doc["totp_pending_enc"]), body.code)
    if step is None:
        raise HTTPException(400, "That code isn't right. Check the code in your authenticator app and try again.")
    database.admins.update_one({"_id": doc["_id"]}, {"$set": {"totp_secret_enc": doc["totp_pending_enc"], "totp_enabled": True, "last_totp_step": step}, "$unset": {"totp_pending_enc": ""}})
    accounts.audit(admin, "two_factor_enabled", ip=client_ip(request))
    return _session(database.admins.find_one({"_id": doc["_id"]}))


# ---------- the super admin manages the other admins ----------
@router.get("/admins")
def list_admins(_: AdminPrincipal = Depends(require_super)):
    rows = list(database.admins.find({}).sort([("role", -1), ("created_at", 1)]))
    return {"admins": [accounts.public(a) for a in rows]}


class NewAdmin(BaseModel):
    name: str = Field(max_length=120)
    email: str = Field(max_length=254)


@router.post("/admins", status_code=201)
def create_admin(body: NewAdmin, request: Request, actor: AdminPrincipal = Depends(require_super)):
    """Always creates a plain admin (there is exactly one super admin). The temporary password is shown ONCE and must be changed at first sign-in."""
    name, email = _clean_name(body.name), _clean_email(body.email)
    temp = accounts.temp_password()
    doc = {"name": name, "email": email, "password_hash": hash_password(temp), "role": accounts.ADMIN, "active": True, "totp_enabled": False,
           "must_change_password": True, "created_at": database.now(), "created_by_name": actor.name}
    try:
        doc["_id"] = database.admins.insert_one(doc).inserted_id
    except DuplicateKeyError:
        raise HTTPException(409, "That email already has an admin account.")
    accounts.audit(actor, "admin_created", target_type="admin", target_id=str(doc["_id"]), target_label=name, ip=client_ip(request))
    return {"admin": accounts.public(doc), "temporary_password": temp,
            "message": "Share this temporary password privately. It is shown only once; they must choose a new one and add an authenticator app at first sign-in."}


def _other_admin(admin_id: str) -> dict:
    doc = database.admins.find_one({"_id": database.oid(admin_id)})
    if not doc:
        raise HTTPException(404, "Admin not found")
    if doc["role"] == accounts.SUPER:
        raise HTTPException(403, "The super admin account can't be changed from here.")
    return doc


class ActiveBody(BaseModel):
    active: bool


@router.post("/admins/{admin_id}/active")
def set_active(admin_id: str, body: ActiveBody, request: Request, actor: AdminPrincipal = Depends(require_super)):
    doc = _other_admin(admin_id)
    database.admins.update_one({"_id": doc["_id"]}, {"$set": {"active": body.active, "sessions_valid_after": database.now()}})
    accounts.audit(actor, "admin_activated" if body.active else "admin_deactivated", target_type="admin", target_id=admin_id, target_label=doc["name"], ip=client_ip(request))
    return {"admin": accounts.public(database.admins.find_one({"_id": doc["_id"]}))}


@router.post("/admins/{admin_id}/reset")
def reset_admin(admin_id: str, request: Request, actor: AdminPrincipal = Depends(require_super)):
    """For a forgotten password or a lost phone: new temporary password, authenticator removed, every session ended."""
    doc = _other_admin(admin_id)
    temp = accounts.temp_password()
    database.admins.update_one({"_id": doc["_id"]}, {"$set": {"password_hash": hash_password(temp), "must_change_password": True, "totp_enabled": False, "sessions_valid_after": database.now()},
                                                      "$unset": {"totp_secret_enc": "", "totp_pending_enc": "", "last_totp_step": ""}})
    accounts.audit(actor, "admin_reset", target_type="admin", target_id=admin_id, target_label=doc["name"], ip=client_ip(request))
    return {"admin": accounts.public(database.admins.find_one({"_id": doc["_id"]})), "temporary_password": temp,
            "message": "Share this temporary password privately. It is shown only once."}


@router.get("/audit")
def audit_trail(actor: str = "", action: str = "", page: int = 1, limit: int = 50, _: AdminPrincipal = Depends(require_super)):
    """Everything every admin did, with names. Super admin only."""
    q: dict = {}
    if actor:
        q["actor_name"] = actor
    if action:
        q["action"] = action
    limit = max(1, min(limit, 100)); page = max(1, page)
    total = database.admin_audit.count_documents(q)
    rows = list(database.admin_audit.find(q).sort("at", -1).skip((page - 1) * limit).limit(limit))
    items = [{"id": str(r["_id"]), "at": database.serialize({"x": r["at"]})["x"], "action": r["action"], "actor_name": r.get("actor_name") or r.get("reviewed_by") or "Admin key",
              "actor_role": r.get("actor_role"), "target_type": r.get("target_type", "user" if r.get("user_id") else ""), "target_id": r.get("target_id") or str(r.get("user_id") or ""),
              "target_label": r.get("target_label", ""), "detail": r.get("detail") or {k: r[k] for k in ("note", "from", "to", "released_jobs") if r.get(k)}, "ip": r.get("ip")} for r in rows]
    names = sorted({n for n in database.admin_audit.distinct("actor_name") if n})
    return {"items": items, "total": total, "page": page, "pages": max(1, -(-total // limit)), "actors": names}
