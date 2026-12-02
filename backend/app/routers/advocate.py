from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from pymongo import ReturnDocument
from pymongo.errors import DuplicateKeyError

from .. import db as database
from .. import pricing
from ..config import settings
from ..security import require_advocate_translator, require_role, require_verified_advocate
from ..services import activity, allocation, files, notifications

router = APIRouter(prefix="/api/advocate", tags=["advocate"])
any_advocate = Depends(require_role("advocate"))  # signed in as advocate (KYC may still be pending)
verified_provider = Depends(require_verified_advocate)  # any KYC-verified professional (jobs)
advocate_only = Depends(require_advocate_translator)  # legal-practice tools: verified Advocate Translators only


# ---------- Cases (with digital admissibility seal) ----------
class CaseBody(BaseModel):
    case_name: str = Field(min_length=1)


@router.get("/cases")
def list_cases(user: dict = advocate_only):
    rows = database.cases.find({"advocate_id": user["_id"]}).sort("created_at", -1)
    return {"cases": [database.serialize(r, hide=("advocate_id",)) for r in rows]}


@router.post("/cases", status_code=201)
def create_case(body: CaseBody, user: dict = advocate_only):
    doc = {
        "advocate_id": user["_id"],
        "case_name": body.case_name.strip(),
        "status": "awaiting_verification",
        "sealed": False,
        "created_at": database.now(),
    }
    doc["_id"] = database.cases.insert_one(doc).inserted_id
    return {"case": database.serialize(doc, hide=("advocate_id",))}


@router.post("/cases/{case_id}/seal")
def seal_case(case_id: str, user: dict = advocate_only):
    updated = database.cases.find_one_and_update(
        {"_id": database.oid(case_id), "advocate_id": user["_id"]},
        {"$set": {"sealed": True, "status": "verified"}},
        return_document=ReturnDocument.AFTER,
    )
    if not updated:
        raise HTTPException(404, "Case not found")
    return {"case": database.serialize(updated, hide=("advocate_id",)), "message": "IT Act Sec 2(d) & 2(t) digital seal affixed."}


# ---------- Leads (token-gated contact details) ----------
@router.get("/leads")
def list_leads(user: dict = advocate_only):
    unlocked = {u["lead_id"] for u in database.lead_unlocks.find({"user_id": user["_id"]})}
    shaped = []
    for lead in database.leads.find().sort("matter_ref", 1):
        is_unlocked = lead["_id"] in unlocked
        shaped.append(
            {
                "id": str(lead["_id"]),
                "matter_ref": lead["matter_ref"],
                "requirement": lead["requirement"],
                "token_cost": lead["token_cost"],
                "unlocked": is_unlocked,
                # contact details are never in the payload until unlocked
                "client_name": lead["client_name"] if is_unlocked else None,
                "email": lead["email"] if is_unlocked else None,
                "phone": lead["phone"] if is_unlocked else None,
            }
        )
    fresh = database.users.find_one({"_id": user["_id"]}, {"tokens": 1})
    return {"leads": shaped, "tokens": fresh.get("tokens", 0)}


@router.post("/leads/{lead_id}/unlock")
def unlock_lead(lead_id: str, user: dict = advocate_only):
    lead = database.leads.find_one({"_id": database.oid(lead_id)})
    if not lead:
        raise HTTPException(404, "Lead not found")

    try:
        # The unique (user, lead) index makes double-unlocks impossible even on concurrent clicks
        database.lead_unlocks.insert_one({"user_id": user["_id"], "lead_id": lead["_id"], "unlocked_at": database.now()})
    except DuplicateKeyError:
        return {"message": "Already unlocked"}

    charged = database.users.find_one_and_update(
        {"_id": user["_id"], "tokens": {"$gte": lead["token_cost"]}},
        {"$inc": {"tokens": -lead["token_cost"]}},
        return_document=ReturnDocument.AFTER,
    )
    if not charged:  # not enough tokens: undo the unlock record
        database.lead_unlocks.delete_one({"user_id": user["_id"], "lead_id": lead["_id"]})
        raise HTTPException(402, "Insufficient tokens. Please purchase a token pack.")

    return {
        "message": "Lead unlocked",
        "lead": {
            "id": str(lead["_id"]),
            "matter_ref": lead["matter_ref"],
            "requirement": lead["requirement"],
            "client_name": lead["client_name"],
            "email": lead["email"],
            "phone": lead["phone"],
        },
        "tokens": charged["tokens"],
    }


# ---------- Drafts (legal instruments) ----------
class DraftBody(BaseModel):
    instrument_type: str = Field(min_length=1)
    context: str = Field(min_length=1)


@router.get("/drafts")
def list_drafts(user: dict = advocate_only):
    rows = database.drafts.find({"user_id": user["_id"]}).sort("created_at", -1)
    return {"drafts": [database.serialize(r, hide=("user_id",)) for r in rows]}


@router.post("/drafts", status_code=201)
def create_draft(body: DraftBody, user: dict = advocate_only):
    # Simulated draft generation (same placeholder behaviour as before; swap for a real AI call if desired)
    text = (
        f"DRAFT: {body.instrument_type}\n\nBased on the facts provided: \"{body.context}\"\n\n"
        "This instrument has been cross-referenced against relevant statutory precedent. "
        "Review by a licensed advocate is required before service."
    )
    doc = {
        "user_id": user["_id"],
        "instrument_type": body.instrument_type,
        "context": body.context,
        "generated_text": text,
        "created_at": database.now(),
    }
    doc["_id"] = database.drafts.insert_one(doc).inserted_id
    return {"draft": database.serialize(doc, hide=("user_id",))}


# ---------- Certification jobs (the marketplace) ----------
def _aware(dt):
    return dt if dt.tzinfo else dt.replace(tzinfo=database.now().tzinfo)


def _job_public(c: dict, detailed: bool = False) -> dict:
    out = {
        "id": str(c["_id"]), "type": c["type"], "label": pricing.label(c["type"]), "pages": c["pages"],
        "source_language": c.get("source_language"), "target_language": c.get("target_language"),
        "accuracy": c.get("accuracy"), "payout": pricing.advocate_payout(c["amount"]), "status": c["status"],
        "urgency": pricing.valid_urgency(c.get("urgency")), "delivery": pricing.delivery_label(c["type"], c.get("urgency") or "normal"),
        "due_at": database.serialize({"d": c["due_at"]})["d"] if c.get("due_at") else None,
        "created_at": database.serialize({"d": c["created_at"]})["d"], "ref": c.get("ref"), "stage": allocation.stage(c),
        "offer_expires_at": database.serialize({"d": c["offer_expires_at"]})["d"] if c.get("offer_expires_at") and c["status"] == "assigned" else None,
    }
    if detailed:  # only the advocate who accepted the job may see the document name
        req = database.translation_requests.find_one({"_id": c["request_id"]}, {"original_filename": 1, "output_format": 1})
        out.update({
            "original_filename": req["original_filename"] if req else "(deleted)", "output_format": (req or {}).get("output_format"),
            "customer_ref": "Customer #" + str(c["customer_id"])[-4:].upper(), "notes": c.get("notes"),
            "completed_at": database.serialize({"d": c["completed_at"]})["d"] if c.get("completed_at") else None,
        })
    return out


@router.get("/jobs")
def list_jobs(scope: str = "open", type: str | None = None, user: dict = verified_provider):
    allocation.sweep() if settings.alloc_auto else None   # expire unanswered offers, re-offer the queue
    eligible = pricing.eligible_jobs(user)
    if type and type not in pricing.CERTIFICATION_TYPES:
        raise HTTPException(422, "Unknown certification type")
    mine = {**allocation.workload(user["_id"]), "available": user.get("available") is not False}
    if scope == "mine":
        rows = database.certifications.find({"advocate_id": user["_id"]}).sort("created_at", -1).limit(200)
        return {"jobs": [_job_public(c, detailed=c["status"] != "assigned") for c in rows], "eligible": eligible, "workload": mine}
    if type and type not in eligible:
        raise HTTPException(403, f"Your account type can't take {pricing.label(type)} jobs.")
    # offers made to this translator come first, then the open jobs nobody has been allocated
    offered = list(database.certifications.find({"status": "assigned", "advocate_id": user["_id"], **({"type": type} if type else {})}).sort("created_at", 1))
    query = {"status": "open", "type": type or {"$in": eligible}, "declined_by": {"$ne": user["_id"]}}
    rows = list(database.certifications.find(query).sort("created_at", 1).limit(100))
    # the manual board keeps its original order (most urgent first); the automatic allocator works strictly oldest-first
    rows.sort(key=lambda c: (pricing.URGENCY_RANK[pricing.valid_urgency(c.get("urgency"))], _aware(c["due_at"]) if c.get("due_at") else _aware(c["created_at"])))
    return {"jobs": [_job_public(c) for c in offered + rows], "eligible": eligible, "workload": mine}


@router.post("/jobs/{job_id}/accept")
def accept_job(job_id: str, user: dict = verified_provider):
    try:
        job = allocation.accept(database.oid(job_id), user)
    except PermissionError as err:
        raise HTTPException(409, str(err))
    if not job:  # taken by someone else, offered to someone else, or not a job type this account may do (atomic: only one can win)
        raise HTTPException(409, "This job is no longer available to you — it was taken, offered to someone else, or it isn't a job type your account can do.")
    return {"job": _job_public(job, detailed=True), "message": "Job accepted. Download the document and upload your certified version when ready."}


class DeclineBody(BaseModel):
    reason: str = Field(default="", max_length=300)


@router.post("/jobs/{job_id}/decline")
def decline_job(job_id: str, body: DeclineBody = DeclineBody(), user: dict = verified_provider):
    """Turn down a job offered to you. It returns to the queue (keeping its place) and goes to the next translator."""
    job = database.certifications.find_one({"_id": database.oid(job_id), "advocate_id": user["_id"], "status": "assigned"})   # only YOUR open offer
    back = allocation.release(job["_id"], "declined", by=user.get("name") or "translator", note=body.reason.strip(), exclude=True, only=("assigned",)) if job else None
    if not back:
        raise HTTPException(409, "There is no offer to decline — it may have expired or already been answered.")
    return {"message": "Declined. The job was offered to the next available translator."}


class AvailabilityBody(BaseModel):
    available: bool


@router.get("/availability")
def get_availability(user: dict = verified_provider):
    return {"available": user.get("available") is not False, **allocation.workload(user["_id"])}


@router.post("/availability")
def set_availability(body: AvailabilityBody, user: dict = verified_provider):
    """Switch yourself on/off for new work. Going off returns your un-accepted offers to the queue."""
    returned = allocation.set_available(user, body.available)
    activity.log("system", f"Translator set to {'available' if body.available else 'unavailable'}", "info", user=user["_id"], role="advocate", event="availability", available=body.available)
    return {"available": body.available, "returned_offers": returned, **allocation.workload(user["_id"])}


def _my_job(job_id: str, user: dict) -> dict:
    job = database.certifications.find_one({"_id": database.oid(job_id), "advocate_id": user["_id"]})
    if not job:
        raise HTTPException(404, "Job not found")
    return job


def _started(job: dict) -> dict:
    """Only an accepted job's documents are released; the first download marks the job as in progress (work has begun)."""
    if job["status"] not in ("in_progress", "completed"):
        raise HTTPException(409, "Accept the job first to see its documents.")
    if job["status"] == "in_progress" and not job.get("started_at"):
        database.certifications.update_one({"_id": job["_id"], "started_at": {"$exists": False}}, {"$set": {"started_at": database.now()}})
        allocation.event(job["_id"], "started", "translator")
    return job


@router.get("/jobs/{job_id}/original")
def job_original(job_id: str, user: dict = verified_provider):
    job = _started(_my_job(job_id, user))
    req = database.translation_requests.find_one({"_id": job["request_id"]})
    path = settings.upload_dir / str(req["client_id"]) / req.get("stored_filename", "") if req else None
    if not req or not path.exists():
        raise HTTPException(404, "The original document is no longer available")
    return FileResponse(path, filename=req["original_filename"], media_type=req.get("mime_type"))


@router.get("/jobs/{job_id}/draft")
def job_draft(job_id: str, user: dict = verified_provider):
    job = _started(_my_job(job_id, user))
    req = database.translation_requests.find_one({"_id": job["request_id"]})
    path = settings.upload_dir / str(req["client_id"]) / req.get("translated_filename", "") if req else None
    if not req or not req.get("translated_filename") or not path.exists():
        raise HTTPException(404, "The AI draft is not available")
    return FileResponse(path, filename=f"AI draft - {req['original_filename']}", media_type="application/octet-stream")


@router.post("/jobs/{job_id}/complete")
def complete_job(job_id: str, certified_file: UploadFile = File(...), notes: str = Form(""), user: dict = verified_provider):
    job = _my_job(job_id, user)
    if job["status"] != "in_progress":
        raise HTTPException(409, "This job is not in progress.")
    ext = Path(certified_file.filename or "").suffix.lower()
    mime = {".pdf": "application/pdf", ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document"}.get(ext)
    if not mime:
        raise HTTPException(400, "Upload your certified translation as a PDF or Word (.docx) file.")
    stored = files.random_name(ext)
    path = settings.upload_dir / "_certified" / stored
    size = files.save_stream(certified_file, path, settings.max_upload_bytes)
    if size == 0 or not files.looks_like(path, mime):
        path.unlink(missing_ok=True)
        raise HTTPException(400, "That file is empty or not a valid " + ext.lstrip(".").upper() + " file.")

    req = database.translation_requests.find_one({"_id": job["request_id"]}, {"original_filename": 1})
    base = Path(req["original_filename"]).stem if req else "document"
    done = database.certifications.find_one_and_update(
        {"_id": job["_id"], "advocate_id": user["_id"], "status": "in_progress"},
        {"$set": {"status": "completed", "completed_at": database.now(), "certified_filename": stored, "notes": notes.strip()[:1000],
                  "download_name": f"{base} - {pricing.label(job['type'])}{ext}"}},
        return_document=ReturnDocument.AFTER,
    )
    if not done:
        path.unlink(missing_ok=True)
        raise HTTPException(409, "This job is no longer in progress.")
    allocation.event(job["_id"], "completed", user.get("name") or "translator", user, notes.strip()[:200])
    notifications.notify(job["customer_id"], "Your certified translation is ready", f"Your {pricing.label(job['type'])} order is complete. Download it from Certifications.", kind="completed", job_id=job["_id"], request_id=job.get("request_id"))
    activity.log("translation", f"Certification completed: {pricing.label(job['type'])}", "info", user=user["_id"], role="advocate", event="job_completed", job_id=str(job["_id"]), request_id=str(job.get("request_id")))
    allocation.dispatch(job["type"])   # a slot just freed up: offer the next waiting job
    payout = pricing.advocate_payout(job["amount"])
    database.earnings.insert_one({
        "advocate_id": user["_id"], "job_id": job["_id"], "label": pricing.label(job["type"]), "gross": job["amount"],
        "fee": job["amount"] - payout, "amount": payout, "status": "available", "created_at": database.now(),
    })
    return {"job": _job_public(done, detailed=True), "message": f"Job completed. {pricing.SYMBOL}{payout} added to your earnings."}


# ---------- Earnings (visible even before KYC so new advocates see what to expect) ----------
@router.get("/earnings")
def earnings_summary(user: dict = any_advocate):
    rows = list(database.earnings.find({"advocate_id": user["_id"]}).sort("created_at", -1))
    now = database.now()
    month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    months = []
    for i in range(5, -1, -1):  # last 6 calendar months, oldest first
        y, m = now.year, now.month - i
        while m <= 0:
            m += 12
            y -= 1
        months.append((y, m))
    series = [{"month": f"{y}-{m:02d}", "label": ["Jan","Feb","Mar","Apr","May","Jun","Jul","Aug","Sep","Oct","Nov","Dec"][m - 1],
               "amount": sum(r["amount"] for r in rows if (_aware(r["created_at"]).year, _aware(r["created_at"]).month) == (y, m))} for y, m in months]
    active = list(database.certifications.find({"advocate_id": user["_id"], "status": "in_progress"}))
    return {
        "total": sum(r["amount"] for r in rows),
        "this_month": sum(r["amount"] for r in rows if _aware(r["created_at"]) >= month_start),
        "jobs_completed": len(rows),
        "in_progress_jobs": len(active),
        "in_progress_value": sum(pricing.advocate_payout(c["amount"]) for c in active),
        "series": series,
        "ledger": [{"id": str(r["_id"]), "label": r["label"], "gross": r["gross"], "fee": r["fee"], "amount": r["amount"],
                    "status": r["status"], "created_at": database.serialize({"d": r["created_at"]})["d"]} for r in rows[:100]],
        "currency": pricing.CURRENCY, "symbol": pricing.SYMBOL, "share": pricing.ADVOCATE_SHARE,
    }
