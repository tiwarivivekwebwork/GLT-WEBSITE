"""Admin: session login, protection, review list/counts, decisions, job release on revoke, document access."""
import jwt
import pytest
from conftest import GOOD_CARD, get_request, kyc_form, pay_translation, register, upload, verified_advocate
from app import db
from app.config import settings
from app.routers import admin as admin_router
from app.security import make_token

KEY = "test-admin-key"


@pytest.fixture(autouse=True)
def fresh_throttle():
    admin_router.throttle.reset()
    yield
    admin_router.throttle.reset()


@pytest.fixture
def manual_review(monkeypatch):
    monkeypatch.setattr(settings, "kyc_auto_approve", False)


def login(client, key=KEY):
    return client.post("/api/admin/login", json={"key": key})


def admin_headers(client):
    r = login(client)
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


def pending_advocate(client, provider_type="advocate_translator", name="Rahul Sharma", **form_over):
    H, user = register(client, "advocate", name, provider_type)
    form, files = kyc_form(provider_type=provider_type, **form_over)
    r = client.post("/api/advocate/kyc", headers=H, data=form, files=files)
    assert r.status_code == 200 and r.json()["status"] == "pending", r.text
    return H, user


def decide(client, A, user, decision, note=""):
    return client.post(f"/api/admin/kyc/{user['id']}/decision", headers=A, json={"decision": decision, "note": note})


# ---------- sign-in & protection ----------
def test_login_returns_a_two_hour_session_token(client):
    r = login(client)
    assert r.status_code == 200 and r.json()["expires_in"] == 7200
    payload = jwt.decode(r.json()["token"], options={"verify_signature": False})
    assert payload["exp"] - payload["iat"] == 7200 and payload["typ"] == "admin"


def test_wrong_key_is_rejected_and_the_key_is_not_a_bearer_token(client):
    assert login(client, "nope").status_code == 401 and login(client, "").status_code == 401
    assert client.get("/api/admin/kyc", headers={"Authorization": f"Bearer {KEY}"}).status_code == 401


def test_login_is_locked_after_repeated_failures(client):
    for _ in range(5):
        assert login(client, "bad").status_code == 401
    r = login(client, KEY)                                   # even the right key waits out the lockout
    assert r.status_code == 429 and "Too many incorrect attempts" in r.json()["detail"]


def test_a_customer_or_advocate_token_cannot_open_admin(client):
    C, _ = register(client, "customer")
    V, _ = verified_advocate(client)
    for H in (C, V):
        assert client.get("/api/admin/kyc", headers=H).status_code == 401
        assert client.post(f"/api/admin/kyc/{'a' * 24}/decision", headers=H, json={"decision": "verified"}).status_code == 401


def test_an_admin_token_cannot_be_used_as_a_user_token(client):
    A = admin_headers(client)
    assert client.get("/api/auth/me", headers=A).status_code == 401
    assert client.get("/api/customer/summary", headers=A).status_code == 401


def test_expired_and_rotated_sessions_are_refused(client, monkeypatch):
    monkeypatch.setattr(settings, "admin_session_seconds", -10)
    expired = admin_headers(client)
    monkeypatch.setattr(settings, "admin_session_seconds", 7200)
    r = client.get("/api/admin/kyc", headers=expired)
    assert r.status_code == 401 and "expired" in r.json()["detail"]
    good = admin_headers(client)
    assert client.get("/api/admin/kyc", headers=good).status_code == 200
    monkeypatch.setattr(settings, "admin_key", "a-new-key")                       # key rotated: every old session dies
    assert client.get("/api/admin/kyc", headers=good).status_code == 401


def test_admin_login_disabled_without_a_key(client, monkeypatch):
    monkeypatch.setattr(settings, "admin_key", "")
    assert login(client).status_code == 503


# ---------- listing ----------
def test_list_shows_applicants_with_counts_and_account_details(client, manual_review):
    A = admin_headers(client)
    before = client.get("/api/admin/kyc", headers=A).json()["counts"]
    _, u1 = pending_advocate(client, "advocate_translator", "Asha Bose")
    _, u2 = pending_advocate(client, "court_certified", "Dev Rao")
    body = client.get("/api/admin/kyc?status=pending", headers=A).json()
    assert body["counts"]["pending"] == before["pending"] + 2
    row = next(r for r in body["submissions"] if r["user_id"] == u2["id"])
    assert row["account_name"] == "Dev Rao" and row["account_email"] == u2["email"] and row["role"] == "advocate"
    assert row["provider_type"] == "court_certified" and row["provider_label"] == "Court Certified Translator"
    assert row["status"] == "pending" and row["checks"] and row["id_masked"].endswith(row["id_masked"][-4:]) and "id_hash" not in row
    assert u1["id"] in {r["user_id"] for r in body["submissions"]}


def test_list_rejects_an_unknown_status(client):
    assert client.get("/api/admin/kyc?status=bogus", headers=admin_headers(client)).status_code == 422


# ---------- decisions ----------
def test_approve_unlocks_the_portal_and_is_idempotent(client, manual_review):
    A = admin_headers(client)
    H, u = pending_advocate(client)
    assert client.get("/api/advocate/jobs", headers=H).status_code == 403            # locked while pending
    r = decide(client, A, u, "verified", "Looks good")
    assert r.status_code == 200 and r.json() == {"user_id": u["id"], "status": "verified", "unchanged": False, "released_jobs": 0}
    assert client.get("/api/advocate/jobs", headers=H).status_code == 200            # unlocked
    assert client.get("/api/auth/me", headers=H).json()["user"]["kyc_status"] == "verified"
    again = decide(client, A, u, "verified")
    assert again.status_code == 200 and again.json()["unchanged"] is True
    rec = client.get("/api/advocate/kyc", headers=H).json()["kyc"]
    assert rec["method"] == "manual review" and rec["reviewer_note"] == "Looks good" and rec["decided_at"]


def test_reject_needs_a_reason_and_the_applicant_sees_it(client, manual_review):
    A = admin_headers(client)
    H, u = pending_advocate(client)
    assert decide(client, A, u, "rejected").status_code == 422
    assert decide(client, A, u, "rejected", "bad").status_code == 422                # under 5 characters
    assert decide(client, A, u, "rejected", "  The ID scan is blurry  ").status_code == 200
    mine = client.get("/api/advocate/kyc", headers=H).json()
    assert mine["status"] == "rejected" and mine["kyc"]["reviewer_note"] == "The ID scan is blurry"
    form, files = kyc_form()                                                          # they can correct and submit again
    assert client.post("/api/advocate/kyc", headers=H, data=form, files=files).status_code == 200


def test_decisions_move_applications_between_tabs(client, manual_review):
    A = admin_headers(client)
    _, u = pending_advocate(client)
    c0 = client.get("/api/admin/kyc", headers=A).json()["counts"]
    decide(client, A, u, "verified")
    c1 = client.get("/api/admin/kyc", headers=A).json()["counts"]
    assert (c1["pending"], c1["verified"]) == (c0["pending"] - 1, c0["verified"] + 1)
    assert u["id"] in {r["user_id"] for r in client.get("/api/admin/kyc?status=verified", headers=A).json()["submissions"]}
    decide(client, A, u, "rejected", "Credential expired")                            # revoking a verified professional
    assert u["id"] in {r["user_id"] for r in client.get("/api/admin/kyc?status=rejected", headers=A).json()["submissions"]}


def test_decision_for_unknown_or_invalid_users(client):
    A = admin_headers(client)
    assert client.post(f"/api/admin/kyc/{'0' * 24}/decision", headers=A, json={"decision": "verified"}).status_code == 404
    assert client.post("/api/admin/kyc/not-an-id/decision", headers=A, json={"decision": "verified"}).status_code == 404
    assert client.post(f"/api/admin/kyc/{'0' * 24}/decision", headers=A, json={"decision": "maybe"}).status_code == 422


def test_revoking_releases_in_progress_jobs_back_to_the_board(client, fake_ai):
    cust, _ = register(client, "customer")
    rid = upload(client, cust).json()["request"]["id"]; get_request(client, cust, rid); pay_translation(client, cust, rid)
    assert client.post("/api/customer/payments/checkout", headers=cust, json={"kind": "certification", "request_id": rid, "certification_type": "certified", **GOOD_CARD}).status_code == 200
    H, u = verified_advocate(client, provider_type="advocate_translator")
    job = next(j for j in client.get("/api/advocate/jobs", headers=H).json()["jobs"] if j["type"] == "certified")
    assert client.post(f"/api/advocate/jobs/{job['id']}/accept", headers=H).status_code == 200
    A = admin_headers(client)
    r = decide(client, A, u, "rejected", "Credential was found to be invalid")
    assert r.json()["released_jobs"] == 1
    assert client.get("/api/advocate/jobs?scope=mine", headers=H).status_code == 403          # locked out
    other, _ = verified_advocate(client, provider_type="certified")
    assert job["id"] in {j["id"] for j in client.get("/api/advocate/jobs", headers=other).json()["jobs"]}   # open for others again
    assert client.post(f"/api/advocate/jobs/{job['id']}/accept", headers=other).status_code == 200


def test_every_decision_is_written_to_the_audit_log(client, manual_review):
    A = admin_headers(client)
    _, u = pending_advocate(client)
    decide(client, A, u, "rejected", "Name does not match the ID")
    entry = db.admin_audit.find_one({"user_id": db.oid(u["id"])})
    assert entry and entry["action"] == "rejected" and entry["from"] == "pending" and entry["note"] == "Name does not match the ID"


def test_applicant_is_emailed_but_a_mail_failure_never_blocks(client, manual_review, monkeypatch):
    sent = []
    from app.services import mailer
    monkeypatch.setattr(mailer, "send", lambda to, subject, body: sent.append((to, subject, body)) or "console")
    A = admin_headers(client)
    _, u = pending_advocate(client)
    decide(client, A, u, "rejected", "Please upload a clearer ID")
    assert sent and sent[0][0] == u["email"] and "Please upload a clearer ID" in sent[0][2]
    monkeypatch.setattr(mailer, "send", lambda *a: (_ for _ in ()).throw(RuntimeError("smtp down")))
    assert decide(client, A, u, "verified").status_code == 200


# ---------- documents ----------
def test_documents_need_admin_auth_are_served_inline_and_never_cached(client, manual_review):
    A = admin_headers(client)
    _, u = pending_advocate(client)
    assert client.get(f"/api/admin/kyc/{u['id']}/document/id").status_code == 401
    r = client.get(f"/api/admin/kyc/{u['id']}/document/id", headers=A)
    assert r.status_code == 200 and r.headers["cache-control"] == "no-store" and r.headers["x-content-type-options"] == "nosniff"
    assert r.headers["content-type"].startswith("application/pdf") and r.headers["content-disposition"].startswith("inline")
    assert client.get(f"/api/admin/kyc/{u['id']}/document/credential", headers=A).headers["content-type"].startswith("image/png")


def test_document_paths_cannot_escape_the_kyc_folder(client):
    A = admin_headers(client)
    for bad in ("..", "%2e%2e", "..%2f..", "x" * 5):
        assert client.get(f"/api/admin/kyc/{bad}/document/id", headers=A).status_code == 404
    assert client.get(f"/api/admin/kyc/{'0' * 24}/document/other", headers=A).status_code == 422


def test_a_passed_check_reads_as_a_confirmation_not_as_an_instruction(client, manual_review):
    A = admin_headers(client)
    _, u = pending_advocate(client)
    row = next(r for r in client.get("/api/admin/kyc", headers=A).json()["submissions"] if r["user_id"] == u["id"])
    by_name = {c["name"]: c for c in row["checks"]}
    assert by_name["Legal name"]["passed"] and by_name["Legal name"]["detail"] == "Full legal name provided (first and last name)."
    assert not any(c["passed"] and c["detail"].lower().startswith(("enter ", "choose ")) for c in row["checks"])
    _, mismatch = pending_advocate(client, full_name="Totally Different")                      # a failed check keeps its explanation
    row = next(r for r in client.get("/api/admin/kyc", headers=A).json()["submissions"] if r["user_id"] == mismatch["id"])
    failed = [c for c in row["checks"] if not c["passed"]]
    assert failed and "manual review needed" in failed[0]["detail"]
