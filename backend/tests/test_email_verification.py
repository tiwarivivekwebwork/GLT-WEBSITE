from datetime import timedelta
import pytest
from app import db
from app.config import settings
from app.services import emails, mailer


@pytest.fixture
def verify_on(monkeypatch):
    """Turn verification on and capture the e-mailed codes instead of sending them."""
    monkeypatch.setattr(settings, "email_verification", True)
    sent = []
    monkeypatch.setattr(mailer, "send_verification_code", lambda to, name, code: sent.append((to, code)) or "email")
    return sent


def start(client, email, **over):
    body = {"name": "Priya Shah", "email": email, "password": "password1", "role": "customer", **over}
    return client.post("/api/auth/register", json=body)


def test_account_is_only_created_after_the_emailed_code_is_entered(client, verify_on):
    r = start(client, "owner@example.com")
    assert r.status_code == 202 and r.json()["verification_required"] and r.json()["delivery"] == "email" and "token" not in r.json()
    assert db.users.find_one({"email": "owner@example.com"}) is None                           # nothing created yet
    assert client.post("/api/auth/login", json={"email": "owner@example.com", "password": "password1", "role": "customer"}).status_code == 401
    (to, code), = verify_on
    assert to == "owner@example.com" and len(code) == 6 and code.isdigit()
    assert code not in str(db.pending_registrations.find_one({"email": "owner@example.com"}))   # the code itself is never stored
    ok = client.post("/api/auth/register/verify", json={"email": "owner@example.com", "code": code})
    assert ok.status_code == 201 and ok.json()["token"] and ok.json()["user"]["email"] == "owner@example.com"
    assert db.users.find_one({"email": "owner@example.com"})["email_verified"] is True
    assert db.pending_registrations.find_one({"email": "owner@example.com"}) is None
    assert client.post("/api/auth/login", json={"email": "owner@example.com", "password": "password1", "role": "customer"}).status_code == 200
    assert client.post("/api/auth/register/verify", json={"email": "owner@example.com", "code": code}).status_code == 404   # can't be replayed


def test_professionals_keep_their_type_through_verification(client, verify_on):
    start(client, "pro@example.com", role="advocate", provider_type="court_certified")
    user = client.post("/api/auth/register/verify", json={"email": "pro@example.com", "code": verify_on[-1][1]}).json()["user"]
    assert user["provider_type"] == "court_certified" and user["kyc_status"] == "not_submitted" and user["tokens"] == 5


def test_wrong_codes_are_counted_and_lock_after_five(client, verify_on):
    start(client, "wrong@example.com"); good = verify_on[-1][1]
    bad = "000000" if good != "000000" else "111111"
    msgs = [client.post("/api/auth/register/verify", json={"email": "wrong@example.com", "code": bad}).json()["detail"] for _ in range(5)]
    assert "4 attempts left" in msgs[0] and "1 attempt left" in msgs[3] and "Too many" in msgs[4]
    r = client.post("/api/auth/register/verify", json={"email": "wrong@example.com", "code": good})
    assert r.status_code == 429                                                                  # even the right code is refused after lock-out
    assert db.users.find_one({"email": "wrong@example.com"}) is None


def test_expired_codes_are_refused(client, verify_on):
    start(client, "late@example.com")
    db.pending_registrations.update_one({"email": "late@example.com"}, {"$set": {"expires_at": db.now() - timedelta(seconds=1)}})
    r = client.post("/api/auth/register/verify", json={"email": "late@example.com", "code": verify_on[-1][1]})
    assert r.status_code == 410 and "expired" in r.json()["detail"]
    assert db.users.find_one({"email": "late@example.com"}) is None


def test_resend_has_a_cooldown_a_fresh_code_and_an_hourly_cap(client, verify_on):
    start(client, "again@example.com"); first = verify_on[-1][1]
    r = client.post("/api/auth/register/resend", json={"email": "again@example.com"})
    assert r.status_code == 429 and "wait" in r.json()["detail"]                                 # too soon
    def cool_down(): db.pending_registrations.update_one({"email": "again@example.com"}, {"$set": {"last_sent_at": db.now() - timedelta(minutes=2)}})
    cool_down()
    assert client.post("/api/auth/register/resend", json={"email": "again@example.com"}).status_code == 202
    second = verify_on[-1][1]
    if second != first:
        assert client.post("/api/auth/register/verify", json={"email": "again@example.com", "code": first}).status_code == 400   # the old code stops working
    for _ in range(3):
        cool_down(); client.post("/api/auth/register/resend", json={"email": "again@example.com"})
    cool_down(); r = client.post("/api/auth/register/resend", json={"email": "again@example.com"})
    assert r.status_code == 429 and "hour" in r.json()["detail"]
    assert client.post("/api/auth/register/resend", json={"email": "nobody@example.com"}).status_code == 404


def test_only_real_addresses_can_start_a_signup(client, verify_on):
    assert start(client, "x@mailinator.com").status_code == 422 and start(client, "x@sub.yopmail.com").status_code == 422
    assert "disposable" in start(client, "y@guerrillamail.com").json()["detail"].lower()
    assert start(client, "not-an-email").status_code == 422
    assert verify_on == []                                                                       # nothing is e-mailed to invalid/disposable addresses
    assert emails.is_disposable("a@mailinator.com") and emails.is_disposable("a@x.mailinator.com") and not emails.is_disposable("a@gmail.com")
    # an address that already has an account can't start again
    db.users.insert_one({"email": "taken@example.com", "name": "Taken", "role": "customer", "password_hash": "x", "created_at": db.now()})
    assert start(client, "TAKEN@example.com").status_code == 409


def test_email_failure_is_reported_not_swallowed(client, monkeypatch):
    monkeypatch.setattr(settings, "email_verification", True)
    def boom(*a): raise mailer.MailError("smtp down")
    monkeypatch.setattr(mailer, "send_verification_code", boom)
    r = start(client, "broken@example.com")
    assert r.status_code == 502 and "couldn't send" in r.json()["detail"]


def test_without_smtp_the_code_goes_to_the_console(client, monkeypatch, capsys):
    monkeypatch.setattr(settings, "email_verification", True); monkeypatch.setattr(settings, "smtp_host", "")
    r = start(client, "console@example.com")
    assert r.json()["delivery"] == "console" and "Verification code for console@example.com" in capsys.readouterr().out


def test_smtp_message_is_built_and_sent(monkeypatch):
    sent = {}
    class FakeSMTP:
        def __init__(self, host, port, timeout=None, context=None): sent["host"] = (host, port)
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def starttls(self, context=None): sent["tls"] = True
        def login(self, u, p): sent["login"] = (u, p)
        def send_message(self, msg): sent["msg"] = msg
    monkeypatch.setattr(mailer.smtplib, "SMTP", FakeSMTP)
    for k, v in dict(smtp_host="smtp.example.com", smtp_port=587, smtp_user="bot@example.com", smtp_password="pw", smtp_from="bot@example.com").items():
        monkeypatch.setattr(settings, k, v)
    assert mailer.send_verification_code("to@example.com", "Priya", "123456") == "email"
    assert sent["host"] == ("smtp.example.com", 587) and sent["tls"] and sent["login"] == ("bot@example.com", "pw")
    assert sent["msg"]["To"] == "to@example.com" and "123456" in sent["msg"].get_body(("plain",)).get_content() and "123456" in sent["msg"].get_body(("html",)).get_content()
