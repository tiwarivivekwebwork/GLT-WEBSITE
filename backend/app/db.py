from datetime import datetime, timezone

from bson import ObjectId
from bson.errors import InvalidId
from fastapi import HTTPException
from pymongo import ASCENDING, MongoClient

from .config import settings

def _connect():
    """Connect to MongoDB; on a developer machine with no MongoDB running, fall back to a temporary in-memory database
    instead of crashing, so the app still opens. Never does this for a remote database (Atlas, a server, Docker's `mongo`)."""
    c = MongoClient(settings.mongodb_uri, serverSelectionTimeoutMS=4000)
    try:
        c.server_info()
        return c, False
    except Exception as exc:  # noqa: BLE001 - any connection failure
        local = any(h in settings.mongodb_uri for h in ("localhost", "127.0.0.1", "[::1]"))
        if not (local and settings.allow_memory_db):
            raise RuntimeError(
                f"Can't connect to MongoDB at {settings.mongodb_uri}. Start MongoDB (e.g. `docker compose up -d mongo`) "
                f"or set MONGODB_URI in .env to a reachable database. Original error: {exc}") from exc
        try:
            import mongomock
        except ImportError:
            raise RuntimeError("MongoDB isn't running and the fallback needs `pip install mongomock`. Or start MongoDB: `docker compose up -d mongo`.") from exc
        print("\n" + "=" * 78 + "\n  MongoDB is NOT running on this computer -> using a TEMPORARY in-memory database.\n"
              "  Everything works, but accounts and data are LOST when the server restarts.\n"
              "  For permanent data start MongoDB:  docker compose up -d mongo\n" + "=" * 78 + "\n", flush=True)
        return mongomock.MongoClient(), True


client, using_memory_db = _connect()
db = client[settings.mongodb_db]

users = db["users"]
translation_requests = db["translation_requests"]
cases = db["cases"]
leads = db["leads"]
lead_unlocks = db["lead_unlocks"]
drafts = db["drafts"]
payments = db["payments"]
certifications = db["certifications"]
earnings = db["earnings"]
kyc = db["kyc"]
pending_signups = db["pending_signups"]  # sign-ups waiting for the e-mailed code
admins = db["admins"]  # administrator accounts (separate from customers / translators)
password_resets = db["password_resets"]  # one-time reset links (only a keyed hash of the token is stored)
admin_audit = db["admin_audit"]  # every admin decision (who/what/when)
notifications = db["notifications"]  # in-app notices for customers and translators (assignment / progress)
activity_logs = db["activity_logs"]  # backend activity for the admin Logs page (requests, translations, payments, errors)

SEED_LEADS = [
    {
        "matter_ref": "EU-9442",
        "requirement": "GDPR Compliance Dispute Representation (Berlin)",
        "client_name": "Berlin Tech GmbH",
        "email": "legal@berlin-tech.de",
        "phone": "+49 30 123456",
        "token_cost": 1,
    },
    {
        "matter_ref": "EU-1108",
        "requirement": "Cross-Border Commercial Arbitration (Paris)",
        "client_name": "Marseille Shipping Co.",
        "email": "counsel@marseille-shipping.fr",
        "phone": "+33 1 234567",
        "token_cost": 1,
    },
]


def now() -> datetime:
    return datetime.now(timezone.utc)


def init_db() -> None:
    users.create_index([("email", ASCENDING)], unique=True)
    translation_requests.create_index([("client_id", ASCENDING), ("created_at", -1)])
    cases.create_index([("advocate_id", ASCENDING), ("created_at", -1)])
    leads.create_index([("matter_ref", ASCENDING)], unique=True)
    lead_unlocks.create_index([("user_id", ASCENDING), ("lead_id", ASCENDING)], unique=True)
    drafts.create_index([("user_id", ASCENDING), ("created_at", -1)])
    payments.create_index([("user_id", ASCENDING), ("created_at", -1)])
    certifications.create_index([("status", ASCENDING), ("type", ASCENDING), ("created_at", -1)])
    certifications.create_index([("customer_id", ASCENDING), ("created_at", -1)])
    earnings.create_index([("advocate_id", ASCENDING), ("created_at", -1)])
    kyc.create_index([("user_id", ASCENDING)], unique=True)
    kyc.create_index([("status", ASCENDING), ("submitted_at", ASCENDING)])
    pending_signups.create_index([("purge_at", ASCENDING)], expireAfterSeconds=0)  # Mongo deletes abandoned sign-ups itself
    admins.create_index([("email", ASCENDING)], unique=True)
    password_resets.create_index([("purge_at", ASCENDING)], expireAfterSeconds=0)  # Mongo deletes old links itself
    password_resets.create_index([("user_id", ASCENDING), ("created_at", -1)])
    translation_requests.create_index([("created_at", -1)])  # language statistics
    admin_audit.create_index([("at", -1)])
    activity_logs.create_index([("at", ASCENDING)], expireAfterSeconds=settings.log_retention_days * 86400)  # Mongo deletes old entries itself
    notifications.create_index([("user_id", ASCENDING), ("created_at", -1)])
    notifications.create_index([("created_at", ASCENDING)], expireAfterSeconds=90 * 86400)
    certifications.create_index([("status", ASCENDING), ("advocate_id", ASCENDING)])
    activity_logs.create_index([("user", ASCENDING), ("at", -1)])
    activity_logs.create_index([("event", ASCENDING), ("at", -1)])
    activity_logs.create_index([("kind", ASCENDING), ("at", -1)])
    activity_logs.create_index([("level", ASCENDING), ("at", -1)])
    # A server restart kills in-flight background translations: never leave them "processing" forever
    translation_requests.update_many(
        {"status": "processing"},
        {"$set": {"status": "failed", "result_summary": "Translation interrupted.",
                  "translation_error": "The server restarted while this document was being translated. Please upload it again."}},
    )
    for lead in SEED_LEADS:  # idempotent: only inserts what's missing
        leads.update_one({"matter_ref": lead["matter_ref"]}, {"$setOnInsert": lead}, upsert=True)


def oid(value: str) -> ObjectId:
    try:
        return ObjectId(value)
    except (InvalidId, TypeError):
        raise HTTPException(status_code=404, detail="Not found")


def serialize(doc: dict | None, hide: tuple[str, ...] = ()) -> dict | None:
    """Mongo document -> JSON-safe dict (_id -> id, ObjectId/datetime -> str)."""
    if doc is None:
        return None
    out: dict = {}
    for key, value in doc.items():
        if key in hide:
            continue
        if key == "_id":
            out["id"] = str(value)
        elif isinstance(value, ObjectId):
            out[key] = str(value)
        elif isinstance(value, datetime):
            out[key] = (value if value.tzinfo else value.replace(tzinfo=timezone.utc)).isoformat()
        else:
            out[key] = value
    return out
