"""E-mail verified sign-up: code is mailed, account only exists after the right code, with limits on guessing and resending."""
import re
import uuid

import pytest
from app import db
from app.config import settings
from app.services import mailer


@pytest.fixture
def verify_on(monkeypatch):
    monkeypatch.setattr(settings, "email_verification", True)
    outbox = []
    monkeypatch.setattr(mailer, "send", lambda to, subject, body: outbox.append((to, subject, body)) or "console")
    return outbox


def email():
    return f"person-{uuid.uuid4().hex[:8]}@example.com"


def start(client, addr, **extra):
    body = {"name": "Priya Nair", "email": addr, "password": "password1", "role": "customer", **extra}
    return client.post("/api/auth/register", json=body)


def code_from(outbox):
    return re.search(r"\b(\d{6})\b", outbox[-1][2]).group(1)


def expire_cooldown(addr):
    db.pending_signups.update_one({"_id": addr.lower()}, {"$set": {"last_sent_at": db.now().replace(year=2020)}})


def test_register_sends_a_code_and_creates_no_account_yet(client, verify_on):
    a = email()
    r = start(client, a)
    assert r.status_code == 202
    assert r.json() == {"verification_required": True, "email": a, "delivery": "console", "expires_in": 600, "resend_after": 60}
    assert "token" not in r.json()
    assert db.users.find_one({"email": a}) is None
    assert verify_on[0][0] == a and re.search(r"\b\d{6}\b", verify_on[0][2])
    assert db.pending_signups.find_one({"_id": a})["code_hash"] != code_from(verify_on)       # stored hashed, never in clear


def test_correct_code_creates_the_account_and_signs_in(client, verify_on):
    a = email(); start(client, a)
    r = client.post("/api/auth/register/verify", json={"email": a.upper(), "code": code_from(verify_on)})
    assert r.status_code == 201 and r.json()["user"]["email"] == a and r.json()["user"]["role"] == "customer"
    me = client.get("/api/auth/me", headers={"Authorization": f"Bearer {r.json()['token']}"})
    assert me.status_code == 200
    assert db.users.find_one({"email": a})["email_verified"] is True and db.pending_signups.find_one({"_id": a}) is None
    assert client.post("/api/auth/login", json={"email": a, "password": "password1", "role": "customer"}).status_code == 200


def test_professional_sign_up_keeps_type_and_starts_unverified(client, verify_on):
    a = email(); start(client, a, role="advocate", provider_type="court_certified")
    u = client.post("/api/auth/register/verify", json={"email": a, "code": code_from(verify_on)}).json()["user"]
    assert u["provider_type"] == "court_certified" and u["kyc_status"] == "not_submitted" and u["tokens"] == 5


def test_a_code_cannot_be_used_twice(client, verify_on):
    a = email(); start(client, a); c = code_from(verify_on)
    assert client.post("/api/auth/register/verify", json={"email": a, "code": c}).status_code == 201
    assert client.post("/api/auth/register/verify", json={"email": a, "code": c}).status_code == 400


def test_wrong_codes_are_counted_and_then_the_signup_is_burned(client, verify_on):
    a = email(); start(client, a); good = code_from(verify_on); bad = "000000" if good != "000000" else "111111"
    r = client.post("/api/auth/register/verify", json={"email": a, "code": bad})
    assert r.status_code == 400 and "4 attempts left" in r.json()["detail"]
    for left in (3, 2, 1):
        assert f"{left} attempt" in client.post("/api/auth/register/verify", json={"email": a, "code": bad}).json()["detail"]
    r = client.post("/api/auth/register/verify", json={"email": a, "code": bad})
    assert r.status_code == 429 and "start sign-up again" in r.json()["detail"]
    assert client.post("/api/auth/register/verify", json={"email": a, "code": good}).status_code == 400   # even the right code is now dead
    assert db.users.find_one({"email": a}) is None


def test_expired_code_is_refused(client, verify_on):
    a = email(); start(client, a)
    db.pending_signups.update_one({"_id": a}, {"$set": {"expires_at": db.now().replace(year=2020)}})
    r = client.post("/api/auth/register/verify", json={"email": a, "code": code_from(verify_on)})
    assert r.status_code == 400 and "expired" in r.json()["detail"]


def test_verifying_an_email_that_never_signed_up(client, verify_on):
    assert client.post("/api/auth/register/verify", json={"email": email(), "code": "123456"}).status_code == 400


def test_resend_has_a_cooldown_then_issues_a_new_code(client, verify_on):
    a = email(); start(client, a); first = code_from(verify_on)
    r = client.post("/api/auth/register/resend", json={"email": a})
    assert r.status_code == 429 and "Please wait" in r.json()["detail"] and len(verify_on) == 1
    expire_cooldown(a)
    r = client.post("/api/auth/register/resend", json={"email": a})
    assert r.status_code == 200 and r.json()["resend_after"] == 60 and len(verify_on) == 2
    second = code_from(verify_on)
    if second != first:  # the old code stops working once a new one is issued
        assert client.post("/api/auth/register/verify", json={"email": a, "code": first}).status_code == 400
    assert client.post("/api/auth/register/verify", json={"email": a, "code": second}).status_code == 201


def test_resend_is_capped(client, verify_on):
    a = email(); start(client, a)
    for _ in range(4):
        expire_cooldown(a); assert client.post("/api/auth/register/resend", json={"email": a}).status_code == 200
    expire_cooldown(a)
    r = client.post("/api/auth/register/resend", json={"email": a})
    assert r.status_code == 429 and "Too many verification codes" in r.json()["detail"]


def test_resend_without_a_signup(client, verify_on):
    assert client.post("/api/auth/register/resend", json={"email": email()}).status_code == 400


def test_submitting_the_form_again_right_away_keeps_the_same_code(client, verify_on):
    a = email(); start(client, a)
    r = start(client, a, name="Priya N. Nair")
    assert r.status_code == 202 and 0 < r.json()["resend_after"] <= 60 and len(verify_on) == 1     # no second e-mail
    u = client.post("/api/auth/register/verify", json={"email": a, "code": code_from(verify_on)}).json()["user"]
    assert u["name"] == "Priya N. Nair"                                                             # corrected details were kept


def test_existing_email_and_disposable_domains_are_refused(client, verify_on):
    a = email(); start(client, a); client.post("/api/auth/register/verify", json={"email": a, "code": code_from(verify_on)})
    r = start(client, a); assert r.status_code == 409 and "already exists" in r.json()["detail"]
    for bad in ("x@mailinator.com", "x@sub.yopmail.com", "X@Guerrillamail.COM"):
        r = start(client, bad); assert r.status_code == 422 and "disposable" in r.json()["detail"], bad
    assert start(client, "someone@gmail.com").status_code == 202


def test_professional_without_a_type_is_refused_before_any_mail(client, verify_on):
    assert start(client, email(), role="advocate").status_code == 422 and verify_on == []


def test_smtp_failure_gives_a_friendly_error_and_leaves_nothing_behind(client, verify_on, monkeypatch):
    def boom(*a):
        raise mailer.MailError("connection refused")
    monkeypatch.setattr(mailer, "send", boom)
    a = email(); r = start(client, a)
    assert r.status_code == 502 and "couldn't send" in r.json()["detail"] and "connection refused" not in r.json()["detail"]
    assert client.post("/api/auth/register/verify", json={"email": a, "code": "123456"}).status_code == 400      # no usable code exists
    monkeypatch.setattr(mailer, "send", lambda to, subject, body: verify_on.append((to, subject, body)) or "console")
    assert start(client, a).status_code == 202 and len(verify_on) == 1                                          # an immediate retry really sends
    assert client.post("/api/auth/register/verify", json={"email": a, "code": code_from(verify_on)}).status_code == 201


def test_verification_can_be_switched_off(client, monkeypatch):
    monkeypatch.setattr(settings, "email_verification", False)
    r = start(client, email()); assert r.status_code == 201 and r.json()["token"]
