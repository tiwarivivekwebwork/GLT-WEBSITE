from datetime import timedelta
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, EmailStr, Field
from pymongo import ReturnDocument
from pymongo.errors import DuplicateKeyError

from .. import db as database
from .. import pricing
from ..config import settings
from ..security import client_ip, current_user, ensure_password_ok, hash_password, make_token, verify_password
from ..services import activity, countries, mailer, signup

MAX_CODE_ATTEMPTS = 5   # wrong guesses before the code is burned
MAX_CODE_SENDS = 5      # codes per sign-up (stops the form being used to spam an inbox)

router = APIRouter(prefix="/api/auth", tags=["auth"])

Role = Literal["customer", "advocate"]
ProviderType = Literal["certified", "court_certified", "advocate_translator"]


class RegisterBody(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    email: EmailStr  # any syntactically valid address is accepted (no domain allow-list)
    password: str = Field(min_length=8, max_length=200)
    role: Role
    provider_type: ProviderType | None = None  # required for professionals: which of the three types they are
    country: str | None = Field(default=None, max_length=3)  # professionals: where they are based (pre-fills verification); optional


class LoginBody(BaseModel):
    email: str
    password: str
    role: Role  # which portal the person is logging in through
    provider_type: ProviderType | None = None  # which professional login was used (optional)


def role_label(user: dict) -> str:
    return "customer" if user["role"] == "customer" else pricing.PROVIDER_TYPES[pricing.provider_of(user)]["label"]


def public_user(user: dict) -> dict:
    out = database.serialize(user, hide=("password_hash",))
    if user["role"] == "advocate":
        out["provider_type"] = pricing.provider_of(user)
    return out


class VerifyBody(BaseModel):
    email: str
    code: str = Field(min_length=1, max_length=12)


class ResendBody(BaseModel):
    email: str


def _user_doc(name: str, email: str, password_hash: str, role: str, provider_type: str | None, country: str | None = None) -> dict:
    doc = {"name": name, "email": email, "password_hash": password_hash, "role": role, "created_at": database.now()}
    if country:
        doc["country"] = country
    if role == "advocate":
        doc["tokens"] = 5  # starter tokens for unlocking leads
        doc["kyc_status"] = "not_submitted"  # professionals must pass KYC before using their features
        doc["provider_type"] = provider_type
    return doc


def _create_user(doc: dict) -> dict:
    try:
        doc["_id"] = database.users.insert_one(doc).inserted_id
    except DuplicateKeyError:
        raise HTTPException(status_code=409, detail="An account with that email already exists. Try signing in instead.")
    activity.log("auth", f"New {doc['role']} account registered", "info", user=doc["_id"], role=doc["role"], event="registered")
    return {"token": make_token(doc), "user": public_user(doc)}


def _start_payload(email: str, delivery: str, resend_after: int) -> dict:
    return {"verification_required": True, "email": email, "delivery": delivery, "expires_in": settings.verification_code_ttl, "resend_after": resend_after}


def _issue_code(pending: dict) -> str:
    """Create a fresh code for this pending sign-up, store only its hash, and send it. Returns the delivery method."""
    code = signup.new_code()
    now = database.now()
    database.pending_signups.update_one(
        {"_id": pending["_id"]},
        {"$set": {"code_hash": signup.hash_code(pending["_id"], code), "expires_at": now + timedelta(seconds=settings.verification_code_ttl),
                  "attempts": 0, "last_sent_at": now, "purge_at": now + timedelta(hours=1)}, "$inc": {"sends": 1}},
    )
    minutes = settings.verification_code_ttl // 60
    try:
        return mailer.send(
            pending["_id"], "Your Global Legal Translations verification code",
            f"Your verification code is {code}\n\nIt expires in {minutes} minutes. If you didn't try to create an account, you can ignore this email.",
        )
    except mailer.MailError:
        # Nothing was delivered: forget the unsent code so an immediate retry sends a fresh one instead of "reusing" it
        database.pending_signups.update_one({"_id": pending["_id"]}, {"$set": {"code_hash": "", "last_sent_at": now - timedelta(days=1)}})
        raise HTTPException(status_code=502, detail="We couldn't send the verification email right now. Please try again in a few minutes.")


@router.post("/register", status_code=201)
def register(body: RegisterBody):
    if body.role == "advocate" and body.provider_type is None:
        raise HTTPException(status_code=422, detail="Choose your account type: Certified Translator, Court Certified Translator or Advocate Translator.")
    ensure_password_ok(body.password)
    email = body.email.strip().lower()
    name = body.name.strip()
    if not name:
        raise HTTPException(status_code=422, detail="Please enter your name.")
    country = None
    if body.role == "advocate" and body.country:
        country = countries.country_of(body.country)
        if not country:
            raise HTTPException(status_code=422, detail="Choose a supported country.")
    if signup.is_disposable(email):
        raise HTTPException(status_code=422, detail="Temporary or disposable email addresses aren't accepted. Please use your own email address.")
    provider = body.provider_type if body.role == "advocate" else None

    if not settings.email_verification:  # verification switched off (EMAIL_VERIFICATION=false): account is created immediately
        return _create_user(_user_doc(name, email, hash_password(body.password), body.role, provider, country))

    if database.users.find_one({"email": email}, {"_id": 1}):
        raise HTTPException(status_code=409, detail="An account with that email already exists. Try signing in instead.")
    now = database.now()
    fields = {"name": name, "password_hash": hash_password(body.password), "role": body.role, "provider_type": provider, "country": country}
    existing = database.pending_signups.find_one({"_id": email})
    if existing:
        wait = settings.verification_resend_after - int((now - signup.aware(existing["last_sent_at"])).total_seconds())
        database.pending_signups.update_one({"_id": email}, {"$set": fields})   # they may have corrected their details
        if wait > 0 and signup.aware(existing["expires_at"]) > now and existing.get("attempts", 0) < MAX_CODE_ATTEMPTS:
            # Re-submitting right away: keep the code they already have rather than mailing another one
            return JSONResponse(status_code=202, content=_start_payload(email, "email" if mailer.smtp_configured() else "console", wait))
        if existing.get("sends", 0) >= MAX_CODE_SENDS:
            raise HTTPException(status_code=429, detail="Too many verification codes were requested for this email. Please try again in about an hour.")
        pending = existing
    else:
        pending = {"_id": email, "created_at": now, "sends": 0, "attempts": 0, "last_sent_at": now - timedelta(days=1), "expires_at": now, "purge_at": now + timedelta(hours=1), "code_hash": "", **fields}
        database.pending_signups.insert_one(pending)
    delivery = _issue_code(pending)
    return JSONResponse(status_code=202, content=_start_payload(email, delivery, settings.verification_resend_after))


@router.post("/register/verify", status_code=201)
def register_verify(body: VerifyBody):
    email = body.email.strip().lower()
    gone = "That code has expired, or this sign-up wasn't found. Please start again."
    pending = database.pending_signups.find_one({"_id": email})
    if not pending or not pending.get("code_hash") or signup.aware(pending["expires_at"]) <= database.now():
        raise HTTPException(status_code=400, detail=gone)
    if pending.get("attempts", 0) >= MAX_CODE_ATTEMPTS:
        database.pending_signups.delete_one({"_id": email})
        raise HTTPException(status_code=429, detail="Too many incorrect codes. Please start sign-up again.")
    if not signup.code_matches(email, body.code, pending["code_hash"]):
        updated = database.pending_signups.find_one_and_update({"_id": email}, {"$inc": {"attempts": 1}}, return_document=ReturnDocument.AFTER)
        left = MAX_CODE_ATTEMPTS - (updated or {}).get("attempts", MAX_CODE_ATTEMPTS)
        if left <= 0:
            database.pending_signups.delete_one({"_id": email})
            raise HTTPException(status_code=429, detail="Too many incorrect codes. Please start sign-up again.")
        activity.security("signup_code_failed", "Wrong sign-up verification code", account=activity.account_tag(email))
        raise HTTPException(status_code=400, detail=f"That code isn't right. You have {left} attempt{'s' if left != 1 else ''} left.")
    # Claim the pending sign-up atomically so a double click can't create two accounts
    claimed = database.pending_signups.find_one_and_delete({"_id": email, "code_hash": pending["code_hash"]})
    if not claimed:
        raise HTTPException(status_code=400, detail=gone)
    doc = _user_doc(claimed["name"], email, claimed["password_hash"], claimed["role"], claimed.get("provider_type"), claimed.get("country"))
    doc["email_verified"] = True
    return _create_user(doc)


@router.post("/register/resend")
def register_resend(body: ResendBody):
    email = body.email.strip().lower()
    pending = database.pending_signups.find_one({"_id": email})
    if not pending:
        raise HTTPException(status_code=400, detail="This sign-up wasn't found or has expired. Please start again.")
    if pending.get("sends", 0) >= MAX_CODE_SENDS:
        raise HTTPException(status_code=429, detail="Too many verification codes were requested for this email. Please try again in about an hour.")
    wait = settings.verification_resend_after - int((database.now() - signup.aware(pending["last_sent_at"])).total_seconds())
    if wait > 0:
        raise HTTPException(status_code=429, detail=f"Please wait {wait} seconds before asking for another code.")
    delivery = _issue_code(pending)
    return _start_payload(email, delivery, settings.verification_resend_after)


def _recent_failures(floor=None, **match) -> int:
    since = database.now() - timedelta(minutes=settings.login_window_minutes)
    if floor is not None:  # a password reset lifts the lockout: only failures after it count
        since = max(since, signup.aware(floor))
    return database.activity_logs.count_documents({"kind": "security", "meta.event": "login_failed", "at": {"$gte": since}, **{f"meta.{k}": v for k, v in match.items()}})


@router.post("/login")
def login(body: LoginBody, request: Request):
    email = body.email.strip().lower()
    ip = client_ip(request)
    acct, ipt = activity.account_tag(email), activity.ip_tag(ip)
    # Brute-force protection: too many wrong passwords for this account (or from this address) in a short time → blocked for a while.
    user = database.users.find_one({"email": email})
    if _recent_failures(floor=(user or {}).get("lockout_cleared_at"), account=acct) >= settings.login_max_failures or _recent_failures(ip_tag=ipt) >= settings.login_max_per_ip:
        activity.security("login_blocked", "Sign-in blocked: too many failed attempts", ip=ip, role=body.role, account=acct, ip_tag=ipt)
        raise HTTPException(status_code=429, detail=f"Too many failed sign-in attempts. Please wait {settings.login_window_minutes} minutes and try again.")
    if not user or not verify_password(body.password, user["password_hash"]):
        activity.security("login_failed", "Failed sign-in: credentials not accepted", ip=ip, role=body.role, account=acct, ip_tag=ipt)
        raise HTTPException(status_code=401, detail="Invalid email or password")
    if user["role"] != body.role or (body.provider_type and user["role"] == "advocate" and pricing.provider_of(user) != body.provider_type):
        mine = role_label(user)
        activity.security("login_wrong_portal", f"Sign-in through the wrong portal (account is {mine})", ip=ip, user=user["_id"], role=user["role"], account=acct)
        raise HTTPException(status_code=403, detail=f"This account is registered as {mine} — please use the {mine} sign-in.")
    if user.get("suspended"):
        activity.security("login_suspended", "Sign-in refused: account suspended", ip=ip, user=user["_id"], role=user["role"], account=acct)
        raise HTTPException(status_code=403, detail="Your account has been suspended. Please contact support.")
    database.users.update_one({"_id": user["_id"]}, {"$set": {"last_login_at": database.now()}})
    activity.security("login_success", "Signed in", "info", ip=ip, user=user["_id"], role=user["role"], account=acct)
    return {"token": make_token(user), "user": public_user(user)}


@router.get("/me")
def me(user: dict = Depends(current_user)):
    return {"user": public_user(user)}
