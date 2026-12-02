"""Admin operations: overview, users (suspend), orders, payments and certification jobs (reassign).
Admins see METADATA only — never a customer's translated text or documents (those have their own audited KYC viewer)."""
import re
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from .. import db as database
from .. import pricing
from ..config import settings
from ..security import AdminPrincipal, client_ip, require_admin
from ..services import admin_accounts as accounts
from ..services import allocation, notifications

router = APIRouter(prefix="/api/admin", tags=["admin operations"])


def _page(page: int, limit: int) -> tuple[int, int]:
    return max(1, page), max(1, min(limit, 100))


def _like(text: str) -> dict:
    return {"$regex": re.escape(text.strip()[:80]), "$options": "i"}


def _ts(v):
    return database.serialize({"x": v})["x"] if v else None


def _names(ids) -> dict:
    ids = [i for i in set(ids) if i]
    return {u["_id"]: u for u in database.users.find({"_id": {"$in": ids}}, {"name": 1, "email": 1, "role": 1})}


def _user_row(u: dict) -> dict:
    return {"id": str(u["_id"]), "name": u.get("name"), "email": u.get("email"), "role": u["role"], "provider_type": pricing.provider_of(u) if u["role"] == "advocate" else None,
            "country": u.get("country"), "kyc_status": u.get("kyc_status") if u["role"] == "advocate" else None, "suspended": bool(u.get("suspended")),
            "created_at": _ts(u.get("created_at")), "last_login_at": _ts(u.get("last_login_at"))}


def _stage_counts() -> dict:
    C = database.certifications
    return {"pending": C.count_documents({"status": "open"}), "assigned": C.count_documents({"status": "assigned"}),
            "accepted": C.count_documents({"status": "in_progress", "started_at": {"$exists": False}}), "in_progress": C.count_documents({"status": "in_progress", "started_at": {"$exists": True}}),
            "completed": C.count_documents({"status": "completed"}), "failed": database.translation_requests.count_documents({"status": "failed"})}


@router.get("/overview")
def overview(_: AdminPrincipal = Depends(require_admin)):
    U, R, P, C = database.users, database.translation_requests, database.payments, database.certifications
    paid = list(P.find({"status": "succeeded"}, {"amount": 1}))
    return {
        "users": {"customers": U.count_documents({"role": "customer"}), "professionals": U.count_documents({"role": "advocate"}), "suspended": U.count_documents({"suspended": True})},
        "kyc": {s: U.count_documents({"role": "advocate", "kyc_status": s}) for s in ("pending", "verified", "rejected", "not_submitted")},
        "orders": {"total": R.count_documents({}), **{s: R.count_documents({"status": s}) for s in ("processing", "completed", "failed")}},
        "jobs": {s: C.count_documents({"status": s}) for s in ("open", "assigned", "in_progress", "completed")},
        "stages": _stage_counts(),
        "payments": {"succeeded": len(paid), "failed": P.count_documents({"status": "failed"}), "revenue": sum(p["amount"] for p in paid), "currency": pricing.CURRENCY, "symbol": pricing.SYMBOL},
        "admins": {"total": database.admins.count_documents({}), "active": database.admins.count_documents({"active": True})},
    }


@router.get("/users")
def users(q: str = "", role: str = "", status: str = "", page: int = 1, limit: int = 25, _: AdminPrincipal = Depends(require_admin)):
    page, limit = _page(page, limit)
    f: dict = {}
    if q.strip():
        f["$or"] = [{"name": _like(q)}, {"email": _like(q)}]
    if role in ("customer", "advocate"):
        f["role"] = role
    if status == "suspended":
        f["suspended"] = True
    elif status in ("pending", "verified", "rejected", "not_submitted"):
        f["kyc_status"] = status
    total = database.users.count_documents(f)
    rows = database.users.find(f).sort("created_at", -1).skip((page - 1) * limit).limit(limit)
    return {"items": [_user_row(u) for u in rows], "total": total, "page": page, "pages": max(1, -(-total // limit))}


@router.get("/users/{user_id}")
def user_detail(user_id: str, _: AdminPrincipal = Depends(require_admin)):
    u = database.users.find_one({"_id": database.oid(user_id)})
    if not u:
        raise HTTPException(404, "User not found")
    uid = u["_id"]
    orders = list(database.translation_requests.find({"client_id": uid}).sort("created_at", -1).limit(10))
    pays = list(database.payments.find({"user_id": uid}).sort("created_at", -1).limit(10))
    return {"user": {**_user_row(u), "suspended_reason": u.get("suspended_reason"), "suspended_at": _ts(u.get("suspended_at"))},
            "counts": {"orders": database.translation_requests.count_documents({"client_id": uid}), "payments": database.payments.count_documents({"user_id": uid}),
                       "jobs": database.certifications.count_documents({"$or": [{"customer_id": uid}, {"advocate_id": uid}]})},
            "orders": [_order_row(r, {uid: u}) for r in orders],
            "payments": [{"id": str(p["_id"]), "at": _ts(p["created_at"]), "label": p.get("label"), "amount": p["amount"], "status": p["status"], "invoice_no": p.get("invoice_no")} for p in pays]}


class SuspendBody(BaseModel):
    reason: str = Field(default="", max_length=300)


def _set_suspended(user_id: str, on: bool, reason: str, request: Request, admin: AdminPrincipal):
    u = database.users.find_one({"_id": database.oid(user_id)})
    if not u:
        raise HTTPException(404, "User not found")
    if bool(u.get("suspended")) == on:
        raise HTTPException(409, "This account is already suspended." if on else "This account isn't suspended.")
    freed = 0
    if on:
        reason = " ".join(reason.split())
        if len(reason) < 3:
            raise HTTPException(422, "Please give a short reason — it is kept in the audit trail.")
        database.users.update_one({"_id": u["_id"]}, {"$set": {"suspended": True, "suspended_reason": reason, "suspended_at": database.now()}})
        if u["role"] == "advocate":   # their offers and in-progress jobs go back to the queue so customers aren't left waiting
            freed = allocation.free_translator(u["_id"], "The translator's account was suspended", by=admin.name)
    else:
        database.users.update_one({"_id": u["_id"]}, {"$unset": {"suspended": "", "suspended_reason": "", "suspended_at": ""}})
    accounts.audit(admin, "user_suspended" if on else "user_unsuspended", target_type="user", target_id=user_id, target_label=u.get("name") or "", ip=client_ip(request), reason=reason or None, jobs_returned_to_queue=(freed or None) if on and u["role"] == "advocate" else None)
    return {"user": _user_row(database.users.find_one({"_id": u["_id"]}))}


@router.post("/users/{user_id}/suspend")
def suspend(user_id: str, body: SuspendBody, request: Request, admin: AdminPrincipal = Depends(require_admin)):
    return _set_suspended(user_id, True, body.reason, request, admin)


@router.post("/users/{user_id}/unsuspend")
def unsuspend(user_id: str, request: Request, admin: AdminPrincipal = Depends(require_admin)):
    return _set_suspended(user_id, False, "", request, admin)


def _order_row(r: dict, people: dict) -> dict:
    c = people.get(r.get("client_id")) or {}
    return {"id": str(r["_id"]), "created_at": _ts(r.get("created_at")), "customer": c.get("name"), "customer_id": str(r.get("client_id") or ""), "document": r.get("original_filename"),
            "from": r.get("source_language"), "to": r.get("target_language"), "pages": r.get("pages"), "status": r["status"], "urgency": r.get("urgency"),
            "payment_status": r.get("payment_status"), "accuracy": (r.get("quality") or {}).get("score")}


@router.get("/requests")
def requests_list(q: str = "", status: str = "", page: int = 1, limit: int = 25, _: AdminPrincipal = Depends(require_admin)):
    page, limit = _page(page, limit)
    f: dict = {}
    if status in ("processing", "completed", "failed"):
        f["status"] = status
    if q.strip():
        ids = [u["_id"] for u in database.users.find({"$or": [{"name": _like(q)}, {"email": _like(q)}]}, {"_id": 1})]
        f["$or"] = [{"original_filename": _like(q)}, {"client_id": {"$in": ids}}]
    total = database.translation_requests.count_documents(f)
    rows = list(database.translation_requests.find(f).sort("created_at", -1).skip((page - 1) * limit).limit(limit))
    people = _names(r.get("client_id") for r in rows)
    return {"items": [_order_row(r, people) for r in rows], "total": total, "page": page, "pages": max(1, -(-total // limit))}


@router.get("/payments")
def payments_list(status: str = "", page: int = 1, limit: int = 25, _: AdminPrincipal = Depends(require_admin)):
    page, limit = _page(page, limit)
    f = {"status": status} if status in ("succeeded", "failed") else {}
    total = database.payments.count_documents(f)
    rows = list(database.payments.find(f).sort("created_at", -1).skip((page - 1) * limit).limit(limit))
    people = _names(p.get("user_id") for p in rows)
    items = [{"id": str(p["_id"]), "at": _ts(p["created_at"]), "customer": (people.get(p.get("user_id")) or {}).get("name"), "label": p.get("label"), "document": p.get("document"),
              "amount": p["amount"], "status": p["status"], "method": p.get("method"), "invoice_no": p.get("invoice_no"), "failure_reason": p.get("failure_reason")} for p in rows]
    ok = list(database.payments.find({"status": "succeeded"}, {"amount": 1}))
    return {"items": items, "total": total, "page": page, "pages": max(1, -(-total // limit)), "revenue": sum(p["amount"] for p in ok), "symbol": pricing.SYMBOL}


def _job_row(c: dict, people: dict) -> dict:
    return {"id": str(c["_id"]), "ref": c.get("ref"), "created_at": _ts(c.get("created_at")), "type": c["type"], "label": pricing.label(c["type"]), "status": c["status"], "stage": allocation.stage(c),
            "pages": c.get("pages"), "amount": c.get("amount"), "urgency": c.get("urgency"), "due_at": _ts(c.get("due_at")), "from": c.get("source_language"), "to": c.get("target_language"),
            "customer": (people.get(c.get("customer_id")) or {}).get("name"), "professional": (people.get(c.get("advocate_id")) or {}).get("name"),
            "professional_id": str(c["advocate_id"]) if c.get("advocate_id") else None, "attempts": c.get("attempts", 0), "assigned_at": _ts(c.get("assigned_at")),
            "offer_expires_at": _ts(c.get("offer_expires_at")) if c["status"] == "assigned" else None, "reassignments": sum(1 for h in c.get("history", []) if h["event"] in ("declined", "timeout", "released", "unavailable"))}


@router.get("/jobs")
def jobs_list(status: str = "", stage: str = "", type: str = "", q: str = "", page: int = 1, limit: int = 25, _: AdminPrincipal = Depends(require_admin)):
    allocation.sweep() if settings.alloc_auto else None
    page, limit = _page(page, limit)
    f: dict = {}
    if status in ("open", "assigned", "in_progress", "completed", "cancelled"):
        f["status"] = status
    if stage == "accepted":
        f.update({"status": "in_progress", "started_at": {"$exists": False}})
    elif stage == "in_progress":
        f.update({"status": "in_progress", "started_at": {"$exists": True}})
    elif stage == "pending":
        f["status"] = "open"
    elif stage in ("assigned", "completed"):
        f["status"] = stage
    if type in pricing.CERTIFICATION_TYPES:
        f["type"] = type
    if q.strip():
        f["ref"] = _like(q)
    total = database.certifications.count_documents(f)
    rows = list(database.certifications.find(f).sort("created_at", -1).skip((page - 1) * limit).limit(limit))
    people = _names([c.get("customer_id") for c in rows] + [c.get("advocate_id") for c in rows])
    return {"items": [_job_row(c, people) for c in rows], "total": total, "page": page, "pages": max(1, -(-total // limit))}


@router.get("/jobs/{job_id}")
def job_detail(job_id: str, _: AdminPrincipal = Depends(require_admin)):
    """The whole lifecycle of one request: who, what, and every step (assigned, accepted, declined, timed out, reassigned, completed)."""
    c = database.certifications.find_one({"_id": database.oid(job_id)})
    if not c:
        raise HTTPException(404, "Job not found")
    people = _names([c.get("customer_id"), c.get("advocate_id")])
    req = database.translation_requests.find_one({"_id": c["request_id"]}) or {}
    usage = req.get("usage") or {}
    return {"job": _job_row(c, people),
            "document": {"name": req.get("original_filename"), "size": req.get("file_size"), "pages": req.get("pages"), "from": req.get("source_language"), "to": req.get("target_language"),
                         "request_ref": req.get("ref"), "tokens": usage.get("total_tokens"), "seconds": usage.get("seconds")},
            "timeline": [{"at": _ts(h["at"]), "event": h["event"], "by": h.get("by"), "professional": h.get("professional"), "note": h.get("note")} for h in c.get("history", [])]}


class ReassignBody(BaseModel):
    action: Literal["release", "assign"]
    professional_id: str | None = None
    reason: str = Field(default="", max_length=300)


@router.post("/jobs/{job_id}/reassign")
def reassign(job_id: str, body: ReassignBody, request: Request, admin: AdminPrincipal = Depends(require_admin)):
    """release = take it off its translator and put it back in the FIFO queue (the previous translator isn't offered it again; the allocator re-offers it);
    assign = offer it to a specific verified, available translator (they must accept). The job's history and the audit trail record it."""
    job = database.certifications.find_one({"_id": database.oid(job_id)})
    if not job:
        raise HTTPException(404, "Job not found")
    if job["status"] not in ("open", "assigned", "in_progress"):
        raise HTTPException(409, "Only pending, offered or in-progress jobs can be reassigned.")
    reason = " ".join(body.reason.split())
    if len(reason) < 3:
        raise HTTPException(422, "Please give a short reason — it is kept in the audit trail.")
    before = job.get("advocate_id")
    if body.action == "release":
        if job["status"] == "open":
            raise HTTPException(409, "This job is already waiting in the queue.")
        if not allocation.release(job["_id"], "released", by=admin.name, note=reason, exclude=True):
            raise HTTPException(409, "This job just changed — please refresh and try again.")
    else:
        pro = database.users.find_one({"_id": database.oid(body.professional_id or "")})
        if not pro or pro["role"] != "advocate":
            raise HTTPException(404, "Professional not found")
        if pro.get("kyc_status") != "verified" or pro.get("suspended"):
            raise HTTPException(409, "That professional isn't verified, or is suspended.")
        if job["type"] not in pricing.eligible_jobs(pro):
            raise HTTPException(409, f"Their account type can't take {pricing.label(job['type'])} jobs.")
        if pro.get("available") is False:
            raise HTTPException(409, "That translator has switched themselves to unavailable.")
        if before != pro["_id"] and allocation.active_count(pro["_id"]) >= settings.alloc_max_active:
            raise HTTPException(409, f"That translator already has {settings.alloc_max_active} active jobs (the limit).")
        if not allocation.assign(job["_id"], pro, by=admin.name, note=reason):
            raise HTTPException(409, "This job just changed — please refresh and try again.")
    c = database.certifications.find_one({"_id": job["_id"]})
    accounts.audit(admin, f"job_{body.action}", target_type="job", target_id=job_id, target_label=c.get("ref") or pricing.label(job["type"]), ip=client_ip(request), reason=reason,
                   previous_professional=str(before) if before else None, new_professional=str(c["advocate_id"]) if c.get("advocate_id") else None, stage=allocation.stage(c))
    return {"job": _job_row(c, _names([c.get("customer_id"), c.get("advocate_id")]))}
