"""Translator allocation: FIFO queue per category, fair workload spread, workload limit, decline / timeout / unavailable, admin reassign,
notifications, history, concurrency, plus the admin monitoring + token + log-filter APIs built on top of it."""
import io
import threading
from collections import Counter
from datetime import timedelta

import pytest
from conftest import DOCX, GOOD_CARD, docx_bytes, register, upload, verified_advocate
from app import db
from app.config import settings
from app.services import allocation

pytestmark = pytest.mark.alloc


@pytest.fixture(autouse=True)
def clean():
    db.certifications.delete_many({}); db.notifications.delete_many({})
    db.users.delete_many({"role": "advocate"})
    yield


def court(client, n):
    return [verified_advocate(client, "Rahul Sharma", "court_certified") for i in range(n)]


def order(client, C, kind="court_certified", urgency=None):
    rid = upload(client, C).json()["request"]["id"]
    body = {"kind": "certification", "request_id": rid, "certification_type": kind, **GOOD_CARD}
    if urgency:
        body["urgency"] = urgency
    r = client.post("/api/customer/payments/checkout", headers=C, json=body)
    assert r.status_code == 200, r.text
    return r.json()["certification_id"]


def job(jid):
    return db.certifications.find_one({"_id": db.oid(jid)})


def admin_headers(client):
    tok = client.post("/api/admin/login", json={"key": "test-admin-key"}).json()["token"]   # the key the test environment is configured with
    return {"Authorization": f"Bearer {tok}"}


def test_fair_fifo_spread_over_five_court_translators(fake_ai, client):
    C, _ = register(client, "customer")
    pros = court(client, 5)
    ids = [order(client, C) for _ in range(10)]
    holders = Counter(str(job(i)["advocate_id"]) for i in ids)
    assert len(holders) == 5 and set(holders.values()) == {2}          # nobody is favoured: 10 orders over 5 people = 2 each
    # the first five orders went to five DIFFERENT translators, oldest first
    first_five = [str(job(i)["advocate_id"]) for i in ids[:5]]
    assert len(set(first_five)) == 5
    assert all(job(i)["status"] == "assigned" and job(i)["ref"].startswith("CJ-") for i in ids)


def test_workload_limit_and_strict_fifo(fake_ai, client, monkeypatch):
    monkeypatch.setattr(settings, "alloc_max_active", 1)
    C, _ = register(client, "customer")
    (A, a), = court(client, 1)
    client.post("/api/advocate/availability", headers=A, json={"available": False})
    ids = [order(client, C) for _ in range(3)]
    assert [job(i)["status"] for i in ids] == ["open"] * 3             # nobody available: all wait in the queue
    r = client.post("/api/advocate/availability", headers=A, json={"available": True}).json()
    assert r["available"] is True
    assert [job(i)["status"] for i in ids] == ["assigned", "open", "open"]   # oldest first, and only ONE (limit is 1)
    assert client.post(f"/api/advocate/jobs/{ids[1]}/accept", headers=A).status_code == 409        # can't self-claim past the limit either
    assert client.post(f"/api/advocate/jobs/{ids[0]}/accept", headers=A).status_code == 200
    done = client.post(f"/api/advocate/jobs/{ids[0]}/complete", headers=A, files={"certified_file": ("c.docx", io.BytesIO(docx_bytes()), DOCX)})
    assert done.status_code == 200, done.text
    assert [job(i)["status"] for i in ids] == ["completed", "assigned", "open"]    # a slot freed → the next oldest is offered


def test_decline_returns_to_queue_and_goes_to_someone_else(fake_ai, client):
    C, _ = register(client, "customer")
    (A, a), (B, b) = court(client, 2)
    jid = order(client, C)
    first = job(jid)["advocate_id"]
    holder, other = (A, B) if str(first) == a["id"] else (B, A)
    assert client.post(f"/api/advocate/jobs/{jid}/decline", headers=other).status_code == 409          # not yours to decline
    assert client.post(f"/api/advocate/jobs/{jid}/decline", headers=holder, json={"reason": "on leave"}).status_code == 200
    j = job(jid)
    assert j["status"] == "assigned" and j["advocate_id"] != first        # re-offered to the other translator
    assert [h["event"] for h in j["history"]] == ["created", "assigned", "declined", "assigned"]
    assert j["attempts"] == 2
    client.post(f"/api/advocate/jobs/{jid}/decline", headers=other)       # the second also declines → nobody left
    j = job(jid)
    assert j["status"] == "open" and not j.get("advocate_id")            # stays pending (never offered to the same person twice)


def test_unanswered_offer_expires_and_is_reoffered(fake_ai, client):
    C, _ = register(client, "customer")
    (A, a), (B, b) = court(client, 2)
    jid = order(client, C)
    first = job(jid)["advocate_id"]
    db.certifications.update_one({"_id": db.oid(jid)}, {"$set": {"offer_expires_at": db.now() - timedelta(minutes=1)}})
    other = B if str(first) == a["id"] else A
    client.get("/api/advocate/jobs", headers=other)                         # any page view triggers the sweep (the server also runs it every minute)
    j = job(jid)
    assert j["advocate_id"] != first and j["status"] == "assigned"
    assert "timeout" in [h["event"] for h in j["history"]]


def test_going_unavailable_returns_offers(fake_ai, client):
    C, _ = register(client, "customer")
    (A, a), (B, b) = court(client, 2)
    ids = [order(client, C) for _ in range(2)]
    r = client.post("/api/advocate/availability", headers=A, json={"available": False}).json()
    assert r["returned_offers"] == 1
    assert all(str(job(i)["advocate_id"]) == b["id"] for i in ids)         # both now sit with the translator who is still available


def test_acceptance_marks_started_on_first_download_and_blocks_before(fake_ai, client):
    C, _ = register(client, "customer")
    (A, a), = court(client, 1)
    jid = order(client, C)
    assert client.get(f"/api/advocate/jobs/{jid}/original", headers=A).status_code == 409   # an offer isn't accepted yet: no documents
    client.post(f"/api/advocate/jobs/{jid}/accept", headers=A)
    assert allocation.stage(job(jid)) == "accepted"
    assert client.get(f"/api/advocate/jobs/{jid}/original", headers=A).status_code == 200
    assert allocation.stage(job(jid)) == "in_progress"


def test_notifications_for_translator_and_customer(fake_ai, client):
    C, cu = register(client, "customer")
    (A, a), = court(client, 1)
    jid = order(client, C)
    n = client.get("/api/notifications", headers=A).json()
    assert n["unread"] == 1 and "offered" in n["notifications"][0]["title"]
    client.post(f"/api/advocate/jobs/{jid}/accept", headers=A)
    client.post(f"/api/advocate/jobs/{jid}/complete", headers=A, files={"certified_file": ("c.docx", io.BytesIO(docx_bytes()), DOCX)})
    titles = [x["title"] for x in client.get("/api/notifications", headers=C).json()["notifications"]]
    assert "Your certified translation is ready" in titles and "A translator has been assigned" in titles
    assert client.post("/api/notifications/read", headers=A, json={}).json()["unread"] == 0
    assert client.get("/api/notifications").status_code == 401


def test_simultaneous_dispatch_never_double_assigns_or_exceeds_the_limit(fake_ai, client):
    court(client, 5)
    C, cu = register(client, "customer")
    rid = upload(client, C).json()["request"]["id"]
    now = db.now()
    ids = [db.certifications.insert_one({"customer_id": db.oid(cu["id"]), "request_id": db.oid(rid), "type": "court_certified", "pages": 1, "amount": 799, "status": "open",
                                         "created_at": now + timedelta(seconds=i), "history": [], "target_language": "French"}).inserted_id for i in range(20)]
    errors = []

    def run():
        try:
            allocation.dispatch("court_certified")
        except Exception as e:  # noqa: BLE001
            errors.append(e)
    threads = [threading.Thread(target=run) for _ in range(12)]
    [t.start() for t in threads]; [t.join() for t in threads]
    assert not errors
    rows = [db.certifications.find_one({"_id": i}) for i in ids]
    assigned = [r for r in rows if r["status"] == "assigned"]
    assert len(assigned) == 15                                               # 5 translators × limit 3
    assert all(sum(1 for h in r["history"] if h["event"] == "assigned") == 1 for r in assigned)   # each job offered exactly once
    assert set(Counter(str(r["advocate_id"]) for r in assigned).values()) == {3}
    assert [r["status"] for r in rows[:15]] == ["assigned"] * 15 and [r["status"] for r in rows[15:]] == ["open"] * 5   # the OLDEST fifteen were served (FIFO)


def test_only_one_of_many_simultaneous_claims_wins(fake_ai, client):
    pros = court(client, 6)
    C, cu = register(client, "customer")
    rid = upload(client, C).json()["request"]["id"]
    jid = db.certifications.insert_one({"customer_id": db.oid(cu["id"]), "request_id": db.oid(rid), "type": "court_certified", "pages": 1, "amount": 799, "status": "open",
                                        "created_at": db.now(), "history": [], "target_language": "French"}).inserted_id
    wins = []

    def go(H):
        wins.append(client.post(f"/api/advocate/jobs/{jid}/accept", headers=H).status_code)
    threads = [threading.Thread(target=go, args=(H,)) for H, _ in pros]
    [t.start() for t in threads]; [t.join() for t in threads]
    assert sorted(wins) == [200] + [409] * 5


def test_admin_reassign_records_history_and_respects_rules(fake_ai, client):
    C, _ = register(client, "customer")
    (A, a), (B, b) = court(client, 2)
    adm = admin_headers(client)
    jid = order(client, C)
    cur = str(job(jid)["advocate_id"])
    target = b["id"] if cur == a["id"] else a["id"]
    assert client.post(f"/api/admin/jobs/{jid}/reassign", headers=adm, json={"action": "assign", "professional_id": target, "reason": "x"}).status_code == 422
    r = client.post(f"/api/admin/jobs/{jid}/reassign", headers=adm, json={"action": "assign", "professional_id": target, "reason": "better language fit"})
    assert r.status_code == 200 and r.json()["job"]["professional_id"] == target and r.json()["job"]["stage"] == "assigned"
    d = client.get(f"/api/admin/jobs/{jid}", headers=adm).json()
    assert [t["event"] for t in d["timeline"]] == ["created", "assigned", "released", "assigned"] and d["timeline"][-1]["by"] == "Admin key"
    assert d["document"]["name"] and d["job"]["ref"].startswith("CJ-")


def test_admin_monitoring_apis(fake_ai, client):
    C, _ = register(client, "customer")
    pros = court(client, 3)
    adm = admin_headers(client)
    ids = [order(client, C) for _ in range(4)]
    A = pros[0][0]
    jid = next(i for i in ids if str(job(i)["advocate_id"]) == pros[0][1]["id"])
    client.post(f"/api/advocate/jobs/{jid}/accept", headers=A)
    client.post(f"/api/advocate/jobs/{jid}/complete", headers=A, files={"certified_file": ("c.docx", io.BytesIO(docx_bytes()), DOCX)})
    d = client.get("/api/admin/dispatch", headers=adm).json()
    assert d["stages"]["completed"] == 1 and d["stages"]["assigned"] == 3 and d["limits"]["max_active"] == 3
    cc = next(c for c in d["categories"] if c["type"] == "court_certified")
    assert cc["translators"] == 3 and cc["completed"] == 1 and d["avg_hours"]["order_to_complete"] is not None
    t = client.get("/api/admin/translators", headers=adm).json()
    assert t["total"] == 3 and sum(x["completed"] for x in t["items"]) == 1 and {x["state"] for x in t["items"]} <= {"available", "busy"}
    tok = client.get("/api/admin/tokens", headers=adm).json()
    assert tok["totals"]["documents"] >= 1 and tok["items"][0]["total_tokens"] > 0 and tok["items"][0]["basis"] in ("actual", "estimated", "mixed")
    assert tok["items"][0]["document"] and "pages" in tok["items"][0] and tok["by_customer"][0]["tokens"] > 0
    assert client.get("/api/admin/dispatch").status_code == 401 and client.get("/api/admin/tokens", headers=C).status_code == 401


def test_suspending_a_translator_frees_their_jobs(fake_ai, client):
    C, _ = register(client, "customer")
    (A, a), (B, b) = court(client, 2)
    adm = admin_headers(client)
    jid = order(client, C)
    holder = job(jid)["advocate_id"]
    uid = str(holder)
    r = client.post(f"/api/admin/users/{uid}/suspend", headers=adm, json={"reason": "licence expired"}); assert r.status_code == 200, r.text
    j = job(jid)
    assert j["advocate_id"] != holder and j["status"] == "assigned"


# ---------- logs: filters, pagination, detail, access control ----------
def test_logs_filters_pages_detail_and_access_control(fake_ai, client):
    C, cu = register(client, "customer", "Lena Logtest")
    (A, a), = court(client, 1)
    adm = admin_headers(client)
    client.post("/api/auth/login", json={"email": "nobody@x.com", "password": "wrong-pass1", "role": "customer"})
    jid = order(client, C)
    client.post(f"/api/advocate/jobs/{jid}/accept", headers=A)
    L = lambda **q: client.get("/api/admin/logs", headers=adm, params={"hours": 24, **q}).json()   # noqa: E731
    events = {e["event"] for e in L(limit=100)["logs"] if e["event"]}
    assert {"registered", "translation_requested", "payment_succeeded", "job_queued", "job_assigned", "login_failed"} <= events
    pay = L(event="payment_succeeded")["logs"][0]
    assert pay["user_name"] == "Lena Logtest" and pay["request_id"] and "@" not in str(pay)       # user shown by name; never an e-mail address
    assert all(e["user_name"] == "Lena Logtest" for e in L(user="lena logt", limit=100)["logs"] if e["user"])
    assert L(user="lena logt")["total"] >= 3
    assert all(e["request_id"] == pay["request_id"] for e in L(request_id=pay["request_id"])["logs"])
    assert {e["level"] for e in L(status="failed")["logs"]} <= {"error"}
    assert L(date_from="2999-01-01")["total"] == 0 and L(date_from="2000-01-01", date_to="2999-12-31")["total"] >= 5
    p1, p2 = L(limit=2, page=1), L(limit=2, page=2)
    assert p1["pages"] > 1 and p1["page"] == 1 and p2["page"] == 2 and not {e["id"] for e in p1["logs"]} & {e["id"] for e in p2["logs"]}
    one = client.get(f"/api/admin/logs/entry/{pay['id']}", headers=adm).json()
    assert one["entry"]["id"] == pay["id"] and any(r["event"] == "job_queued" or r["event"] == "payment_succeeded" for r in one["related"])
    assert "payment_succeeded" in client.get("/api/admin/logs/facets", headers=adm).json()["events"]
    assert client.get("/api/admin/logs/entry/" + pay["id"]).status_code == 401
