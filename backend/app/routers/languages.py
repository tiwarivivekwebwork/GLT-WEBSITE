"""Language suggestions for the translation form: what customers actually translate into / from, and what *you* used recently.
Only language names are returned (never counts or who asked), so nothing about other customers is exposed."""
import threading
import time

from fastapi import APIRouter, Depends

from .. import db as database
from ..security import optional_user

router = APIRouter(prefix="/api/languages", tags=["languages"])

AUTO = "Auto-detect"
POPULAR_LIMIT = 10
RECENT_LIMIT = 5
CACHE_SECONDS = 300
MIN_REQUESTS_FOR_USAGE = 20   # below this the shared statistics are too thin to be meaningful: the built-in popular list is used
_cache: dict = {"at": 0.0, "data": None}
_lock = threading.Lock()


def _top(field: str) -> list[str]:
    rows = database.translation_requests.aggregate([
        {"$match": {field: {"$type": "string", "$nin": ["", AUTO]}}},
        {"$group": {"_id": f"${field}", "n": {"$sum": 1}}},
        {"$sort": {"n": -1, "_id": 1}},
        {"$limit": POPULAR_LIMIT},
    ])
    return [r["_id"] for r in rows]


def popular() -> dict:
    with _lock:
        if _cache["data"] is not None and time.time() - _cache["at"] < CACHE_SECONDS:
            return _cache["data"]
    total = database.translation_requests.count_documents({})
    data = {"basis": "usage" if total >= MIN_REQUESTS_FOR_USAGE else "default",
            "target": _top("target_language") if total >= MIN_REQUESTS_FOR_USAGE else [],
            "source": _top("source_language") if total >= MIN_REQUESTS_FOR_USAGE else []}
    with _lock:
        _cache.update(at=time.time(), data=data)
    return data


def reset_cache() -> None:
    with _lock:
        _cache.update(at=0.0, data=None)


def _recent(user: dict, field: str) -> list[str]:
    seen: list[str] = []
    for row in database.translation_requests.find({"client_id": user["_id"]}, {field: 1}).sort("created_at", -1).limit(60):
        lang = row.get(field)
        if isinstance(lang, str) and lang and lang != AUTO and lang not in seen:
            seen.append(lang)
            if len(seen) >= RECENT_LIMIT:
                break
    return seen


@router.get("/suggestions")
def suggestions(user: dict | None = Depends(optional_user)):
    pop = popular()
    out = {"basis": pop["basis"], "popular_target": pop["target"], "popular_source": pop["source"], "recent_target": [], "recent_source": []}
    if user and user["role"] == "customer":
        out["recent_target"], out["recent_source"] = _recent(user, "target_language"), _recent(user, "source_language")
    return out
