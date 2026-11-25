from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile

from .. import db as database
from ..config import settings
from .. import pricing
from ..security import require_role
from ..services import countries, files, kyc as kyc_rules

router = APIRouter(prefix="/api/advocate/kyc", tags=["advocate KYC"])
any_advocate = Depends(require_role("advocate"))

DOC_TYPES = {".pdf": "application/pdf", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png"}


def public_kyc(rec: dict | None) -> dict | None:
    if not rec:
        return None
    out = database.serialize(rec, hide=("user_id", "id_hash", "id_doc", "bar_doc", "credential_doc", "enrollment_key"))
    # records saved before the three user types existed used bar_council / enrollment_no
    out.setdefault("credential_body", out.pop("bar_council", None))
    out.setdefault("credential_no", out.pop("enrollment_no", None))
    out.setdefault("country", countries.DEFAULT_COUNTRY)   # records saved before country support are Indian
    out["country_name"] = countries.COUNTRIES.get(out["country"], {}).get("name", out["country"])
    out["id_label"] = countries.id_label(out["country"], out.get("id_type", ""))
    return out


@router.get("/options")
def options(country: str | None = None, user: dict = any_advocate):
    """The credential fields this user's account type must provide in the chosen country (labels, choices, hints).
    With no country given, the one chosen at sign-up / in the profile is used, else India."""
    code = countries.country_of(country or user.get("country") or countries.DEFAULT_COUNTRY)
    if not code:
        raise HTTPException(422, "Choose a supported country.")
    kind = pricing.provider_of(user)
    ids = countries.id_types(code)
    return {"provider_type": kind, "provider_label": pricing.PROVIDER_TYPES[kind]["label"], "country": code,
            "id_types": [i.id for i in ids], "id_type_info": [{"id": i.id, "label": i.label, "placeholder": i.placeholder, "hint": i.hint} for i in ids],
            "countries": countries.catalogue(), "phone_example": countries.COUNTRIES[code]["phone_example"],
            **kyc_rules.credential_config(kind, code)}


@router.get("")
def my_kyc(user: dict = any_advocate):
    return {"status": user.get("kyc_status", "not_submitted"), "kyc": public_kyc(database.kyc.find_one({"user_id": user["_id"]}))}


def _save_doc(upload: UploadFile, folder: Path, prefix: str) -> str:
    ext = Path(upload.filename or "").suffix.lower()
    mime = DOC_TYPES.get(ext)
    if not mime:
        raise HTTPException(422, "Documents must be PDF, JPG or PNG files.")
    name = f"{prefix}-{files.random_name(ext)}"
    path = folder / name
    size = files.save_stream(upload, path, settings.max_proof_bytes)
    if size == 0 or not files.looks_like(path, mime):
        path.unlink(missing_ok=True)
        raise HTTPException(422, f"The {prefix.upper()} document is empty or not a valid {ext.lstrip('.').upper()} file.")
    return name


@router.post("")
def submit_kyc(
    full_name: str = Form(...), credential_body: str = Form(...), credential_no: str = Form(...), phone: str = Form(...),
    city: str = Form(...), id_type: str = Form(...), id_number: str = Form(...), country: str = Form(countries.DEFAULT_COUNTRY),
    id_document: UploadFile = File(...), credential_document: UploadFile = File(...),
    user: dict = any_advocate,
):
    existing = database.kyc.find_one({"user_id": user["_id"]})
    if existing and existing["status"] in ("pending", "verified"):
        raise HTTPException(409, "Your KYC has already been submitted" + (" and verified." if existing["status"] == "verified" else " and is under review."))

    kind = pricing.provider_of(user)
    cleaned, errors, checks = kyc_rules.validate(
        provider_type=kind, account_name=user["name"], full_name=full_name, credential_body=credential_body, credential_no=credential_no,
        phone=phone, city=city, id_type=id_type, id_number=id_number, country=country)
    if errors:
        raise HTTPException(422, " ".join(errors))

    fingerprint = kyc_rules.id_fingerprint(cleaned["id_type"], cleaned["id_number"], cleaned["country"])
    others = {"user_id": {"$ne": user["_id"]}, "status": {"$ne": "rejected"}}
    if database.kyc.find_one({**others, "credential_no": cleaned["credential_no"], "credential_body": cleaned["credential_body"]}):
        raise HTTPException(409, "This registration number is already registered to another account.")
    if database.kyc.find_one({**others, "id_hash": fingerprint}):
        raise HTTPException(409, "This ID is already registered to another account.")

    folder = settings.upload_dir / "_kyc" / str(user["_id"])
    id_doc = _save_doc(id_document, folder, "id")
    try:
        cred_doc = _save_doc(credential_document, folder, "credential")
    except HTTPException:
        (folder / id_doc).unlink(missing_ok=True)
        raise
    checks.append({"name": "Documents uploaded", "passed": True, "detail": "ID proof and credential document received."})
    checks.append({"name": "Not registered elsewhere", "passed": True, "detail": "Registration number and ID are unique on the platform."})

    auto = settings.kyc_auto_approve and all(c["passed"] for c in checks)
    now = database.now()
    record = {
        "user_id": user["_id"], "provider_type": kind, "full_name": cleaned["full_name"], "credential_body": cleaned["credential_body"],
        "credential_no": cleaned["credential_no"], "phone": cleaned["phone"], "city": cleaned["city"],
        "country": cleaned["country"], "id_type": cleaned["id_type"], "id_masked": kyc_rules.mask(cleaned["id_number"]), "id_hash": fingerprint,
        "id_doc": id_doc, "credential_doc": cred_doc, "checks": checks, "submitted_at": now,
        "status": "verified" if auto else "pending",
        "method": "automated checks (prototype)" if auto else "awaiting manual review",
        "decided_at": now if auto else None, "reviewer_note": "",
    }
    if existing:  # re-submission after a rejection: clean up the old files
        for key in ("id_doc", "bar_doc", "credential_doc"):
            if existing.get(key):  # (never build a path from an empty name: that would point at the folder itself)
                (folder / existing[key]).unlink(missing_ok=True)
    database.kyc.replace_one({"user_id": user["_id"]}, record, upsert=True)
    database.users.update_one({"_id": user["_id"]}, {"$set": {"kyc_status": record["status"]}})
    msg = ("Verified — all your account features are now unlocked." if auto
           else "Submitted. Our team will review your details; you'll see the result here.")
    return {"status": record["status"], "kyc": public_kyc(record), "message": msg}
