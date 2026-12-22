"""Admin → Logs: backend activity, API requests, errors, translation usage and system performance.

Everything here needs the admin session (same sign-in as the KYC review); customers and professionals can never reach it."""

import math

import os

import re

import os

import sys

import shutil

import time

from datetime import timedelta



from fastapi import APIRouter, Depends, Query



from .. import db as database

from ..config import settings

from ..security import require_admin

from ..services import cache

from ..services.activity import KINDS, LEVELS



router = APIRouter(prefix="/api/admin/logs", tags=["admin (logs)"], dependencies=[Depends(require_admin)])

STARTED = time.time()

MAX_PAGE = 200

SUMMARY_CAP = 50_000   # documents read to build the summary (a window with more traffic is sampled from its newest entries)





def _since(hours: int):

    return database.now() - timedelta(hours=hours)





def _percentile(sorted_values: list[float], p: float) -> float:

    if not sorted_values:

        return 0.0

    return sorted_values[min(len(sorted_values) - 1, max(0, math.ceil(p / 100 * len(sorted_values)) - 1))]





def _breakdown(done: list[dict], field: str, top: int = 12) -> list[dict]:

    """Token use grouped by `field` of the translation log (language, document type…). `tokens_per_page` and `cost_index` (1.0 = the

    average over everything) are the numbers to look at when deciding what each kind of document should cost."""

    groups: dict[str, dict] = {}

    for d in done:

        m = d["meta"]

        g = groups.setdefault(str(m.get(field) or "Unknown"), {"name": str(m.get(field) or "Unknown"), "documents": 0, "tokens": 0, "pages": 0, "cached": 0, "segments": 0})

        g["documents"] += 1

        g["tokens"] += m.get("total_tokens") or 0

        g["pages"] += m.get("pages") or 0

        g["cached"] += m.get("cached_segments") or 0

        g["segments"] += m.get("segments") or 0

    all_tokens, all_pages = sum(g["tokens"] for g in groups.values()), sum(g["pages"] for g in groups.values())

    base = all_tokens / all_pages if all_pages else 0

    rows = []

    for g in groups.values():

        per_page = g["tokens"] / g["pages"] if g["pages"] else 0

        rows.append({**g, "avg_tokens": round(g["tokens"] / g["documents"]), "tokens_per_page": round(per_page),

                     "cost_index": round(per_page / base, 2) if base else None,

                     "cache_hit_rate": round(100 * g["cached"] / g["segments"]) if g["segments"] else 0})

    return sorted(rows, key=lambda r: r["tokens"], reverse=True)[:top]





def _public(doc: dict) -> dict:

    out = database.serialize(doc)

    out.pop("meta", None) if not doc.get("meta") else None

    return out





@router.get("")

def list_logs(

    kind: str = Query("", description="request, translation, payment, auth, error or system (empty = all)"),

    level: str = Query("", description="info, warn or error (empty = all)"),

    q: str = Query("", max_length=100, description="text in the message or route"),

    status_from: int = Query(0, ge=0, le=599),

    hours: int = Query(24, ge=1, le=24 * 90),

    limit: int = Query(50, ge=1, le=MAX_PAGE),

    offset: int = Query(0, ge=0, le=100_000),

):

    flt: dict = {"at": {"$gte": _since(hours)}}

    if kind in KINDS:

        flt["kind"] = kind

    if level in LEVELS:

        flt["level"] = level

    if status_from:

        flt["status"] = {"$gte": status_from}

    if q.strip():

        rx = {"$regex": re.escape(q.strip()), "$options": "i"}

        flt["$or"] = [{"message": rx}, {"path": rx}]

    cursor = database.activity_logs.find(flt).sort("at", -1).skip(offset).limit(limit)

    rows = [_public(d) for d in cursor]

    total = database.activity_logs.count_documents(flt)

    return {"logs": rows, "total": total, "offset": offset, "limit": limit, "has_more": offset + len(rows) < total}





def _rss_mb() -> float:
    """Return this server process's resident memory (RSS) in MB.

    psutil is used when installed. Linux has a /proc fallback. On platforms
    without either source, return 0 instead of breaking the admin endpoint.
    """
    try:
        import psutil  # Optional, cross-platform dependency.
        return round(psutil.Process(os.getpid()).memory_info().rss / 1_048_576, 1)
    except ImportError:
        pass
    except (OSError, ValueError):
        pass

    try:
        with open("/proc/self/statm", encoding="utf-8") as statm:
            resident_pages = int(statm.read().split()[1])
        return round(resident_pages * os.sysconf("SC_PAGE_SIZE") / 1_048_576, 1)
    except (OSError, ValueError, IndexError, AttributeError):
        return 0.0


@router.get("/summary")

def summary(hours: int = Query(24, ge=1, le=24 * 30)):

    since = _since(hours)

    docs = list(database.activity_logs.find({"at": {"$gte": since}}).sort("at", -1).limit(SUMMARY_CAP))



    reqs = [d for d in docs if d["kind"] in ("request", "error") and d.get("status") is not None]

    times = sorted(d["ms"] for d in reqs if d.get("ms") is not None)

    classes = {"2xx": 0, "3xx": 0, "4xx": 0, "5xx": 0}

    for d in reqs:

        classes[f"{min(5, max(2, d['status'] // 100))}xx"] += 1

    by_route: dict[str, dict] = {}

    for d in reqs:

        r = by_route.setdefault(f"{d.get('method')} {d.get('path')}", {"route": f"{d.get('method')} {d.get('path')}", "count": 0, "errors": 0, "total_ms": 0.0, "max_ms": 0.0})

        r["count"] += 1

        r["errors"] += 1 if d["status"] >= 500 else 0

        r["total_ms"] += d.get("ms") or 0

        r["max_ms"] = max(r["max_ms"], d.get("ms") or 0)

    routes = [{**r, "avg_ms": round(r["total_ms"] / r["count"], 1), "max_ms": round(r["max_ms"], 1)} for r in by_route.values()]

    for r in routes:

        r.pop("total_ms")



    # requests per hour (oldest → newest) for the chart

    now = database.now()

    buckets = min(hours, 48) if hours <= 48 else 48

    span = timedelta(hours=hours) / buckets

    series = [{"start": (since + span * i).isoformat(), "requests": 0, "errors": 0} for i in range(buckets)]

    for d in reqs:

        at = d["at"] if d["at"].tzinfo else d["at"].replace(tzinfo=now.tzinfo)

        i = min(buckets - 1, max(0, int((at - since) / span)))

        series[i]["requests"] += 1

        series[i]["errors"] += 1 if d["status"] >= 500 else 0



    # translation usage

    tr = [d for d in docs if d["kind"] == "translation" and d.get("meta")]

    done = [d for d in tr if d["meta"].get("total_tokens") is not None]

    by_level: dict[str, dict] = {}

    for d in done:

        m = d["meta"]

        b = by_level.setdefault(m.get("complexity") or "standard", {"documents": 0, "tokens": 0, "pages": 0, "seconds": 0.0})

        b["documents"] += 1

        b["tokens"] += m.get("total_tokens") or 0

        b["pages"] += m.get("pages") or 0

        b["seconds"] += m.get("seconds") or 0

    for b in by_level.values():

        b["avg_tokens"] = round(b["tokens"] / b["documents"]) if b["documents"] else 0

        b["avg_seconds"] = round(b["seconds"] / b["documents"], 1) if b["documents"] else 0

        b.pop("seconds")

    tokens_in = sum(d["meta"].get("input_tokens") or 0 for d in done)

    tokens_out = sum(d["meta"].get("output_tokens") or 0 for d in done)

    failed = [d for d in docs if d["kind"] == "error" and (d.get("message") or "").startswith("Translation failed")] + [d for d in tr if d["meta"].get("total_tokens") is None and d["level"] != "info"]

    pay = [d for d in docs if d["kind"] == "payment"]



    sec = [d for d in docs if d["kind"] == "security"]

    ev = [(d.get("meta") or {}).get("event") for d in sec]

    errors_now = [d for d in docs if d["level"] == "error"][:5]

    disk = shutil.disk_usage(settings.upload_dir if settings.upload_dir.exists() else settings.upload_dir.parent)

    try:

        load = [round(x, 2) for x in os.getloadavg()] if hasattr(os, "getloadavg") else [0.0, 0.0, 0.0]

    except OSError:

        load = None

    return {

        "hours": hours,

        "requests": {

            "total": len(reqs), "errors": classes["5xx"], "client_errors": classes["4xx"],

            "error_rate": round(100 * classes["5xx"] / len(reqs), 2) if reqs else 0.0, "status_classes": classes,

            "avg_ms": round(sum(times) / len(times), 1) if times else 0.0, "p50_ms": round(_percentile(times, 50), 1),

            "p95_ms": round(_percentile(times, 95), 1), "p99_ms": round(_percentile(times, 99), 1), "slow": sum(1 for t in times if t >= settings.log_slow_ms),

            "slow_threshold_ms": settings.log_slow_ms,

        },

        "series": series,

        "slowest": sorted((r for r in routes if r["count"] >= 1), key=lambda r: r["avg_ms"], reverse=True)[:6],

        "busiest": sorted(routes, key=lambda r: r["count"], reverse=True)[:6],

        "translations": {

            "completed": len(done), "failed": len(failed), "tokens_total": tokens_in + tokens_out, "tokens_in": tokens_in, "tokens_out": tokens_out,

            "avg_tokens": round((tokens_in + tokens_out) / len(done)) if done else 0,

            "avg_seconds": round(sum(d["meta"].get("seconds") or 0 for d in done) / len(done), 1) if done else 0.0,

            "pages": sum(d["meta"].get("pages") or 0 for d in done), "by_complexity": by_level,

            "by_language": _breakdown(done, "target"), "by_doc_type": _breakdown(done, "doc_type"),

            "segments": sum(d["meta"].get("segments") or 0 for d in done), "cached_segments": sum(d["meta"].get("cached_segments") or 0 for d in done),

            "by_urgency": {u: sum(1 for d in done if (d["meta"].get("urgency") or "normal") == u) for u in ("normal", "urgent", "express")},

            "estimated_tokens": any(d["meta"].get("estimated") for d in done),

        },

        "security": {"events": len(sec), "failed_logins": sum(1 for e in ev if e in ("login_failed", "admin_login_failed")),

                     "blocked": sum(1 for e in ev if e and (e.endswith("_blocked") or e == "rate_limited")), "denied": sum(1 for e in ev if e == "access_denied")},

        "payments": {"count": len(pay), "failed": sum(1 for d in pay if d["level"] != "info")},

        "recent_errors": [_public(d) for d in errors_now],

        "system": {

            "uptime_seconds": int(time.time() - STARTED), "memory_mb": _rss_mb(), "load_avg": load, "cpu_count": os.cpu_count(),

            "disk_free_gb": round(disk.free / 1e9, 1), "disk_total_gb": round(disk.total / 1e9, 1),

            "database": "in-memory (temporary)" if database.using_memory_db else "MongoDB", "gemini_configured": bool(settings.gemini_keys),

            "cache": cache.status(), "translating_now": database.translation_requests.count_documents({"status": "processing"}),

            "log_entries": database.activity_logs.count_documents({}), "retention_days": settings.log_retention_days,

        },

    }
