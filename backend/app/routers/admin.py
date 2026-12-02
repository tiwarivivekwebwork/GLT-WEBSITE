import time
from collections import deque
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from .. import db as database
from .. import pricing
from ..config import settings
from ..security import AdminPrincipal, admin_key_matches, client_ip, make_admin_token, require_admin
from ..services import activity, mailer
from ..services import admin_accounts as accounts
from .kyc import DOC_TYPES, public_kyc

router = APIRouter(prefix="/api/admin", tags=["admin (KYC review)"])

Status = Literal["pending", "verified", "rejected"]
STATUSES: tuple[str, ...] = ("pending", "verified", "rejected")
MIN_REASON = 5
LIST_LIMIT = 500


# ---------- Sign-in (with brute-force protection) ----------
class _LoginThrottle:
    """In-memory: 5 wrong keys per address and 40 overall within 15 minutes locks sign-in until the window passes."""

    def __init__(self, per_ip: int = 5, overall: int = 40, window: int = 15 * 60):
        self.per_ip, self.overall, self.window = per_ip, overall, window
        self.by_ip: dict[str, deque[float]] = {}
        self.all: deque[float] = deque()

    def _trim(self, q: "deque[float]", now: float) -> None:
        while q and now - q[0] > self.window:
            q.popleft()

    def wait(self, ip: str) -> int:
        """Seconds the caller must wait (0 = allowed)."""
        now = time.monotonic()
        self._trim(self.all, now)
        mine = self.by_ip.get(ip, deque())
        self._trim(mine, now)
        for q, cap in ((mine, self.per_ip), (self.all, self.overall)):
            if len(q) >= cap:
                return max(1, int(self.window - (now - q[0])))
        return 0

    def failed(self, ip: str) -> None:
        now = time.monotonic()
        self.by_ip.setdefault(ip, deque()).append(now)
        self.all.append(now)

    def succeeded(self, ip: str) -> None:
        self.by_ip.pop(ip, None)

    def reset(self) -> None:
        self.by_ip.clear()
        self.all.clear()


throttle = _LoginThrottle()


class LoginBody(BaseModel):
    key: str = Field(max_length=500)


@router.post("/login")
def admin_login(body: LoginBody, request: Request):
    """Exchange the administrator key for a 2-hour session token."""
    if not settings.admin_key and not accounts.any_accounts():
        raise HTTPException(503, "Admin review is disabled. Set ADMIN_KEY in .env and restart to enable it.")
    if not accounts.key_login_allowed():
        raise HTTPException(403, "Signing in with the admin key is switched off. Please sign in with your admin account.")
    ip = client_ip(request)
    wait = throttle.wait(ip)
    if wait:
        activity.security("admin_login_blocked", "Admin sign-in blocked: too many incorrect attempts", ip=ip)
        raise HTTPException(429, f"Too many incorrect attempts. Please try again in {max(1, round(wait / 60))} minute(s).")
    if not admin_key_matches(body.key):
        throttle.failed(ip)
        activity.security("admin_login_failed", "Failed admin sign-in: wrong key", ip=ip, role="admin")
        raise HTTPException(401, "Invalid admin key")
    throttle.succeeded(ip)
    activity.security("admin_login_ok", "Admin signed in (admin key)", "info", ip=ip, role="admin")
    accounts.audit(AdminPrincipal(None, "Admin key", None, accounts.SUPER, "key"), "login", ip=ip)
    return {"token": make_admin_token(), "expires_in": settings.admin_session_seconds}


# ---------- Reviewing applications ----------
def _row(rec: dict, user: dict | None) -> dict:
    out = public_kyc(rec) or {}
    kind = rec.get("provider_type") or (user or {}).get("provider_type") or pricing.DEFAULT_PROVIDER
    out.update({
        "user_id": str(rec["user_id"]), "account_name": (user or {}).get("name"), "account_email": (user or {}).get("email"),
        "role": (user or {}).get("role", "advocate"), "provider_type": kind,
        "provider_label": pricing.PROVIDER_TYPES.get(kind, {}).get("label", kind), "decided_at": out.get("decided_at"),
    })
    return out


@router.get("/kyc", dependencies=[Depends(require_admin)])
def list_kyc(status: Status = "pending"):
    """Applications with the given status, plus a count for every status (for the tab badges)."""
    sort = [("submitted_at", 1)] if status == "pending" else [("decided_at", -1), ("submitted_at", -1)]
    records = list(database.kyc.find({"status": status}).sort(sort).limit(LIST_LIMIT))
    users = {u["_id"]: u for u in database.users.find({"_id": {"$in": [r["user_id"] for r in records]}}, {"name": 1, "email": 1, "role": 1, "provider_type": 1})}
    return {
        "submissions": [_row(r, users.get(r["user_id"])) for r in records],
        "counts": {s: database.kyc.count_documents({"status": s}) for s in STATUSES},
    }


class Decision(BaseModel):
    decision: Literal["verified", "rejected"]
    note: str = Field(default="", max_length=1000)


def _tell_applicant(user: dict | None, name: str, decision: str, note: str) -> None:
    """Best-effort e-mail so the applicant doesn't have to keep checking. Never blocks or fails the admin's action."""
    if not user or not user.get("email"):
        return
    if decision == "verified":
        subject, body = "Your GLT verification was approved", f"Hello {name},\n\nYour verification has been approved. Your professional portal is now fully unlocked.\n" + (f"\nNote from our team: {note}\n" if note else "")
    else:
        subject, body = "Your GLT verification needs attention", f"Hello {name},\n\nWe couldn't approve your verification yet.\n\nReason: {note}\n\nSign in, open Verification, correct your details and submit again."
    try:
        mailer.send(user["email"], subject, body)
    except Exception as exc:  # noqa: BLE001 - a mail outage must never undo or block a decision
        print(f"[GLT] could not e-mail the applicant: {exc}")


@router.post("/kyc/{user_id}/decision", dependencies=[Depends(require_admin)])
def decide(user_id: str, body: Decision, request: Request, admin: AdminPrincipal = Depends(require_admin)):
    uid = database.oid(user_id)
    note = body.note.strip()
    if body.decision == "rejected" and len(note) < MIN_REASON:
        raise HTTPException(422, f"Please give the applicant a reason (at least {MIN_REASON} characters) so they know what to fix.")
    now = database.now()
    # Atomic: only moves a record that isn't already in the requested state, so a double click or two admins can't clash.
    before = database.kyc.find_one_and_update(
        {"user_id": uid, "status": {"$in": list(STATUSES), "$ne": body.decision}},
        {"$set": {"status": body.decision, "reviewer_note": note[:500], "decided_at": now, "method": "manual review", "reviewed_by": admin.name}},
    )
    if not before:
        if database.kyc.find_one({"user_id": uid}, {"_id": 1}):
            return {"user_id": user_id, "status": body.decision, "unchanged": True, "released_jobs": 0}
        raise HTTPException(404, "No KYC submission for that user")

    database.users.update_one({"_id": uid}, {"$set": {"kyc_status": body.decision}})
    released = 0
    if body.decision == "rejected":
        # A professional who loses verification can't finish their jobs: put them back on the board for someone else.
        released = database.certifications.update_many(
            {"advocate_id": uid, "status": "in_progress"},
            {"$set": {"status": "open", "advocate_id": None, "released_at": now, "release_reason": "Professional's verification was revoked"}, "$unset": {"accepted_at": ""}},
        ).modified_count
    database.admin_audit.insert_one({
        "at": now, "action": body.decision, "user_id": uid, "from": before.get("status"), "to": body.decision, "note": note[:500],
        "released_jobs": released, "ip": request.client.host if request.client else None,
    })
    accounts.audit(admin, f"kyc_{body.decision}", target_type="user", target_id=str(uid), target_label=before.get("full_name") or "", ip=client_ip(request),
                   note=note[:200] or None, previous=before.get("status"), released_jobs=released or None)
    activity.security("kyc_decision", f"Admin {body.decision} a verification application", "info", ip=client_ip(request), role="admin",
                      target_user=str(uid), decision=body.decision, previous=before.get("status"), released_jobs=released)
    _tell_applicant(database.users.find_one({"_id": uid}, {"email": 1}), before.get("full_name") or "there", body.decision, note)
    return {"user_id": user_id, "status": body.decision, "unchanged": False, "released_jobs": released}


@router.get("/kyc/{user_id}/document/{which}", dependencies=[Depends(require_admin)])
def view_document(user_id: str, which: Literal["id", "credential"], request: Request, admin: AdminPrincipal = Depends(require_admin)):
    uid = database.oid(user_id)  # validates the id: it is used to build a folder path, so it must never be free text
    rec = database.kyc.find_one({"user_id": uid})
    name = (rec.get("id_doc") if which == "id" else rec.get("credential_doc") or rec.get("bar_doc")) if rec else None
    path = settings.upload_dir / "_kyc" / str(uid) / (name or "")
    if not name or not path.is_file():
        raise HTTPException(404, "Document not found")
    accounts.audit(admin, "kyc_document_viewed", target_type="user", target_id=str(uid), target_label=rec.get("full_name") or "", ip=client_ip(request), document=which)
    activity.security("kyc_document_viewed", f"Admin opened a verification document ({which})", "info", ip=client_ip(request), role="admin", target_user=str(uid), document=which)
    # Sensitive: never cached, never sniffed, shown in the browser rather than saved
    return FileResponse(
        path, media_type=DOC_TYPES.get(path.suffix.lower(), "application/octet-stream"),
        headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff", "Content-Disposition": "inline"},
    )
