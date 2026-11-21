import pytest
from conftest import GOOD_CARD, docx_bytes, get_request, kyc_form, pay_translation, register, upload, verified_advocate
from app import db

LABELS = {"certified": "Certified Translator", "court_certified": "Court Certified Translator", "advocate_translator": "Advocate Translator"}


def reg(client, email, role="customer", **extra):
    body = {"name": "Test Person", "email": email, "password": "password1", "role": role, **extra}
    return client.post("/api/auth/register", json=body)


@pytest.mark.parametrize("email", ["first.last+tag@sub.example.co.in", "UPPER.Case@Example.COM", "a_b-c@example.org", "user123@gmail.com", "x@y.io"])
def test_any_valid_email_can_register(client, email):
    r = reg(client, f"{__import__('uuid').uuid4().hex[:5]}.{email}")
    assert r.status_code == 201, r.text
    assert r.json()["user"]["email"] == r.json()["user"]["email"].lower()       # stored case-insensitively


@pytest.mark.parametrize("email", ["plainaddress", "a@b", "a@@b.com", "a b@c.com", "@x.com", "x@.com", "x@com.", "", "x" * 300 + "@example.com"])
def test_invalid_emails_are_rejected_with_a_friendly_message(client, email):
    r = reg(client, email)
    assert r.status_code == 422 and "valid email address" in r.json()["detail"], (email, r.text)


def test_short_password_message_and_duplicate_email(client):
    r = client.post("/api/auth/register", json={"name": "A", "email": "short@example.com", "password": "123", "role": "customer"})
    assert r.status_code == 422 and "at least 8 characters" in r.json()["detail"]
    assert reg(client, "dupe@example.com").status_code == 201
    r = reg(client, "DUPE@example.com"); assert r.status_code == 409 and "already exists" in r.json()["detail"]


def test_three_professional_types(client):
    assert reg(client, "noprov@example.com", role="advocate").status_code == 422                       # a type must be chosen
    assert reg(client, "badprov@example.com", role="advocate", provider_type="wizard").status_code == 422
    for kind, label in LABELS.items():
        r = reg(client, f"{kind}-u@example.com", role="advocate", provider_type=kind)
        assert r.status_code == 201 and r.json()["user"]["provider_type"] == kind and r.json()["user"]["kyc_status"] == "not_submitted"
        ok = client.post("/api/auth/login", json={"email": f"{kind}-u@example.com", "password": "password1", "role": "advocate", "provider_type": kind})
        assert ok.status_code == 200
        for other in LABELS:                                                                          # the wrong sign-in is refused, naming the right one
            if other != kind:
                r = client.post("/api/auth/login", json={"email": f"{kind}-u@example.com", "password": "password1", "role": "advocate", "provider_type": other})
                assert r.status_code == 403 and label in r.json()["detail"]
    r = client.post("/api/auth/login", json={"email": "dupe@example.com", "password": "password1", "role": "advocate", "provider_type": "certified"})
    assert r.status_code == 403 and "customer" in r.json()["detail"]


def test_accounts_created_before_the_change_are_advocate_translators(client):
    H, u = register(client, "advocate")
    db.users.update_one({"email": u["email"]}, {"$unset": {"provider_type": ""}})
    assert client.get("/api/auth/me", headers=H).json()["user"]["provider_type"] == "advocate_translator"
    assert client.get("/api/advocate/kyc/options", headers=H).json()["provider_type"] == "advocate_translator"


def test_kyc_asks_each_type_for_its_own_credentials(client):
    for kind in LABELS:
        H, _ = register(client, "advocate", "Rahul Sharma", kind)
        o = client.get("/api/advocate/kyc/options", headers=H).json()
        assert o["provider_type"] == kind and o["body_options"] and o["doc_label"] and o["number_label"]
        form, files = kyc_form(provider_type=kind, credential_no="1")                                  # too short for every type
        assert client.post("/api/advocate/kyc", headers=H, data=form, files=files).status_code == 422
        form, files = kyc_form(provider_type=kind, credential_body="Not a real body")
        assert client.post("/api/advocate/kyc", headers=H, data=form, files=files).status_code == 422
        form, files = kyc_form(provider_type=kind)
        r = client.post("/api/advocate/kyc", headers=H, data=form, files=files)
        assert r.status_code == 200 and r.json()["status"] == "verified" and r.json()["kyc"]["credential_no"] == form["credential_no"].upper()
    cert_o = client.get("/api/advocate/kyc/options", headers=register(client, "advocate", provider_type="certified")[0]).json()
    adv_o = client.get("/api/advocate/kyc/options", headers=register(client, "advocate", provider_type="advocate_translator")[0]).json()
    assert "Bar Council" in adv_o["body_options"][0] and "Bar Council" not in cert_o["body_options"][0]


def test_legal_tools_belong_to_advocate_translators_only(client):
    C, _ = verified_advocate(client, provider_type="certified")
    for path in ("/api/advocate/cases", "/api/advocate/leads", "/api/advocate/drafts"):
        r = client.get(path, headers=C); assert r.status_code == 403 and "Advocate Translator" in r.json()["detail"], path
    assert client.get("/api/advocate/jobs", headers=C).status_code == 200 and client.get("/api/advocate/earnings", headers=C).status_code == 200
    A, _ = verified_advocate(client, provider_type="advocate_translator")
    for path in ("/api/advocate/cases", "/api/advocate/leads", "/api/advocate/drafts"):
        assert client.get(path, headers=A).status_code == 200, path


def test_each_type_only_sees_and_takes_its_own_jobs(client, fake_ai):
    cust, _ = register(client, "customer")
    rid = upload(client, cust).json()["request"]["id"]; get_request(client, cust, rid); pay_translation(client, cust, rid)
    for kind in ("certified", "court_certified", "advocate_translator"):
        assert client.post("/api/customer/payments/checkout", headers=cust, json={"kind": "certification", "request_id": rid, "certification_type": kind, **GOOD_CARD}).status_code == 200
    cert, _ = verified_advocate(client, provider_type="certified")
    court, _ = verified_advocate(client, provider_type="court_certified")
    adv, _ = verified_advocate(client, provider_type="advocate_translator")

    def open_types(H, extra=""):
        j = client.get("/api/advocate/jobs" + extra, headers=H).json(); return {x["type"] for x in j["jobs"]}, j["eligible"]
    assert open_types(cert)[0] == {"certified"} and open_types(cert)[1] == ["certified"]
    assert open_types(court)[0] == {"court_certified"}
    assert open_types(adv)[0] == {"certified", "court_certified", "advocate_translator"}
    assert client.get("/api/advocate/jobs?type=court_certified", headers=cert).status_code == 403   # filter outside your type
    assert open_types(adv, "?type=advocate_translator")[0] == {"advocate_translator"}

    jobs = {j["type"]: j["id"] for j in client.get("/api/advocate/jobs", headers=adv).json()["jobs"]}
    assert client.post(f"/api/advocate/jobs/{jobs['court_certified']}/accept", headers=cert).status_code == 409   # not a job type it may take
    assert client.post(f"/api/advocate/jobs/{jobs['advocate_translator']}/accept", headers=court).status_code == 409
    assert client.post(f"/api/advocate/jobs/{jobs['certified']}/accept", headers=cert).status_code == 200
    assert client.post(f"/api/advocate/jobs/{jobs['court_certified']}/accept", headers=adv).status_code == 200      # advocates can take any
