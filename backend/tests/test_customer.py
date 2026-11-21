import io
from conftest import GOOD_CARD, docx_bytes, get_request, pay_translation, register, upload
from app.config import settings


def test_roles_and_isolation(client):
    C, cu = register(client, "customer"); A, au = register(client, "advocate")
    assert cu["role"] == "customer" and "password_hash" not in cu and au["kyc_status"] == "not_submitted" and au["tokens"] == 5
    assert client.get("/api/customer/requests", headers=A).status_code == 403
    assert client.get("/api/advocate/earnings", headers=C).status_code == 403
    assert client.get("/api/customer/requests").status_code == 401
    r = client.post("/api/auth/login", json={"email": cu["email"], "password": "password1", "role": "advocate"}); assert r.status_code == 403
    assert client.post("/api/auth/login", json={"email": cu["email"], "password": "nope", "role": "customer"}).status_code == 401
    assert client.post("/api/auth/register", json={"name": "x", "email": cu["email"].upper(), "password": "password1", "role": "customer"}).status_code == 409


def test_translate_pay_download(client, fake_ai):
    C, _ = register(client, "customer")
    r = upload(client, C, target="Hindi"); assert r.status_code == 201
    req = r.json()["request"]; assert req["status"] == "processing"       # returns at once; the work runs in the background
    done = get_request(client, C, req["id"])
    assert done["status"] == "completed" and done["progress"] == 100 and done["pages"] == 1 and done["price"] == 39  # short plain text → "simple" → 20% cheaper than the ₹49 standard rate
    q = done["quality"]; assert 0 < q["score"] <= 97 and q["label"] in ("High", "Good", "Fair", "Low") and q["disclaimer"]
    assert {c["key"] for c in q["checks"]} >= {"completeness", "numbers", "model"}
    assert "translated_text" not in done and "stored_filename" not in done
    assert client.get(f"/api/customer/requests/{req['id']}/text", headers=C).json()["text"].startswith("TR Clause 0")

    # download is locked until paid; the original file is always free
    assert client.get(f"/api/customer/requests/{req['id']}/translation", headers=C).status_code == 402
    assert client.get(f"/api/customer/requests/{req['id']}/file", headers=C).status_code == 200
    bad = client.post("/api/customer/payments/checkout", headers=C, json={"kind": "translation", "request_id": req["id"], **{**GOOD_CARD, "card_number": "4000000000000002"}})
    assert bad.status_code == 402 and "declined" in bad.json()["detail"]
    assert client.get(f"/api/customer/requests/{req['id']}/translation", headers=C).status_code == 402
    ok = pay_translation(client, C, req["id"]); assert ok.status_code == 200
    pay = ok.json()["payment"]; assert pay["amount"] == 39 and pay["method"] == "Visa •••• 4242" and pay["status"] == "succeeded"
    assert "4242 4242" not in str(pay) and "cvc" not in str(pay).lower()
    assert pay_translation(client, C, req["id"]).status_code == 409           # no double charge
    dl = client.get(f"/api/customer/requests/{req['id']}/translation", headers=C)
    assert dl.status_code == 200 and dl.content[:2] == b"PK"

    hist = client.get("/api/customer/payments", headers=C).json()
    assert hist["total_spent"] == 39 and [p["status"] for p in hist["payments"]] == ["succeeded", "failed"]  # failed attempts are logged too
    s = client.get("/api/customer/summary", headers=C).json()
    assert s["documents"] == 1 and s["completed"] == 1 and s["total_spent"] == 39 and s["avg_accuracy"] == q["score"]


def test_payment_validation_and_upi(client, fake_ai):
    C, _ = register(client, "customer")
    rid = upload(client, C).json()["request"]["id"]; get_request(client, C, rid)
    def pay(**o): return client.post("/api/customer/payments/checkout", headers=C, json={"kind": "translation", "request_id": rid, **{**GOOD_CARD, **o}})
    assert pay(card_number="1234 5678 9012 3456").status_code == 402          # fails Luhn
    assert pay(expiry="01/20").status_code == 402 and pay(cvc="12").status_code == 402
    assert pay(card_number="4000000000009995").json()["detail"].startswith("Your card has insufficient")
    assert pay(method="upi", upi_id="fail@upi").status_code == 402 and pay(method="upi", upi_id="nonsense").status_code == 402
    assert pay(method="upi", upi_id="rahul@okbank").status_code == 200


def test_upload_edge_cases(client, fake_ai, monkeypatch):
    C, _ = register(client, "customer")
    assert upload(client, C, b"MZ not a pdf", "report.pdf", "application/pdf").status_code == 400      # renamed exe
    assert upload(client, C, b"", "e.txt", "text/plain").status_code == 400                            # empty
    assert upload(client, C, b"x", "a.zip", "application/zip").status_code == 400                      # unsupported
    r = upload(client, C, b"\x89PNG\r\n\x1a\n...", "scan.png", "image/png")                            # images: clear failure, not a crash
    assert get_request(client, C, r.json()["request"]["id"])["status"] == "failed"
    r = upload(client, C, docx_bytes(), "noMime.docx", "application/octet-stream")                      # browser sent no useful type
    assert get_request(client, C, r.json()["request"]["id"])["status"] == "completed"
    monkeypatch.setattr(settings, "max_upload_bytes", 500)                                              # size limit is enforced while streaming
    assert upload(client, C, b"a" * 5000, "big.txt", "text/plain").status_code == 413
    assert upload(client, C, b"Hello there friend", "ok.txt", "text/plain").status_code == 201
    assert settings.max_upload_bytes == 500 and not any(f.name.startswith("tmp") for f in (settings.upload_dir).glob("*/*big*"))


def test_not_configured_and_free_mode(client, monkeypatch):
    C, _ = register(client, "customer")                                                                 # no fake_ai, no key
    r = upload(client, C, b"Some text to translate.", "a.txt", "text/plain")
    row = get_request(client, C, r.json()["request"]["id"])
    assert row["status"] == "not_configured" and "GEMINI_API_KEY" in row["translation_error"]
