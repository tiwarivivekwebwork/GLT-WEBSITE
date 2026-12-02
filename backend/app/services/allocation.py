"""Translator allocation: a FIFO queue per category, fair workload spread, offers that expire, and a full history.

How it works
  * A paid certification order is a job with status "open" (= pending, in its category's queue).
  * dispatch() walks the open jobs OLDEST FIRST. For each, it picks among the verified, available, not-suspended translators whose
    type may do that category the one with the FEWEST active jobs (offered + in progress), breaking ties by who was given work
    longest ago. A translator at the workload limit is skipped. The job becomes "assigned" (an offer) and the translator is notified.
  * The translator accepts (-> "in_progress"), or declines. An offer nobody answers within ALLOC_RESPONSE_MINUTES expires. A declined
    or expired offer returns to the queue (keeping its original place) and is not offered to the same person again.
  * A job with no one to give it to stays "open": translators can still claim it from the job board (the original behaviour),
    which also respects the workload limit.
  * Concurrency: one lock serialises dispatching inside a process, and every state change is an atomic "update where status is X"
    so two requests can never take the same job. A post-check rolls back an assignment that would exceed the limit (multi-process).
  * Every step is appended to the job's `history`, so "who got it, when, and why it moved" can always be answered.
"""
import logging
import threading
from datetime import datetime, timedelta, timezone

from pymongo import ReturnDocument

from .. import db as database
from .. import pricing
from ..config import settings
from . import activity, notifications

log = logging.getLogger("glt.alloc")
_LOCK = threading.RLock()
ACTIVE = ("assigned", "in_progress")
EPOCH = datetime(1970, 1, 1, tzinfo=timezone.utc)


def _aware(dt):
    return dt if dt is None or dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def stage(job: dict) -> str:
    """The lifecycle stage shown to admins: pending, assigned, accepted, in_progress, completed, cancelled."""
    s = job["status"]
    if s == "open":
        return "pending"
    if s == "in_progress":
        return "in_progress" if job.get("started_at") else "accepted"
    return s


def event(job_id, name: str, by: str = "system", pro=None, note: str = "") -> dict:
    """Append one entry to a job's history; returns it."""
    entry = {"at": database.now(), "event": name, "by": by, "note": (note or "")[:300] or None}
    if pro is not None:
        entry["professional_id"] = str(pro["_id"]) if isinstance(pro, dict) else str(pro)
        if isinstance(pro, dict):
            entry["professional"] = pro.get("name")
    database.certifications.update_one({"_id": job_id}, {"$push": {"history": entry}})
    return entry


def active_count(pro_id) -> int:
    return database.certifications.count_documents({"advocate_id": pro_id, "status": {"$in": list(ACTIVE)}})


def eligible_query(job_type: str) -> dict:
    types = [t for t, spec in pricing.PROVIDER_TYPES.items() if job_type in spec["jobs"]]
    q: dict = {"role": "advocate", "kyc_status": "verified", "suspended": {"$ne": True}, "available": {"$ne": False}}
    q["$or"] = [{"provider_type": {"$in": types}}] + ([{"provider_type": {"$exists": False}}, {"provider_type": None}] if pricing.DEFAULT_PROVIDER in types else [])
    return q


def pick_translator(job: dict, limit: int | None = None) -> dict | None:
    """Fairest eligible translator: fewest active jobs, then the one given work longest ago. None if everyone is busy or unavailable."""
    limit = limit or settings.alloc_max_active
    skip = {str(x) for x in job.get("declined_by", [])}
    ranked = []
    for pro in database.users.find(eligible_query(job["type"])):
        if str(pro["_id"]) in skip:
            continue
        n = active_count(pro["_id"])
        if n < limit:
            ranked.append((n, _aware(pro.get("last_assigned_at")) or EPOCH, str(pro["_id"]), pro))
    ranked.sort(key=lambda r: r[:3])
    return ranked[0][3] if ranked else None


def _offer(job: dict, pro: dict, by: str = "system", note: str = "") -> dict | None:
    """Atomically turn an open job into an offer to `pro`. None if someone else got there first."""
    now = database.now()
    won = database.certifications.find_one_and_update(
        {"_id": job["_id"], "status": "open"},
        {"$set": {"status": "assigned", "advocate_id": pro["_id"], "assigned_at": now, "offer_expires_at": now + timedelta(minutes=settings.alloc_response_minutes), "assigned_by": by},
         "$inc": {"attempts": 1}}, return_document=ReturnDocument.AFTER)
    if not won:
        return None
    if active_count(pro["_id"]) > max(settings.alloc_max_active, 1) and by == "system":   # a parallel worker filled the last slot: undo
        database.certifications.update_one({"_id": job["_id"], "status": "assigned", "advocate_id": pro["_id"]},
                                           {"$set": {"status": "open", "advocate_id": None}, "$unset": {"offer_expires_at": "", "assigned_at": ""}, "$inc": {"attempts": -1}})
        return None
    database.users.update_one({"_id": pro["_id"]}, {"$set": {"last_assigned_at": now}})
    event(job["_id"], "assigned", by, pro, note)
    label = pricing.label(job["type"])
    notifications.notify(pro["_id"], f"New {label} job offered", f"{job.get('pages', '?')} page(s) · {job.get('source_language') or 'Auto'} → {job.get('target_language')}. "
                         f"Accept it within {settings.alloc_response_minutes} minutes or it goes to the next translator.", kind="assignment", job_id=job["_id"], request_id=job.get("request_id"))
    notifications.notify(job["customer_id"], "A translator has been assigned", f"Your {label} order has been offered to a verified professional. We'll tell you when they accept.",
                         kind="progress", job_id=job["_id"], request_id=job.get("request_id"), email=False)
    activity.log("system", f"Job offered: {label}", "info", user=pro["_id"], role="advocate", event="job_assigned", job_id=str(job["_id"]), request_id=str(job.get("request_id")), by=by)
    return won


def dispatch(job_type: str | None = None) -> int:
    """Offer open jobs, oldest first. Returns how many were offered. No-op when ALLOC_AUTO is off."""
    if not settings.alloc_auto:
        return 0
    offered = 0
    with _LOCK:
        _expire_offers()
        q: dict = {"status": "open"}
        if job_type:
            q["type"] = job_type
        for job in database.certifications.find(q).sort("created_at", 1):   # FIFO
            pro = pick_translator(job)
            if pro and _offer(job, pro):
                offered += 1
    return offered


def _expire_offers() -> int:
    n = 0
    for job in list(database.certifications.find({"status": "assigned", "offer_expires_at": {"$lt": database.now()}})):
        if release(job["_id"], "timeout", by="system", note=f"No answer within {settings.alloc_response_minutes} minutes", redispatch=False, only=("assigned",)):
            n += 1
    return n


def sweep() -> int:
    """Expire unanswered offers and re-offer the queue. Safe to call at any time (the server calls it every minute)."""
    with _LOCK:
        n = _expire_offers()
        dispatch()
    return n


def release(job_id, name: str, *, by: str = "system", note: str = "", exclude: bool = True, redispatch: bool = True, only: tuple = ACTIVE) -> dict | None:
    """Take a job away from its translator and put it back in the queue (at its original place). `name` = declined / timeout /
    released / unavailable. By default the same translator is not offered this job again."""
    job = database.certifications.find_one({"_id": job_id, "status": {"$in": list(only)}})
    if not job or not job.get("advocate_id"):
        return None
    pro = database.users.find_one({"_id": job["advocate_id"]}, {"name": 1})
    update: dict = {"$set": {"status": "open", "advocate_id": None}, "$unset": {"offer_expires_at": "", "assigned_at": "", "accepted_at": "", "started_at": "", "assigned_by": ""}}
    if exclude:
        update["$addToSet"] = {"declined_by": job["advocate_id"]}
    back = database.certifications.find_one_and_update({"_id": job_id, "status": job["status"], "advocate_id": job["advocate_id"]}, update, return_document=ReturnDocument.AFTER)
    if not back:
        return None
    event(job_id, name, by, pro or job["advocate_id"], note)
    label = pricing.label(job["type"])
    if name == "timeout":
        notifications.notify(job["advocate_id"], f"{label} offer expired", "You didn't respond in time, so the job was offered to someone else.", kind="assignment", job_id=job_id, request_id=job.get("request_id"), email=False)
    elif name in ("released", "unavailable"):
        notifications.notify(job["advocate_id"], f"A {label} job was taken off you", note or "An administrator moved this job.", kind="assignment", job_id=job_id, request_id=job.get("request_id"))
    if name != "declined":   # (a customer needn't hear about every polite decline)
        notifications.notify(job["customer_id"], "Your order is being re-assigned", f"Your {label} order is back in the queue and will be offered to another translator.", kind="progress", job_id=job_id, request_id=job.get("request_id"), email=False)
    activity.log("system", f"Job back in the queue ({name}): {label}", "warn" if name in ("timeout", "unavailable") else "info", user=job["advocate_id"], role="advocate",
                 event=f"job_{name}", job_id=str(job_id), request_id=str(job.get("request_id")), by=by, note=note or None)
    if redispatch:
        dispatch(job["type"])
    return back


def assign(job_id, pro: dict, *, by: str, note: str = "") -> dict | None:
    """Administrator hands a pending job to a specific translator (an offer they must accept). Respects the workload limit."""
    with _LOCK:
        job = database.certifications.find_one({"_id": job_id})
        if not job:
            return None
        if job["status"] in ("assigned", "in_progress"):
            release(job_id, "released", by=by, note=note or "Reassigned by an administrator", exclude=False, redispatch=False)
        return _offer(database.certifications.find_one({"_id": job_id}), pro, by=by, note=note)


def accept(job_id, user: dict) -> dict | None:
    """The translator accepts an offer made to them, or claims an open job from the board. Atomic: only one claimant can win."""
    eligible = pricing.eligible_jobs(user)
    with _LOCK:
        mine = database.certifications.find_one_and_update(
            {"_id": job_id, "status": "assigned", "advocate_id": user["_id"], "type": {"$in": eligible}},
            {"$set": {"status": "in_progress", "accepted_at": database.now()}, "$unset": {"offer_expires_at": ""}}, return_document=ReturnDocument.AFTER)
        how = "accepted"
        if not mine:
            if user.get("available") is False:
                raise PermissionError("You are set to unavailable. Switch availability on to take jobs.")
            if active_count(user["_id"]) >= settings.alloc_max_active:
                raise PermissionError(f"You already have {settings.alloc_max_active} active jobs. Finish one before taking another.")
            mine = database.certifications.find_one_and_update(
                {"_id": job_id, "status": "open", "type": {"$in": eligible}},
                {"$set": {"status": "in_progress", "advocate_id": user["_id"], "accepted_at": database.now(), "assigned_by": "self"}, "$inc": {"attempts": 1}}, return_document=ReturnDocument.AFTER)
            how = "claimed"
    if not mine:
        return None
    event(job_id, how, user.get("name") or "translator", user)
    notifications.notify(mine["customer_id"], "Your translator has started", f"A verified professional accepted your {pricing.label(mine['type'])} order.", kind="progress", job_id=job_id, request_id=mine.get("request_id"), email=False)
    return mine


def set_available(user: dict, available: bool) -> int:
    """Availability switch. Going unavailable returns the translator's un-accepted offers to the queue."""
    database.users.update_one({"_id": user["_id"]}, {"$set": {"available": available}})
    n = 0
    if not available:
        for job in list(database.certifications.find({"advocate_id": user["_id"], "status": "assigned"})):
            n += 1 if release(job["_id"], "unavailable", by="system", note="The translator became unavailable", exclude=True, redispatch=False) else 0
    dispatch()
    return n


def free_translator(user_id, reason: str, by: str = "system") -> int:
    """A translator was suspended / removed: every offer AND in-progress job returns to the queue."""
    n = 0
    for job in list(database.certifications.find({"advocate_id": user_id, "status": {"$in": list(ACTIVE)}})):
        n += 1 if release(job["_id"], "unavailable", by=by, note=reason, exclude=True, redispatch=False) else 0
    dispatch()
    return n


def workload(pro_id) -> dict:
    return {"offered": database.certifications.count_documents({"advocate_id": pro_id, "status": "assigned"}),
            "in_progress": database.certifications.count_documents({"advocate_id": pro_id, "status": "in_progress"}), "limit": settings.alloc_max_active}
