"""Admin accounts: first-time super-admin setup, password + authenticator sign-in, roles, admin management, audit trail, operations."""
import time

import pytest
from conftest import GOOD_CARD, pay_translation, register, upload, verified_advocate
from app import db
from app.config import settings
from app.routers import admin as admin_router
from app.services import admin_accounts as acc

KEY = "test-admin-key"
PW = "Sup3r-secret-pw"


@pytest.fixture(autouse=True)
def fresh(monkeypatch):
    admin_router.throttle.reset()
    db.users.delete_many({"suspended": True})
    yield
    admin_router.throttle.reset()


def now_code(secret):
    return acc.code_at(secret, int(time.time() // 30))


def make_super(client, email="boss@glt.com"):
    r = client.post("/api/admin/setup", json={"key": KEY, "name": "Big Boss", "email": email, "password": PW})
    assert r.status_code == 201, r.text
    return email


def sign_in(client, email, password, secret=None):
    body = {"email": email, "password": password}
    if secret:
        db.admins.update_one({"email": email}, {"$set": {"last_totp_step": 0}})
        body["code"] = now_code(secret)
    return client.post("/api/admin/auth/login", json=body)


def enrol(client, email, password):
    r = sign_in(client, email, password); assert r.status_code == 200, r.text
    h = {"Authorization": f"Bearer {r.json()['token']}"}
    assert r.json()["setup_required"]
    secret = client.post("/api/admin/me/2fa/begin", headers=h).json()["secret"]
    r = client.post("/api/admin/me/2fa/confirm", headers=h, json={"code": now_code(secret)})
    assert r.status_code == 200, r.text
    assert r.json()["setup_required"] in (False, None)
    return {"Authorization": f"Bearer {r.json()['token']}"}, secret


@pytest.fixture
def boss(client):
    email = make_super(client)
    h, secret = enrol(client, email, PW)
    return h, email, secret


def new_admin(client, boss_h, name="Asha Admin", email="asha@glt.com"):
    r = client.post("/api/admin/admins", headers=boss_h, json={"name": name, "email": email})
    assert r.status_code == 201, r.text
    temp = r.json()["temporary_password"]
    # first sign-in: must change the password, then enrol 2FA
    r = sign_in(client, email, temp); h = {"Authorization": f"Bearer {r.json()['token']}"}
    assert r.json()["setup_required"]
    newpw = "Asha-new-pass1"
    r = client.post("/api/admin/me/password", headers=h, json={"current_password": temp, "new_password": newpw}); assert r.status_code == 200, r.text
    h = {"Authorization": f"Bearer {r.json()['token']}"}
    secret = client.post("/api/admin/me/2fa/begin", headers=h).json()["secret"]
    r = client.post("/api/admin/me/2fa/confirm", headers=h, json={"code": now_code(secret)}); assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}, email, newpw, secret


# ---------- setup & sign-in ----------
def test_status_first_time_then_normal(client):
    s = client.get("/api/admin/status").json()
    assert s["enabled"] and s["setup_required"] and s["key_login"]
    make_super(client)
    s = client.get("/api/admin/status").json()
    assert not s["setup_required"] and not s["key_login"]          # key sign-in switches itself off once a super admin exists


def test_setup_needs_correct_key_and_only_once(client):
    r = client.post("/api/admin/setup", json={"key": "nope", "name": "X Y", "email": "a@b.com", "password": PW}); assert r.status_code == 401
    make_super(client)
    r = client.post("/api/admin/setup", json={"key": KEY, "name": "Other Person", "email": "o@b.com", "password": PW}); assert r.status_code == 409


def test_key_login_refused_when_super_admin_exists_unless_enabled(client, monkeypatch):
    make_super(client)
    assert client.post("/api/admin/login", json={"key": KEY}).status_code == 403
    monkeypatch.setattr(settings, "admin_key_login", True)
    assert client.post("/api/admin/login", json={"key": KEY}).status_code == 200


def test_new_super_admin_must_enrol_2fa_before_anything_else(client):
    email = make_super(client)
    r = sign_in(client, email, PW)
    assert r.json()["setup_required"]
    h = {"Authorization": f"Bearer {r.json()['token']}"}
    assert client.get("/api/admin/overview", headers=h).status_code == 403     # setup-scope token is limited
    assert client.get("/api/admin/me", headers=h).status_code == 200


def test_login_needs_code_and_rejects_reuse_and_wrong(client, boss):
    _, email, secret = boss
    assert sign_in(client, email, PW).json() == {"needs_code": True}
    bad = client.post("/api/admin/auth/login", json={"email": email, "password": PW, "code": "000000"}); assert bad.status_code == 401
    ok = sign_in(client, email, PW, secret); assert ok.status_code == 200 and ok.json()["setup_required"] in (False, None)
    again = client.post("/api/admin/auth/login", json={"email": email, "password": PW, "code": now_code(secret)})
    assert again.status_code == 401                                              # the same code can't be used twice


def test_wrong_password_is_generic_and_throttled(client, boss):
    _, email, _ = boss
    assert client.post("/api/admin/auth/login", json={"email": email, "password": "wrong"}).json()["detail"] == "Incorrect email or password."
    assert client.post("/api/admin/auth/login", json={"email": "ghost@x.com", "password": "wrong"}).json()["detail"] == "Incorrect email or password."
    codes = [client.post("/api/admin/auth/login", json={"email": email, "password": "wrong"}).status_code for _ in range(10)]
    assert 429 in codes


# ---------- admin management (super only) ----------
def test_super_creates_admin_who_is_never_super(client, boss):
    h, _, _ = boss
    r = client.post("/api/admin/admins", headers=h, json={"name": "Asha Admin", "email": "asha@glt.com"}).json()
    assert r["admin"]["role"] == "admin" and len(r["temporary_password"]) >= 12
    assert db.admins.count_documents({"role": "super_admin"}) == 1


def test_plain_admin_cannot_manage_admins_or_read_audit(client, boss):
    h, _, _ = boss
    ah, *_ = new_admin(client, h)
    assert client.get("/api/admin/admins", headers=ah).status_code == 403
    assert client.get("/api/admin/audit", headers=ah).status_code == 403
    assert client.post("/api/admin/admins", headers=ah, json={"name": "Zed Zed", "email": "z@z.com"}).status_code == 403
    assert client.get("/api/admin/overview", headers=ah).status_code == 200      # but day-to-day tools work


def test_temp_password_forced_change_and_listing_hides_secrets(client, boss):
    h, _, _ = boss
    new_admin(client, h)
    rows = client.get("/api/admin/admins", headers=h).json()["admins"]
    assert {r["role"] for r in rows} == {"super_admin", "admin"}
    assert all("password_hash" not in r and "totp_secret_enc" not in r for r in rows)


def test_deactivate_ends_session_immediately_and_reactivate(client, boss):
    h, _, _ = boss
    ah, email, pw, secret = new_admin(client, h)
    aid = db.admins.find_one({"email": email})["_id"]
    assert client.get("/api/admin/overview", headers=ah).status_code == 200
    assert client.post(f"/api/admin/admins/{aid}/active", headers=h, json={"active": False}).status_code == 200
    assert client.get("/api/admin/overview", headers=ah).status_code == 401
    assert sign_in(client, email, pw, secret).status_code == 401
    client.post(f"/api/admin/admins/{aid}/active", headers=h, json={"active": True})
    assert sign_in(client, email, pw, secret).status_code == 200


def test_reset_gives_new_temp_password_and_removes_2fa(client, boss):
    h, _, _ = boss
    ah, email, pw, secret = new_admin(client, h)
    aid = db.admins.find_one({"email": email})["_id"]
    r = client.post(f"/api/admin/admins/{aid}/reset", headers=h).json()
    assert client.get("/api/admin/overview", headers=ah).status_code == 401
    s = sign_in(client, email, r["temporary_password"]).json()
    assert s["setup_required"]


def test_super_admin_account_cannot_be_modified(client, boss):
    h, email, _ = boss
    sid = db.admins.find_one({"email": email})["_id"]
    assert client.post(f"/api/admin/admins/{sid}/active", headers=h, json={"active": False}).status_code == 403
    assert client.post(f"/api/admin/admins/{sid}/reset", headers=h).status_code == 403


def test_change_password_revokes_old_sessions(client, boss):
    h, email, _ = boss
    ah, aemail, pw, secret = new_admin(client, h)
    r = client.post("/api/admin/me/password", headers=ah, json={"current_password": "bad", "new_password": "Another-pass-9"}); assert r.status_code == 400
    r = client.post("/api/admin/me/password", headers=ah, json={"current_password": pw, "new_password": "Another-pass-9"}); assert r.status_code == 200
    assert client.get("/api/admin/overview", headers=ah).status_code == 401
    assert client.get("/api/admin/overview", headers={"Authorization": f"Bearer {r.json()['token']}"}).status_code == 200


# ---------- audit trail ----------
def test_audit_names_each_admin_and_lists_everything_for_super(client, boss, monkeypatch):
    h, _, _ = boss
    ah, email, pw, secret = new_admin(client, h)
    u_h, u = register(client, "customer", "Carl Customer")
    r = client.post(f"/api/admin/users/{u['id']}/suspend", headers=ah, json={"reason": "chargeback fraud"}); assert r.status_code == 200, r.text
    rows = client.get("/api/admin/audit", headers=h).json()
    mine = [i for i in rows["items"] if i["action"] == "user_suspended"][0]
    assert mine["actor_name"] == "Asha Admin" and mine["target_label"] == "Carl Customer" and mine["detail"]["reason"] == "chargeback fraud"
    assert "Big Boss" in rows["actors"] and "Asha Admin" in rows["actors"]
    assert {i["action"] for i in client.get("/api/admin/audit?actor=Asha%20Admin", headers=h).json()["items"]} <= {"user_suspended", "admin_created", "password_changed", "two_factor_enabled", "login"}
    assert "password" not in str(rows).lower().replace("password_changed", "")


def test_kyc_decision_records_which_admin_decided(client, boss, monkeypatch):
    monkeypatch.setattr(settings, "kyc_auto_approve", False)
    h, _, _ = boss
    ah, *_ = new_admin(client, h)
    from conftest import kyc_form
    ph, pro = register(client, "advocate")
    form, files = kyc_form()
    r = client.post("/api/advocate/kyc", headers=ph, data=form, files=files); assert r.status_code in (200, 201), r.text
    r = client.post(f"/api/admin/kyc/{pro['id']}/decision", headers=ah, json={"decision": "verified"}); assert r.status_code == 200, r.text
    assert db.kyc.find_one({"user_id": db.oid(pro["id"])})["reviewed_by"] == "Asha Admin"
    assert any(i["action"] == "kyc_verified" and i["actor_name"] == "Asha Admin" for i in client.get("/api/admin/audit", headers=h).json()["items"])


# ---------- operations ----------
def test_ops_require_admin(client):
    for path in ("overview", "users", "requests", "payments", "jobs"):
        assert client.get(f"/api/admin/{path}").status_code == 401
    cust, _ = register(client, "customer")
    assert client.get("/api/admin/users", headers=cust).status_code in (401, 403)


def test_overview_users_search_and_detail(client, boss):
    h, _, _ = boss
    _, u = register(client, "customer", "Zelda Findme")
    ov = client.get("/api/admin/overview", headers=h).json()
    assert ov["users"]["customers"] >= 1 and "revenue" in ov["payments"]
    found = client.get("/api/admin/users?q=zelda", headers=h).json()
    assert found["total"] == 1 and found["items"][0]["email"] == u["email"] and "password_hash" not in str(found)
    d = client.get(f"/api/admin/users/{u['id']}", headers=h).json()
    assert d["user"]["name"] == "Zelda Findme" and "password_hash" not in str(d)


def test_suspended_user_is_locked_out_everywhere_and_can_be_restored(client, boss):
    h, _, _ = boss
    uh, u = register(client, "customer", "Sus Pect")
    assert client.get("/api/customer/summary", headers=uh).status_code == 200
    assert client.post(f"/api/admin/users/{u['id']}/suspend", headers=h, json={"reason": "x"}).status_code == 422   # reason too short
    assert client.post(f"/api/admin/users/{u['id']}/suspend", headers=h, json={"reason": "abuse reports"}).status_code == 200
    assert client.get("/api/customer/summary", headers=uh).status_code == 403                  # existing token stops working at once
    r = client.post("/api/auth/login", json={"email": u["email"], "password": "password1", "role": "customer"}); assert r.status_code == 403 and "suspended" in r.json()["detail"]
    assert client.post(f"/api/admin/users/{u['id']}/suspend", headers=h, json={"reason": "again"}).status_code == 409
    assert client.get("/api/admin/users?status=suspended", headers=h).json()["total"] == 1
    assert client.post(f"/api/admin/users/{u['id']}/unsuspend", headers=h).status_code == 200
    assert client.get("/api/customer/summary", headers=uh).status_code == 200


def test_orders_payments_jobs_metadata_only(client, boss, fake_ai):
    h, _, _ = boss
    ch, cust = register(client, "customer", "Olive Orders")
    upload(client, ch)
    orders = client.get("/api/admin/requests?q=olive", headers=h).json()
    assert orders["total"] >= 1 and orders["items"][0]["customer"] == "Olive Orders"
    blob = str(orders)
    assert "stored_filename" not in blob and "translated_text" not in blob
    assert client.get("/api/admin/payments", headers=h).status_code == 200
    assert client.get("/api/admin/jobs", headers=h).status_code == 200


def test_reassign_release_and_assign(client, boss, fake_ai):
    h, _, _ = boss
    ch, cust = register(client, "customer")
    adv_h, adv = verified_advocate(client)
    pro2_h, pro2 = verified_advocate(client)
    job = db.certifications.insert_one({"customer_id": db.oid(cust["id"]), "request_id": db.oid(cust["id"]), "type": "advocate_translator", "pages": 1, "amount": 100, "status": "in_progress",
                                        "advocate_id": db.oid(adv["id"]), "created_at": db.now(), "urgency": "normal", "target_language": "English"}).inserted_id
    assert client.post(f"/api/admin/jobs/{job}/reassign", headers=h, json={"action": "release", "reason": ""}).status_code == 422
    r = client.post(f"/api/admin/jobs/{job}/reassign", headers=h, json={"action": "release", "reason": "pro unreachable"}); assert r.status_code == 200 and r.json()["job"]["status"] == "open"
    r = client.post(f"/api/admin/jobs/{job}/reassign", headers=h, json={"action": "assign", "professional_id": pro2["id"], "reason": "manual match"})
    assert r.status_code == 200 and r.json()["job"]["professional_id"] == pro2["id"]
    unverified_h, unverified = register(client, "advocate")
    assert client.post(f"/api/admin/jobs/{job}/reassign", headers=h, json={"action": "assign", "professional_id": unverified["id"], "reason": "try"}).status_code == 409
    assert any(i["action"] == "job_assign" for i in client.get("/api/admin/audit", headers=h).json()["items"])


def test_plain_admin_cannot_read_security_or_admin_action_logs(client, boss):
    h, _, _ = boss
    ah, *_ = new_admin(client, h)
    client.post("/api/auth/login", json={"email": "ghost@x.com", "password": "wrong-pass1", "role": "customer"})
    sup = client.get("/api/admin/logs", headers=h, params={"kind": "security", "hours": 24}).json()
    assert sup["total"] >= 1 and sup["logs"][0]["ip"] is not None or sup["total"] >= 1
    plain = client.get("/api/admin/logs", headers=ah, params={"kind": "security", "hours": 24}).json()
    assert plain["total"] == 0 and plain.get("restricted") is True
    every = client.get("/api/admin/logs", headers=ah, params={"hours": 24, "limit": 200}).json()
    assert not {e["kind"] for e in every["logs"]} & {"security", "admin"} and all(e["ip"] is None for e in every["logs"])
    assert "admin" not in client.get("/api/admin/logs/facets", headers=ah).json()["kinds"]
    assert "admin" in client.get("/api/admin/logs/facets", headers=h).json()["kinds"]
