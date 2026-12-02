import logging
import secrets
import threading
import time
from pathlib import Path

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse

from .. import db as database
from .. import pricing
from ..config import settings
from ..security import require_role
from ..services import activity, allocation, complexity as complexity_service, files, usage
from ..services.document_translate import OUTPUT_EXT, OUTPUT_MIME, estimate_pages, sample_text, translate_document
from ..services.pdf_compress import compress_pdf
from ..services.preview import make_preview
from ..services.translate import AUTO_DETECT, NotConfiguredError

log = logging.getLogger("glt.customer")
router = APIRouter(prefix="/api/customer", tags=["customer"])
customer_only = Depends(require_role("customer"))

ALLOWED_MIME = {
    "application/pdf", "application/msword", "text/plain", "image/png", "image/jpeg",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
}
EXT_MIME = {".pdf": "application/pdf", ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            ".doc": "application/msword", ".txt": "text/plain", ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg"}
HIDE = ("client_id", "stored_filename", "translated_filename", "translated_text", "usage")
PREVIEW_LIMIT = 200_000
_SLOTS = threading.Semaphore(2)  # at most 2 documents translating at once (keeps AI rate limits and memory in check)
_PRIORITY_SLOTS = threading.Semaphore(2)  # Urgent / Express documents have their own lane, so they never wait behind a long queue
PREVIEW_NOTICE = "This is a short preview. The complete translation is available as a file download after payment."


def _public(row: dict) -> dict:
    out = database.serialize(row, hide=HIDE)
    out["urgency"] = pricing.valid_urgency(row.get("urgency"))
    level = (row.get("complexity") or {}).get("level") or pricing.DEFAULT_COMPLEXITY
    if row.get("pages"):
        out["price_breakdown"] = pricing.breakdown("ai", row["pages"], level, out["urgency"])
        out["price"] = out["price_breakdown"]["total"]
        out["quotes"] = pricing.certification_quotes(row["pages"])  # every professional service at every delivery speed
    if row.get("usage"):
        out["tokens"] = row["usage"].get("total_tokens")           # only the total: the breakdown is for the admin Logs
    out.setdefault("payment_status", "unpaid")
    out["has_translation"] = bool(row.get("translated_filename"))
    return out


def _owned(request_id: str, user: dict) -> dict:
    row = database.translation_requests.find_one({"_id": database.oid(request_id), "client_id": user["_id"]})
    if not row:
        raise HTTPException(404, "Request not found")
    return row


# ---------- translation requests ----------
@router.get("/requests")
def list_requests(user: dict = customer_only):
    rows = database.translation_requests.find({"client_id": user["_id"]}).sort("created_at", -1)
    return {"requests": [_public(r) for r in rows]}


def _run_translation(request_id, path: Path, mime: str, target: str, source: str, out_path: Path, urgency: str = "normal", client_id=None) -> None:
    def update(fields: dict) -> None:
        database.translation_requests.update_one({"_id": request_id}, {"$set": fields})

    def progress(done: int, total: int) -> None:
        update({"progress": round(100 * done / max(1, total))})

    used = None   # the usage record of this job (set once the AI work starts) — kept even when the job fails, because the tokens were still spent

    def fail(summary: str, error: str, status: str = "failed", level: str = "error") -> None:
        spent = {"usage": {**used.as_dict(), "seconds": round(time.perf_counter() - started, 1), "failed": True}} if used is not None and used.calls else {}
        update({"status": status, "result_summary": summary, "translation_error": error, "completed_at": database.now(), "processing_seconds": round(time.perf_counter() - started, 1), **spent})
        activity.log("error", f"Translation failed: {error}"[:300], level, user=client_id, role="customer", event="translation_failed", request_id=str(request_id), urgency=urgency, mime=mime)

    lane = _SLOTS if urgency == "normal" else _PRIORITY_SLOTS
    started = time.perf_counter()
    with lane:
        started = time.perf_counter()
        update({"started_at": database.now()})
        work, shrunk = path, None
        try:
            # Very large PDFs (default: over 500 MB) are shrunk first: faster, and far fewer pictures for the translator to carry.
            if mime == "application/pdf" and path.stat().st_size > settings.pdf_compress_bytes:
                update({"stage": "compressing"})
                shrunk = path.with_name(f"compressed-{path.name}")
                info = compress_pdf(path, shrunk)
                update({"compression": info, "stage": "translating"})
                activity.log("system", f"Compressed a large PDF: {info['original_bytes'] // 1_048_576} MB → {info['compressed_bytes'] // 1_048_576} MB ({info['saved_percent']}% smaller)",
                             "info", user=client_id, role="customer", request_id=str(request_id), **info)
                if info["used"]:
                    work = shrunk
            pages = estimate_pages(work, mime)
            # How hard is this text? Easy text gets a lean prompt and no extra "thinking" (fewer tokens, lower price); dense legal text gets more.
            analysis = complexity_service.analyze(sample_text(work, mime), target)
            update({"pages": pages, "complexity": analysis})
            with usage.track(analysis["level"]) as tracker:
                used = tracker
                preview, detected, quality = translate_document(work, mime, out_path, target, source, progress)
            seconds = round(time.perf_counter() - started, 1)
            update({
                "status": "completed", "progress": 100, "translated_text": preview[:PREVIEW_LIMIT],
                "translated_filename": out_path.name, "output_format": OUTPUT_EXT[mime], "quality": quality,
                "result_summary": f"Translated the full document ({len(preview):,} characters) from {detected} to {target}.",
                "source_language": detected, "usage": {**used.as_dict(), "seconds": seconds},
                "completed_at": database.now(), "processing_seconds": seconds,
            })
            activity.log("translation", f"Translated {pages} page(s) · {analysis['level']} · {used.total_tokens:,} tokens", "info",
                         user=client_id, role="customer", event="translation_completed", request_id=str(request_id), pages=pages, complexity=analysis["level"],
                         complexity_score=analysis["score"], urgency=urgency, seconds=seconds, source=detected, target=target, doc_type=OUTPUT_EXT[mime],
                         tokens_per_page=round(used.total_tokens / max(1, pages)), **used.as_dict())
        except NotConfiguredError:
            fail("Translation service not configured.", "Translation isn't configured yet. Add GEMINI_API_KEY to the .env file and restart — see README.", "not_configured", "warn")
        except ValueError as err:  # unreadable / unsupported / protected document
            fail("Could not read this document.", str(err), level="warn")
        except Exception as err:  # noqa: BLE001
            log.exception("Translation failed")
            fail("Translation failed.", str(err))
        finally:
            if shrunk is not None:
                shrunk.unlink(missing_ok=True)  # the smaller working copy is temporary; the customer's original stays untouched


@router.post("/requests", status_code=201)
def create_request(
    background: BackgroundTasks,
    document: UploadFile = File(...),
    target_language: str = Form(...),
    source_language: str = Form(AUTO_DETECT),
    urgency: str = Form(pricing.DEFAULT_URGENCY),
    user: dict = customer_only,
):
    if urgency not in pricing.URGENCY:
        raise HTTPException(400, "Choose a valid delivery speed: Normal, Urgent or Express.")
    name = document.filename or "document"
    ext = Path(name).suffix.lower()
    mime = document.content_type if document.content_type in ALLOWED_MIME else EXT_MIME.get(ext)
    if mime is None:
        raise HTTPException(400, "Unsupported file type. Please upload a PDF, Word (.docx) or TXT file.")
    if not target_language.strip():
        raise HTTPException(400, "Please choose the language to translate into.")

    user_dir = settings.upload_dir / str(user["_id"])
    stored = files.random_name(ext if ext in EXT_MIME else "")
    path = user_dir / stored
    size = files.save_stream(document, path, settings.max_upload_bytes)
    if size == 0:
        path.unlink(missing_ok=True)
        raise HTTPException(400, "That file is empty.")
    if not files.looks_like(path, mime):
        path.unlink(missing_ok=True)
        raise HTTPException(400, f"That file doesn't look like a valid {ext or 'document'} file. Please check it and try again.")

    row = {
        "client_id": user["_id"], "original_filename": name, "stored_filename": stored, "file_size": size,
        "mime_type": mime, "source_language": source_language, "target_language": target_language,
        "urgency": urgency, "status": "processing", "progress": 0, "payment_status": "unpaid", "created_at": database.now(),
        "ref": f"TR-{database.now():%Y%m%d}-{secrets.randbelow(900000) + 100000}", "translation_type": "ai",
    }
    request_id = database.translation_requests.insert_one(row).inserted_id
    activity.log("translation", f"Document uploaded and translation requested ({name[:60]})", "info", user=user["_id"], role="customer", event="translation_requested", request_id=str(request_id),
                 ref=row["ref"], size_bytes=size, source=source_language, target=target_language, urgency=urgency)
    out_path = user_dir / f"translated-{Path(stored).stem}.{OUTPUT_EXT.get(mime, 'bin')}"
    background.add_task(_run_translation, request_id, path, mime, target_language, source_language, out_path, urgency, user["_id"])
    return {"request": _public(database.translation_requests.find_one({"_id": request_id}))}


@router.get("/requests/{request_id}/text")
def translated_text(request_id: str, user: dict = customer_only):
    row = _owned(request_id, user)
    if row["status"] != "completed":
        raise HTTPException(409, "This document hasn't finished translating yet.")
    # Only ever a short sample (always the same opening excerpt). The complete translation leaves the server only as the file download.
    return {**make_preview(row.get("translated_text", "")), "preview": True, "notice": PREVIEW_NOTICE}


@router.get("/requests/{request_id}/file")
def download_original(request_id: str, user: dict = customer_only):
    row = _owned(request_id, user)
    path = settings.upload_dir / str(user["_id"]) / row.get("stored_filename", "")
    if not row.get("stored_filename") or not path.exists():
        raise HTTPException(404, "File not found")
    return FileResponse(path, filename=row["original_filename"], media_type=row.get("mime_type"))


@router.get("/requests/{request_id}/translation")
def download_translation(request_id: str, user: dict = customer_only):
    row = _owned(request_id, user)
    stored = row.get("translated_filename")
    path = settings.upload_dir / str(user["_id"]) / (stored or "")
    if row["status"] != "completed" or not stored or not path.exists():
        raise HTTPException(409, "The translated file isn't available. Please translate the document again.")
    if settings.payment_required and row.get("payment_status") != "paid":
        raise HTTPException(402, "Payment is required before you can download the translation.")
    ext = row.get("output_format", "docx")
    base = (Path(row["original_filename"]).stem.replace('"', "").strip()) or "document"
    return FileResponse(path, filename=f"{base} - Translated ({row['target_language']}).{ext}",
                        media_type=OUTPUT_MIME.get(ext, "application/octet-stream"))


# ---------- certifications (ordered after a download) ----------
def _cert_public(c: dict) -> dict:
    out = database.serialize(c, hide=("customer_id", "advocate_id", "certified_filename", "payment_id", "history", "declined_by", "assigned_by", "attempts", "offer_expires_at"))
    out["stage"] = allocation.stage(c)
    out["label"] = pricing.label(c["type"])
    out["has_file"] = bool(c.get("certified_filename"))
    req = database.translation_requests.find_one({"_id": c["request_id"]}, {"original_filename": 1, "target_language": 1})
    out["original_filename"] = req["original_filename"] if req else "(deleted)"
    out["target_language"] = req["target_language"] if req else ""
    if c.get("advocate_id"):
        adv = database.users.find_one({"_id": c["advocate_id"]}, {"name": 1})
        out["advocate_name"] = adv["name"] if adv else None
    return out


@router.get("/certifications")
def list_certifications(user: dict = customer_only):
    rows = database.certifications.find({"customer_id": user["_id"]}).sort("created_at", -1)
    return {"certifications": [_cert_public(c) for c in rows]}


@router.get("/certifications/{cert_id}/file")
def download_certified(cert_id: str, user: dict = customer_only):
    c = database.certifications.find_one({"_id": database.oid(cert_id), "customer_id": user["_id"]})
    if not c:
        raise HTTPException(404, "Certification not found")
    path = settings.upload_dir / "_certified" / (c.get("certified_filename") or "")
    if c["status"] != "completed" or not c.get("certified_filename") or not path.exists():
        raise HTTPException(409, "The certified document isn't ready yet.")
    return FileResponse(path, filename=c.get("download_name", "certified-translation" + path.suffix), media_type="application/octet-stream")


# ---------- overview numbers for the customer dashboard ----------
@router.get("/summary")
def summary(user: dict = customer_only):
    reqs = list(database.translation_requests.find({"client_id": user["_id"]}, {"status": 1, "quality": 1}))
    scores = [r["quality"]["score"] for r in reqs if r.get("quality")]
    paid = list(database.payments.find({"user_id": user["_id"], "status": "succeeded"}, {"amount": 1, "created_at": 1}))
    month_start = database.now().replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    certs = list(database.certifications.find({"customer_id": user["_id"]}, {"status": 1}))
    return {
        "documents": len(reqs),
        "completed": sum(1 for r in reqs if r["status"] == "completed"),
        "avg_accuracy": round(sum(scores) / len(scores)) if scores else None,
        "total_spent": sum(p["amount"] for p in paid),
        "spent_this_month": sum(p["amount"] for p in paid if (p["created_at"].replace(tzinfo=month_start.tzinfo) >= month_start)),
        "certifications_active": sum(1 for c in certs if c["status"] in ("open", "assigned", "in_progress")),
        "certifications_done": sum(1 for c in certs if c["status"] == "completed"),
        "currency": pricing.CURRENCY, "symbol": pricing.SYMBOL,
    }
