"""Admin monitoring of translator allocation and AI token use: queue health, translator workload, reassignment history,
and token consumption per document / customer / translator. Read-only; actions (reassign, suspend) live in admin_ops."""
from collections import defaultdict
from datetime import timedelta

from fastapi import APIRouter, Depends, Query

from .. import db as database
from .. import pricing
from ..config import settings
from ..security import AdminPrincipal, require_admin
from ..services import allocation
from .admin_ops import _like, _names, _page, _stage_counts, _ts

router = APIRouter(prefix="/api/admin", tags=["admin monitoring"], dependencies=[Depends(require_admin)])


def _hours(a, b) -> float | None:
    if not a or not b:
        return None
    return max(0.0, (allocation._aware(b) - allocation._aware(a)).total_seconds() / 3600)


def _avg(values: list[float]) -> float | None:
    return round(sum(values) / len(values), 2) if values else None


@router.get("/dispatch")
def dispatch_overview():
    """One consolidated view: stage counts, per-category queue and translator availability, completion times, failures, reassignment history."""
    allocation.sweep() if settings.alloc_auto else None
    C = database.certifications
    jobs = list(C.find({}, {"type": 1, "status": 1, "created_at": 1, "accepted_at": 1, "completed_at": 1, "started_at": 1, "history": 1, "ref": 1, "advocate_id": 1, "customer_id": 1}))
    done = [j for j in jobs if j["status"] == "completed"]
    categories = []
    for t in pricing.CERTIFICATION_TYPES:
        pros = list(database.users.find(allocation.eligible_query(t).copy() | {}, {"name": 1, "available": 1}))
        # eligible_query already requires verified + not suspended + available; "busy" = at the workload limit
        everyone = list(database.users.find({k: v for k, v in allocation.eligible_query(t).items() if k != "available"}, {"name": 1, "available": 1}))
        busy = sum(1 for p in pros if allocation.active_count(p["_id"]) >= settings.alloc_max_active)
        categories.append({"type": t, "label": pricing.label(t), "translators": len(everyone), "available": len(pros) - busy, "busy": busy, "unavailable": len(everyone) - len(pros),
                           "pending": sum(1 for j in jobs if j["type"] == t and j["status"] == "open"), "assigned": sum(1 for j in jobs if j["type"] == t and j["status"] == "assigned"),
                           "in_progress": sum(1 for j in jobs if j["type"] == t and j["status"] == "in_progress"), "completed": sum(1 for j in done if j["type"] == t),
                           "avg_hours": _avg([h for h in (_hours(j.get("created_at"), j.get("completed_at")) for j in done if j["type"] == t) if h is not None])})
    moves = []
    for j in jobs:
        for h in j.get("history", []):
            if h["event"] in ("declined", "timeout", "released", "unavailable"):
                moves.append({"at": h["at"], "job_id": str(j["_id"]), "ref": j.get("ref"), "type": pricing.label(j["type"]), "event": h["event"], "professional": h.get("professional"), "by": h.get("by"), "note": h.get("note")})
    moves.sort(key=lambda m: m["at"], reverse=True)
    failed = list(database.translation_requests.find({"status": "failed"}).sort("created_at", -1).limit(10))
    people = _names(f.get("client_id") for f in failed)
    reqs = database.translation_requests
    return {
        "stages": _stage_counts(), "requests": {"total": reqs.count_documents({}), "processing": reqs.count_documents({"status": "processing"}), "completed": reqs.count_documents({"status": "completed"}), "failed": reqs.count_documents({"status": "failed"})},
        "jobs_total": len(jobs), "categories": categories,
        "avg_hours": {"order_to_complete": _avg([h for h in (_hours(j.get("created_at"), j.get("completed_at")) for j in done) if h is not None]),
                      "accept_to_complete": _avg([h for h in (_hours(j.get("accepted_at"), j.get("completed_at")) for j in done) if h is not None]),
                      "queue_wait": _avg([h for h in (_hours(j.get("created_at"), j.get("accepted_at")) for j in jobs if j.get("accepted_at")) if h is not None])},
        "avg_translation_seconds": _avg([r["usage"]["seconds"] for r in reqs.find({"status": "completed", "usage.seconds": {"$exists": True}}, {"usage": 1}) if r["usage"].get("seconds") is not None]),
        "reassignments": [{**m, "at": _ts(m["at"])} for m in moves[:25]], "reassignment_total": len(moves),
        "failures": [{"id": str(f["_id"]), "ref": f.get("ref"), "document": f.get("original_filename"), "customer": (people.get(f.get("client_id")) or {}).get("name"), "error": (f.get("translation_error") or "")[:200], "at": _ts(f.get("created_at"))} for f in failed],
        "limits": {"max_active": settings.alloc_max_active, "response_minutes": settings.alloc_response_minutes, "auto": settings.alloc_auto},
    }


@router.get("/translators")
def translators(category: str = "", q: str = "", page: int = 1, limit: int = 25):
    """Every professional with their workload and track record."""
    page, limit = _page(page, limit)
    f: dict = {"role": "advocate"}
    if category in pricing.CERTIFICATION_TYPES:
        f["provider_type"] = {"$in": [t for t, spec in pricing.PROVIDER_TYPES.items() if category in spec["jobs"]]}
    if q.strip():
        f["$or"] = [{"name": _like(q)}, {"email": _like(q)}]
    total = database.users.count_documents(f)
    rows = list(database.users.find(f).sort("name", 1).skip((page - 1) * limit).limit(limit))
    ids = [r["_id"] for r in rows]
    stats: dict = defaultdict(lambda: {"offered": 0, "in_progress": 0, "completed": 0, "declined": 0, "timeouts": 0, "hours": []})
    for j in database.certifications.find({"$or": [{"advocate_id": {"$in": ids}}, {"history.professional_id": {"$in": [str(i) for i in ids]}}]}):
        if j.get("advocate_id") in ids:
            st = stats[j["advocate_id"]]
            st["offered"] += j["status"] == "assigned"; st["in_progress"] += j["status"] == "in_progress"; st["completed"] += j["status"] == "completed"
            if j["status"] == "completed" and (h := _hours(j.get("accepted_at"), j.get("completed_at"))) is not None:
                st["hours"].append(h)
        for h in j.get("history", []):
            pid = h.get("professional_id")
            if pid and h["event"] in ("declined", "timeout"):
                key = next((i for i in ids if str(i) == pid), None)
                if key:
                    stats[key]["declined" if h["event"] == "declined" else "timeouts"] += 1
    items = []
    for r in rows:
        st = stats[r["_id"]]
        active = st["offered"] + st["in_progress"]
        items.append({"id": str(r["_id"]), "name": r["name"], "type": pricing.label(pricing.provider_of(r)), "provider_type": pricing.provider_of(r), "country": r.get("country"), "kyc_status": r.get("kyc_status"),
                      "suspended": bool(r.get("suspended")), "available": r.get("available") is not False, "offered": st["offered"], "in_progress": st["in_progress"], "active": active, "limit": settings.alloc_max_active,
                      "state": "suspended" if r.get("suspended") else "not verified" if r.get("kyc_status") != "verified" else "unavailable" if r.get("available") is False else "busy" if active >= settings.alloc_max_active else "available",
                      "completed": st["completed"], "declined": st["declined"], "timeouts": st["timeouts"], "avg_hours": _avg(st["hours"]), "last_assigned_at": _ts(r.get("last_assigned_at"))})
    return {"items": items, "total": total, "page": page, "pages": max(1, -(-total // limit))}


@router.get("/tokens")
def tokens(q: str = "", status: str = "", customer: str = "", page: int = 1, limit: int = 25):
    """AI token use per document (real counts from the AI service where reported, otherwise clearly-marked estimates), plus roll-ups per customer and per translator."""
    page, limit = _page(page, limit)
    R = database.translation_requests
    f: dict = {"usage": {"$exists": True}}
    if status in ("completed", "failed"):
        f["status"] = status
    if customer.strip():
        f["client_id"] = database.oid(customer)
    if q.strip():
        ids = [u["_id"] for u in database.users.find({"$or": [{"name": _like(q)}, {"email": _like(q)}]}, {"_id": 1}).limit(200)]
        f["$or"] = [{"original_filename": _like(q)}, {"ref": _like(q)}, {"client_id": {"$in": ids}}]
    total = R.count_documents(f)
    rows = list(R.find(f, {"translated_text": 0}).sort("created_at", -1).skip((page - 1) * limit).limit(limit))
    people = _names(r.get("client_id") for r in rows)
    items = [{"id": str(r["_id"]), "ref": r.get("ref"), "document": r["original_filename"], "customer": (people.get(r.get("client_id")) or {}).get("name"), "customer_id": str(r["client_id"]),
              "size_bytes": r.get("file_size"), "pages": r.get("pages"), "from": r.get("source_language"), "to": r["target_language"], "type": (r.get("translation_type") or "ai").upper(), "status": r["status"],
              "input_tokens": r["usage"].get("input_tokens", 0), "output_tokens": r["usage"].get("output_tokens", 0), "total_tokens": r["usage"].get("total_tokens", 0),
              "basis": r["usage"].get("basis") or ("estimated" if r["usage"].get("estimated") else "actual"), "seconds": r["usage"].get("seconds"), "started_at": _ts(r.get("started_at")),
              "completed_at": _ts(r.get("completed_at")), "created_at": _ts(r.get("created_at")), "cached_segments": r["usage"].get("cached_segments"), "segments": r["usage"].get("segments")} for r in rows]

    # roll-ups over every document that has usage
    allrows = list(R.find({"usage": {"$exists": True}}, {"client_id": 1, "usage": 1, "pages": 1}))
    by_c: dict = defaultdict(lambda: {"documents": 0, "tokens": 0, "input": 0, "output": 0, "pages": 0, "estimated": 0})
    for r in allrows:
        c = by_c[r["client_id"]]; u = r["usage"]
        c["documents"] += 1; c["tokens"] += u.get("total_tokens", 0); c["input"] += u.get("input_tokens", 0); c["output"] += u.get("output_tokens", 0); c["pages"] += r.get("pages") or 0
        c["estimated"] += 1 if u.get("estimated") else 0
    top = sorted(by_c.items(), key=lambda kv: kv[1]["tokens"], reverse=True)[:15]
    names = _names(k for k, _ in top)
    by_customer = [{"customer_id": str(k), "customer": (names.get(k) or {}).get("name"), **v} for k, v in top]
    by_t: dict = defaultdict(lambda: {"jobs": 0, "tokens": 0, "documents": set()})
    tok_of = {r["_id"]: r["usage"].get("total_tokens", 0) for r in allrows}
    for j in database.certifications.find({"advocate_id": {"$ne": None}}, {"advocate_id": 1, "request_id": 1}):
        t = by_t[j["advocate_id"]]
        t["jobs"] += 1
        if j["request_id"] not in t["documents"]:
            t["documents"].add(j["request_id"]); t["tokens"] += tok_of.get(j["request_id"], 0)
    tn = _names(by_t.keys())
    by_translator = sorted(({"professional_id": str(k), "professional": (tn.get(k) or {}).get("name"), "jobs": v["jobs"], "documents": len(v["documents"]), "tokens": v["tokens"]} for k, v in by_t.items()), key=lambda x: x["tokens"], reverse=True)[:15]
    return {"items": items, "total": total, "page": page, "pages": max(1, -(-total // limit)),
            "totals": {"documents": len(allrows), "tokens": sum(r["usage"].get("total_tokens", 0) for r in allrows), "input": sum(r["usage"].get("input_tokens", 0) for r in allrows),
                       "output": sum(r["usage"].get("output_tokens", 0) for r in allrows), "estimated_documents": sum(1 for r in allrows if r["usage"].get("estimated"))},
            "by_customer": by_customer, "by_translator": by_translator,
            "note": "Translators don't consume AI tokens themselves; the per-translator figures are the AI tokens spent on the documents they certified."}
