"""The signed-in person's own account: profile (with a completion checklist) and password change."""
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from .. import db as database
from .. import pricing
from ..security import client_ip, current_user, ensure_password_ok, hash_password, make_token, verify_password
from ..services import activity, countries

router = APIRouter(prefix="/api/account", tags=["account"])


def _completion(user: dict) -> dict:
    """What is left to do for a fully set-up account. Computed from existing data only — nothing new is stored."""
    uid = user["_id"]
    if user["role"] == "customer":
        steps = [
            ("account", "Create your account", True, "Done when you sign up."),
            ("translate", "Translate your first document", database.translation_requests.count_documents({"client_id": uid, "status": "completed"}) > 0, "Upload a PDF, Word or TXT file."),
            ("pay", "Download a translation", database.payments.count_documents({"user_id": uid, "status": "succeeded"}) > 0, "Pay only when you download."),
        ]
        go = {"translate": "translate", "pay": "history"}
    else:
        status = user.get("kyc_status", "not_submitted")
        steps = [
            ("account", "Create your account", True, "Done when you sign up."),
            ("country", "Choose your country", bool(user.get("country")), "Decides which ID documents we ask for."),
            ("kyc", "Submit your verification (KYC)", status in ("pending", "verified"), "ID proof and your professional credential."),
            ("verified", "Get verified", status == "verified", "Unlocks jobs and earnings."),
        ]
        go = {"country": "profile", "kyc": "verification", "verified": "verification"}
    items = [{"id": i, "label": label, "done": bool(done), "hint": hint, "go": go.get(i)} for i, label, done, hint in steps]
    done = sum(1 for s in items if s["done"])
    return {"percent": round(100 * done / len(items)), "steps": items}


def _profile(user: dict) -> dict:
    kind = None if user["role"] == "customer" else pricing.provider_of(user)
    code = user.get("country") or ""
    return {"name": user["name"], "email": user["email"], "role": user["role"], "provider_type": kind, "country": code,
            "country_name": countries.COUNTRIES.get(code, {}).get("name", "") if code else "",
            "created_at": database.serialize({"x": user.get("created_at")})["x"], "email_verified": bool(user.get("email_verified")),
            "completion": _completion(user)}


@router.get("/countries")
def list_countries():
    """Public: the countries offered at professional sign-up (and in the profile)."""
    return {"countries": [{"code": c["code"], "name": c["name"]} for c in countries.catalogue()]}


@router.get("/profile")
def get_profile(user: dict = Depends(current_user)):
    return {**_profile(user), "countries": [{"code": c["code"], "name": c["name"]} for c in countries.catalogue()]}


class ProfileBody(BaseModel):
    name: str | None = Field(default=None, max_length=120)
    country: str | None = Field(default=None, max_length=3)


@router.patch("/profile")
def update_profile(body: ProfileBody, user: dict = Depends(current_user)):
    changes: dict = {}
    if body.name is not None:
        name = " ".join(body.name.split())
        if not name:
            raise HTTPException(422, "Please enter your name.")
        changes["name"] = name
    if body.country is not None:
        if user["role"] == "customer":
            raise HTTPException(422, "Country is only used for professional verification.")
        code = countries.country_of(body.country)
        if not code:
            raise HTTPException(422, "Choose a supported country.")
        changes["country"] = code
    if changes:
        database.users.update_one({"_id": user["_id"]}, {"$set": changes})
        user = database.users.find_one({"_id": user["_id"]})
    return _profile(user)


class PasswordBody(BaseModel):
    current_password: str = Field(max_length=200)
    new_password: str = Field(max_length=200)


@router.post("/password")
def change_password(body: PasswordBody, request: Request, user: dict = Depends(current_user)):
    ip = client_ip(request)
    if not verify_password(body.current_password, user["password_hash"]):
        activity.security("password_change_failed", "Password change refused: current password was wrong", ip=ip, user=user["_id"], role=user["role"])
        raise HTTPException(400, "Your current password isn't right.")
    ensure_password_ok(body.new_password)
    if verify_password(body.new_password, user["password_hash"]):
        raise HTTPException(422, "The new password is the same as the current one.")
    now = database.now()
    database.users.update_one({"_id": user["_id"]}, {"$set": {"password_hash": hash_password(body.new_password), "password_changed_at": now}})
    activity.security("password_changed", "Password changed from the account page", "info", ip=ip, user=user["_id"], role=user["role"])
    # every other session is signed out (see current_user); this one continues with a fresh token
    return {"ok": True, "token": make_token(database.users.find_one({"_id": user["_id"]})), "message": "Password changed. Other devices have been signed out."}
