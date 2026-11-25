"""Forgot / reset password: single-use time-limited link, no account enumeration, sessions revoked, lockout lifted."""
import re
from datetime import timedelta

import pytest
from conftest import register
from app import db as database
from app.config import settings
from app.routers import languages
from app.services import mailer


@pytest.fixture(autouse=True)
def clean(monkeypatch):
    database.password_resets.delete_many({})
    database.activity_logs.delete_many({})
    languages.reset_cache()
    monkeypatch.setattr(settings, "public_url", "https://glt.example.com")
    monkeypatch.setattr(settings, "reset_max_per_ip_hour", 1000)       # (the per-address limit has its own test)


@pytest.fixture
def outbox(monkeypatch):
    sent = []
    monkeypatch.setattr(mailer, "send", lambda to, subject, body: sent.append({"to": to, "subject": subject, "body": body}) or "console")
    return sent


def token_in(mail) -> str:
    return re.search(r"reset-password\?token=([\w\-]+)", mail["body"]).group(1)


def forgot(client, email):
    return client.post("/api/auth/forgot-password", json={"email": email})


def login(client, email, password, role="customer"):
    return client.post("/api/auth/login", json={"email": email, "password": password, "role": role})


def test_known_and_unknown_addresses_get_the_same_answer(client, outbox):
    C, user = register(client, "customer")
    a, b = forgot(client, user["email"]), forgot(client, "nobody-here@example.com")
    assert a.status_code == b.status_code == 200 and a.json() == b.json()          # no way to tell who has an account
    assert [m["to"] for m in outbox] == [user["email"]]                           # but only the real one got mail
    assert "30 minutes" in outbox[0]["body"] and outbox[0]["body"].count("https://glt.example.com/reset-password?token=") == 1


def test_full_reset_flow_and_the_link_works_once(client, outbox):
    C, user = register(client, "customer")
    forgot(client, user["email"])
    token = token_in(outbox[0])
    chk = client.get(f"/api/auth/reset-password/check?token={token}").json()
    assert chk["status"] == "valid" and 1 <= chk["minutes_left"] <= 30
    r = client.post("/api/auth/reset-password", json={"token": token, "password": "brand-new-pass1"})
    assert r.status_code == 200 and r.json()["ok"] and r.json()["portal"] == "customer"
    assert login(client, user["email"], "brand-new-pass1").status_code == 200
    assert login(client, user["email"], "password1").status_code == 401
    again = client.post("/api/auth/reset-password", json={"token": token, "password": "another-pass22"})
    assert again.status_code == 400 and again.json()["code"] == "used" and "already been used" in again.json()["detail"]
    assert client.get(f"/api/auth/reset-password/check?token={token}").json()["status"] == "used"
    assert outbox[-1]["subject"].endswith("password was changed") and outbox[-1]["to"] == user["email"]   # confirmation mail


def test_expired_and_invalid_links_are_explained(client, outbox):
    C, user = register(client, "customer")
    forgot(client, user["email"]); token = token_in(outbox[0])
    database.password_resets.update_many({}, {"$set": {"expires_at": database.now() - timedelta(minutes=1)}})
    chk = client.get(f"/api/auth/reset-password/check?token={token}").json()
    assert chk["status"] == "expired" and "expired" in chk["message"]
    r = client.post("/api/auth/reset-password", json={"token": token, "password": "brand-new-pass1"})
    assert r.status_code == 400 and r.json()["code"] == "expired"
    assert login(client, user["email"], "password1").status_code == 200            # nothing changed
    bad = client.post("/api/auth/reset-password", json={"token": "x" * 43, "password": "brand-new-pass1"})
    assert bad.status_code == 400 and bad.json()["code"] == "invalid"
    assert client.get("/api/auth/reset-password/check?token=nonsense-nonsense").json()["status"] == "invalid"


def test_the_token_is_not_stored_and_a_new_link_replaces_the_old_one(client, outbox):
    C, user = register(client, "customer")
    forgot(client, user["email"]); first = token_in(outbox[0])
    forgot(client, user["email"]); second = token_in(outbox[1])
    assert first != second
    assert all(first not in str(d) and second not in str(d) for d in database.password_resets.find())    # only a keyed hash is kept
    assert client.get(f"/api/auth/reset-password/check?token={first}").json()["status"] == "used"
    assert client.get(f"/api/auth/reset-password/check?token={second}").json()["status"] == "valid"


def test_password_rules_do_not_burn_the_link(client, outbox):
    C, user = register(client, "customer")
    forgot(client, user["email"]); token = token_in(outbox[0])
    assert client.post("/api/auth/reset-password", json={"token": token, "password": "short"}).status_code == 422
    assert client.post("/api/auth/reset-password", json={"token": token, "password": "é" * 40}).status_code == 422     # > 72 bytes
    same = client.post("/api/auth/reset-password", json={"token": token, "password": "password1"})
    assert same.status_code == 422 and "current password" in same.json()["detail"]
    assert client.get(f"/api/auth/reset-password/check?token={token}").json()["status"] == "valid"
    assert client.post("/api/auth/reset-password", json={"token": token, "password": "brand-new-pass1"}).status_code == 200


def test_reset_signs_out_old_sessions_and_lifts_a_lockout(client, outbox):
    C, user = register(client, "customer")
    assert client.get("/api/auth/me", headers=C).status_code == 200
    for _ in range(settings.login_max_failures):
        login(client, user["email"], "wrong-password")
    assert login(client, user["email"], "password1").status_code == 429            # locked out…
    forgot(client, user["email"])
    client.post("/api/auth/reset-password", json={"token": token_in(outbox[0]), "password": "brand-new-pass1"})
    ok = login(client, user["email"], "brand-new-pass1")
    assert ok.status_code == 200                                                    # …the reset lifts it
    assert client.get("/api/auth/me", headers=C).status_code == 401                 # the old session is gone
    assert "password was changed" in client.get("/api/auth/me", headers=C).json()["detail"]
    assert client.get("/api/auth/me", headers={"Authorization": f"Bearer {ok.json()['token']}"}).status_code == 200


def test_professionals_are_sent_back_to_their_own_portal(client, outbox):
    H, user = register(client, "advocate", provider_type="court_certified")
    forgot(client, user["email"])
    r = client.post("/api/auth/reset-password", json={"token": token_in(outbox[0]), "password": "brand-new-pass1"})
    assert r.json()["portal"] == "court_certified"
    assert login(client, user["email"], "brand-new-pass1", "advocate").status_code == 200


def test_limits_per_account_and_per_address(client, outbox, monkeypatch):
    C, user = register(client, "customer")
    for _ in range(settings.reset_max_per_hour + 2):
        assert forgot(client, user["email"]).status_code == 200
    assert len(outbox) == settings.reset_max_per_hour                              # the rest were ignored quietly
    monkeypatch.setattr(settings, "reset_max_per_ip_hour", 2)
    database.activity_logs.delete_many({})
    assert [forgot(client, f"x{i}@example.com").status_code for i in range(3)] == [200, 200, 429]


def test_links_are_never_built_from_the_host_header(client, outbox, monkeypatch):
    C, user = register(client, "customer")
    monkeypatch.setattr(settings, "public_url", "")
    monkeypatch.setattr(settings, "smtp_host", "smtp.example.com")                 # real e-mail but PUBLIC_URL forgotten
    r = client.post("/api/auth/forgot-password", json={"email": user["email"]}, headers={"Host": "evil.example"})
    assert r.status_code == 503 and not outbox
    monkeypatch.setattr(settings, "smtp_host", "")                                 # local testing: console delivery is fine
    forgot(client, user["email"])
    assert outbox and "/reset-password?token=" in outbox[0]["body"]


def test_mail_failure_does_not_reveal_anything(client, monkeypatch):
    C, user = register(client, "customer")
    def boom(*a, **k): raise mailer.MailError("smtp down")
    monkeypatch.setattr(mailer, "send", boom)
    r = forgot(client, user["email"])
    assert r.status_code == 200 and r.json()["ok"] and database.password_resets.count_documents({}) == 0


def test_security_log_has_events_but_no_secrets(client, outbox):
    import json
    C, user = register(client, "customer")
    forgot(client, user["email"]); token = token_in(outbox[0])
    client.post("/api/auth/reset-password", json={"token": token, "password": "brand-new-pass1"})
    A = {"Authorization": f"Bearer {client.post('/api/admin/login', json={'key': 'test-admin-key'}).json()['token']}"}
    logs = client.get("/api/admin/logs?kind=security&limit=200", headers=A).json()["logs"]
    events = {l["meta"].get("event") for l in logs}
    assert {"password_reset_requested", "password_reset_completed"} <= events
    blob = json.dumps(logs)
    assert token not in blob and user["email"] not in blob and "brand-new-pass1" not in blob


def test_long_passwords_are_refused_at_sign_up_instead_of_crashing(client):
    r = client.post("/api/auth/register", json={"name": "Long Pw", "email": "longpw@example.com", "password": "é" * 40, "role": "customer"})
    assert r.status_code == 422 and "too long" in r.json()["detail"]
