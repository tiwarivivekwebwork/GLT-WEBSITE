"""HTTPS enforcement, security headers, sign-in protection and the security activity log."""
import json
from fastapi.testclient import TestClient
from conftest import register
from app import db as database
from app.config import settings
from app.main import app
from app.routers import admin as admin_router


def admin(client):
    return {"Authorization": f"Bearer {client.post('/api/admin/login', json={'key': 'test-admin-key'}).json()['token']}"}


def security_events(client, **q):
    qs = "&".join(f"{k}={v}" for k, v in {"kind": "security", "limit": 200, **q}.items())
    return client.get(f"/api/admin/logs?{qs}", headers=admin(client)).json()["logs"]


def test_security_headers_on_every_response(client):
    r = client.get("/api/pricing")
    h = r.headers
    assert h["x-content-type-options"] == "nosniff" and h["x-frame-options"] == "DENY" and h["referrer-policy"] == "strict-origin-when-cross-origin"
    assert "camera=()" in h["permissions-policy"] and h["cache-control"] == "no-store"          # API data is never cached
    assert "strict-transport-security" not in h                                                  # plain http: no HSTS
    page = client.get("/")
    csp = page.headers["content-security-policy"]
    assert "default-src 'self'" in csp and "frame-ancestors 'none'" in csp and "script-src 'self'" in csp and "'unsafe-eval'" not in csp
    assert "content-security-policy" not in h                                                    # JSON API: not needed
    assert client.get("/docs").headers.get("content-security-policy") is None                    # Swagger loads a CDN script


def test_hsts_only_over_https(client, monkeypatch):
    monkeypatch.setattr(settings, "trust_proxy", True)
    r = client.get("/api/pricing", headers={"X-Forwarded-Proto": "https"})
    assert "max-age=31536000" in r.headers["strict-transport-security"]
    monkeypatch.setattr(settings, "trust_proxy", False)
    assert "strict-transport-security" not in client.get("/api/pricing", headers={"X-Forwarded-Proto": "https"}).headers   # a spoofed header is not believed


def test_force_https_redirects_and_keeps_health_check(client, monkeypatch):
    monkeypatch.setattr(settings, "force_https", True)
    r = client.get("/api/pricing?x=1", follow_redirects=False)
    assert r.status_code == 308 and r.headers["location"] == "https://testserver/api/pricing?x=1"
    assert client.get("/api/health", follow_redirects=False).status_code == 200
    monkeypatch.setattr(settings, "trust_proxy", True)                                           # behind a TLS-terminating proxy
    assert client.get("/api/pricing", headers={"X-Forwarded-Proto": "https"}, follow_redirects=False).status_code == 200


def test_https_origin_is_not_redirected(monkeypatch):
    monkeypatch.setattr(settings, "force_https", True)
    with TestClient(app, base_url="https://testserver") as c:
        assert c.get("/api/pricing", follow_redirects=False).status_code == 200


def test_failed_logins_are_logged_without_the_address_or_password(client):
    database.activity_logs.delete_many({})
    register(client, "customer")
    for _ in range(2):
        assert client.post("/api/auth/login", json={"email": "victim@example.com", "password": "Hunter2-secret", "role": "customer"}).status_code == 401
    ev = [l for l in security_events(client) if l["meta"]["event"] == "login_failed"]
    assert len(ev) == 2 and ev[0]["level"] == "warn" and ev[0]["ip"] and ev[0]["meta"]["account"] and len(ev[0]["meta"]["account"]) == 12
    blob = json.dumps(security_events(client))
    assert "victim@example.com" not in blob and "Hunter2" not in blob and "victim" not in blob


def test_login_is_blocked_after_repeated_failures(client, monkeypatch):
    database.activity_logs.delete_many({})
    C, user = register(client, "customer")
    email = user["email"]
    for _ in range(settings.login_max_failures):
        assert client.post("/api/auth/login", json={"email": email, "password": "wrong-password", "role": "customer"}).status_code == 401
    r = client.post("/api/auth/login", json={"email": email, "password": "wrong-password", "role": "customer"})
    assert r.status_code == 429 and "wait" in r.json()["detail"].lower()
    # even the correct password is refused while blocked (the point of the block)…
    assert client.post("/api/auth/login", json={"email": email, "password": "password1", "role": "customer"}).status_code == 429
    # …but other accounts are unaffected
    D, other = register(client, "customer")
    assert client.post("/api/auth/login", json={"email": other["email"], "password": "password1", "role": "customer"}).status_code in (200, 401)
    events = [l["meta"]["event"] for l in security_events(client)]
    assert "login_blocked" in events and events.count("login_failed") == settings.login_max_failures
    s = client.get("/api/admin/logs/summary", headers=admin(client)).json()["security"]
    assert s["failed_logins"] >= settings.login_max_failures and s["blocked"] >= 1


def test_successful_login_and_wrong_portal_are_recorded(client):
    database.activity_logs.delete_many({})
    C, user = register(client, "customer")
    ok = client.post("/api/auth/login", json={"email": user["email"], "password": "password1", "role": "customer"})
    assert ok.status_code == 200
    assert client.post("/api/auth/login", json={"email": user["email"], "password": "password1", "role": "advocate"}).status_code == 403
    ev = {l["meta"]["event"]: l for l in security_events(client)}
    assert ev["login_success"]["level"] == "info" and ev["login_success"]["user"] == user["id"]
    assert ev["login_wrong_portal"]["level"] == "warn"


def test_refused_requests_are_security_events(client):
    database.activity_logs.delete_many({})
    C, _ = register(client, "customer")
    assert client.get("/api/customer/requests", headers={"Authorization": "Bearer not-a-real-token"}).status_code == 401
    assert client.get("/api/advocate/jobs", headers=C).status_code == 403                      # a customer reaching for a professional's page
    ev = security_events(client)
    denied = [l for l in ev if l["meta"].get("event") == "access_denied"]
    assert {l["status"] for l in denied} >= {401, 403} and all(l["path"] and l["ms"] is not None for l in denied)


def test_admin_sign_in_and_actions_are_logged(client):
    database.activity_logs.delete_many({})
    admin_router.throttle.reset()
    assert client.post("/api/admin/login", json={"key": "wrong-key"}).status_code == 401
    A = admin(client)
    ev = [l["meta"]["event"] for l in security_events(client)]
    assert "admin_login_failed" in ev and "admin_login_ok" in ev
    s = client.get("/api/admin/logs/summary", headers=A).json()["security"]
    assert s["events"] >= 2 and s["failed_logins"] >= 1
    admin_router.throttle.reset()
