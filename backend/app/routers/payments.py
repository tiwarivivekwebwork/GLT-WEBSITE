import secrets
from datetime import timedelta
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from .. import db as database
from .. import pricing
from ..security import require_role
from ..services import activity, allocation
from ..services import payments_gateway as gateway

router = APIRouter(prefix="/api/customer/payments", tags=["payments (dummy)"])
customer_only = Depends(require_role("customer"))


class CheckoutBody(BaseModel):
    kind: Literal["translation", "certification"]
    request_id: str
    certification_type: Literal["certified", "court_certified", "advocate_translator"] | None = None
    method: Literal["card", "upi"]
    card_number: str | None = None
    expiry: str | None = None
    cvc: str | None = None
    holder: str | None = None
    upi_id: str | None = None
    urgency: Literal["normal", "urgent", "express"] = "normal"  # delivery speed for a certification (a translation uses the speed chosen at upload)


def _public(p: dict) -> dict:
    return database.serialize(p, hide=("user_id",))


@router.post("/checkout")
def checkout(body: CheckoutBody, user: dict = customer_only):
    req = database.translation_requests.find_one({"_id": database.oid(body.request_id), "client_id": user["_id"]})
    if not req:
        raise HTTPException(404, "Request not found")
    if req["status"] != "completed":
        raise HTTPException(409, "This document hasn't finished translating yet.")
    pages = req.get("pages") or 1

    if body.kind == "translation":
        if req.get("payment_status") == "paid":
            raise HTTPException(409, "This translation is already paid for.")
        service = "ai"
        urgency = pricing.valid_urgency(req.get("urgency"))
        level = (req.get("complexity") or {}).get("level") or pricing.DEFAULT_COMPLEXITY
    else:
        urgency, level = body.urgency, pricing.DEFAULT_COMPLEXITY
        if body.certification_type is None:
            raise HTTPException(422, "Choose which certification you want.")
        service = body.certification_type
        if database.certifications.find_one({"request_id": req["_id"], "type": service, "status": {"$ne": "cancelled"}}):
            raise HTTPException(409, f"You have already requested {pricing.label(service)} for this document.")
    amount = pricing.quote(service, pages, level, urgency)  # decided here, on the server, never taken from the browser

    outcome = gateway.charge(body.method, card_number=body.card_number, expiry=body.expiry, cvc=body.cvc,
                             holder=body.holder, upi_id=body.upi_id)
    payment = {
        "user_id": user["_id"], "kind": body.kind, "service": service, "label": pricing.label(service),
        "request_id": req["_id"], "document": req["original_filename"], "pages": pages, "amount": amount,
        "urgency": urgency, "complexity": level if service == "ai" else None,
        "currency": pricing.CURRENCY, "method": outcome.method_detail, "txn_id": outcome.txn_id,
        "invoice_no": f"GLT-{database.now():%Y%m%d}-{secrets.randbelow(900000) + 100000}",
        "status": "succeeded" if outcome.ok else "failed", "failure_reason": None if outcome.ok else outcome.message,
        "created_at": database.now(),
    }
    payment["_id"] = database.payments.insert_one(payment).inserted_id
    activity.log("payment", f"{'Paid' if outcome.ok else 'Declined'}: {pricing.label(service)} · {pricing.SYMBOL}{amount}", "info" if outcome.ok else "warn",
                 user=user["_id"], role="customer", event="payment_succeeded" if outcome.ok else "payment_failed", request_id=str(req["_id"]), amount=amount, service=service, purchase=body.kind, pages=pages, urgency=urgency,
                 pay_method=body.method, outcome="succeeded" if outcome.ok else "failed", reason=None if outcome.ok else outcome.message)
    if not outcome.ok:
        raise HTTPException(402, outcome.message)

    certification = None
    if body.kind == "translation":
        database.translation_requests.update_one({"_id": req["_id"]}, {"$set": {"payment_status": "paid", "paid_at": database.now()}})
    else:
        cert = {
            "customer_id": user["_id"], "request_id": req["_id"], "type": service, "pages": pages, "amount": amount,
            "status": "open", "advocate_id": None, "payment_id": payment["_id"], "created_at": database.now(),
            "urgency": urgency, "delivery_hours": pricing.delivery_hours(service, urgency), "delivery": pricing.delivery_label(service, urgency),
            "due_at": database.now() + timedelta(hours=pricing.delivery_hours(service, urgency) or 0),
            "accuracy": (req.get("quality") or {}).get("score"), "source_language": req.get("source_language"),
            "target_language": req["target_language"],
            "ref": f"CJ-{database.now():%Y%m%d}-{secrets.randbelow(900000) + 100000}",   # the unique request ID shown to the customer and admins
            "history": [{"at": database.now(), "event": "created", "by": "customer", "note": f"Queued in the {pricing.label(service)} queue"}],
        }
        cert["_id"] = database.certifications.insert_one(cert).inserted_id
        certification = str(cert["_id"])
        activity.log("system", f"Certification order queued: {pricing.label(service)}", "info", user=user["_id"], role="customer", event="job_queued", job_id=certification, request_id=str(req["_id"]), ref=cert["ref"])
        allocation.dispatch(service)   # FIFO: offer the queue to the fairest available translator(s)
    return {"payment": _public(payment), "certification_id": certification, "message": "Payment successful (demo — no money was charged)."}


@router.get("")
def history(user: dict = customer_only):
    rows = list(database.payments.find({"user_id": user["_id"]}).sort("created_at", -1))
    ok = [p for p in rows if p["status"] == "succeeded"]
    return {"payments": [_public(p) for p in rows], "total_spent": sum(p["amount"] for p in ok), "count": len(ok),
            "currency": pricing.CURRENCY, "symbol": pricing.SYMBOL}
