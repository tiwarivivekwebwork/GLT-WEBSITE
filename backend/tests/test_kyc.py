import io
from conftest import kyc_form, register
from app.config import settings
from app.services.kyc import verhoeff_check_digit, verhoeff_valid


def post(client, H, form, files):
    return client.post("/api/advocate/kyc", headers=H, data=form, files=files)


def test_validation_errors_are_specific(client):
    H, _ = register(client, "advocate", "Rahul Sharma")
    for over, word in [({"credential_no": "12345"}, "Enrolment"), ({"credential_no": "D/1234/2099"}, "Enrolment"), ({"id_number": "ABCDE1234F"}, "PAN"),
                       ({"id_type": "aadhaar", "id_number": "234123412345"}, "Aadhaar"), ({"phone": "12345"}, "mobile"),
                       ({"credential_body": "Made Up Council"}, "council"), ({"full_name": "X"}, "name")]:
        form, files = kyc_form(**over)
        r = post(client, H, form, files); assert r.status_code == 422 and word.lower() in r.json()["detail"].lower(), (over, r.text)
    form, files = kyc_form(); files["id_document"] = ("id.exe", io.BytesIO(b"MZ"), "application/octet-stream")
    assert post(client, H, form, files).status_code == 422
    form, files = kyc_form(); files["credential_document"] = ("bar.pdf", io.BytesIO(b"not a pdf"), "application/pdf")
    assert post(client, H, form, files).status_code == 422
    assert client.get("/api/advocate/kyc", headers=H).json()["status"] == "not_submitted"     # nothing stored from failed attempts


def test_aadhaar_checksum_and_auto_approval(client):
    partial = "23412341234"; good = partial + verhoeff_check_digit(partial)
    assert verhoeff_valid(good) and not verhoeff_valid(partial + "0" if good[-1] != "0" else partial + "1")
    H, u = register(client, "advocate", "Adv. Rahul Sharma")
    form, files = kyc_form(id_type="aadhaar", id_number=good)
    r = post(client, H, form, files); assert r.status_code == 200 and r.json()["status"] == "verified"
    k = r.json()["kyc"]; assert k["id_masked"].endswith(good[-4:]) and good not in str(k) and "id_hash" not in k
    assert all(c["passed"] for c in k["checks"])
    assert client.get("/api/auth/me", headers=H).json()["user"]["kyc_status"] == "verified"
    assert post(client, H, *kyc_form()).status_code == 409                                   # already verified


def test_duplicates_across_accounts(client):
    H1, _ = register(client, "advocate", "Rahul Sharma"); H2, _ = register(client, "advocate", "Rahul Sharma")
    form, files = kyc_form(); assert post(client, H1, form, files).status_code == 200
    form2, files2 = kyc_form(credential_no=form["credential_no"]); r = post(client, H2, form2, files2)
    assert r.status_code == 409 and "registration number" in r.json()["detail"].lower()
    form3, files3 = kyc_form(id_number=form["id_number"]); assert post(client, H2, form3, files3).status_code == 409


def test_manual_review_flow(client, monkeypatch):
    monkeypatch.setattr(settings, "kyc_auto_approve", False)
    H, u = register(client, "advocate", "Rahul Sharma")
    r = post(client, H, *kyc_form()); assert r.json()["status"] == "pending"
    assert client.get("/api/advocate/jobs", headers=H).status_code == 403 and "review" in client.get("/api/advocate/jobs", headers=H).json()["detail"].lower()
    assert client.get("/api/admin/kyc").status_code == 401 and client.get("/api/admin/kyc", headers={"X-Admin-Key": "wrong"}).status_code == 401
    A = {"X-Admin-Key": "test-admin-key"}
    pending = client.get("/api/admin/kyc", headers=A).json()["submissions"]
    mine = next(s for s in pending if s["user_id"] == u["id"]); assert mine["account_email"] == u["email"]
    assert client.get(f"/api/admin/kyc/{u['id']}/document/id", headers=A).status_code == 200
    assert client.post(f"/api/admin/kyc/{u['id']}/decision", headers=A, json={"decision": "rejected", "note": "Blurry scan"}).status_code == 200
    me = client.get("/api/advocate/kyc", headers=H).json(); assert me["status"] == "rejected" and me["kyc"]["reviewer_note"] == "Blurry scan"
    assert client.get("/api/advocate/jobs", headers=H).status_code == 403
    assert post(client, H, *kyc_form()).json()["status"] == "pending"                          # may re-submit after rejection
    client.post(f"/api/admin/kyc/{u['id']}/decision", headers=A, json={"decision": "verified"})
    assert client.get("/api/advocate/jobs", headers=H).status_code == 200


def test_name_mismatch_goes_to_manual_review(client):
    H, _ = register(client, "advocate", "Priya Verma")
    r = post(client, H, *kyc_form(full_name="Rahul Sharma")); assert r.json()["status"] == "pending"
    assert any(not c["passed"] and "account" in c["name"].lower() for c in r.json()["kyc"]["checks"])


def test_admin_disabled_without_key(client, monkeypatch):
    monkeypatch.setattr(settings, "admin_key", "")
    assert client.get("/api/admin/kyc", headers={"X-Admin-Key": "x"}).status_code == 503
