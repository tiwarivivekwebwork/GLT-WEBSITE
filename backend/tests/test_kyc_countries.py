"""Country-specific ID verification for international professionals."""
from conftest import kyc_form, register
from app.services import countries, kyc as kyc_rules


def post(client, H, form, files):
    return client.post("/api/advocate/kyc", headers=H, data=form, files=files)


def emirates(body14="19901234567"):  # 784 + 11 digits + Luhn check digit
    base = "784" + body14
    for d in range(10):
        if countries._luhn(base + str(d)):
            return base + str(d)


_n = iter(range(100000, 999999))


def intl(country, **over):
    base = {"full_name": "Rahul Sharma", "credential_body": "American Translators Association (ATA)", "credential_no": f"ATA-{next(_n)}"}
    base.update(over)
    form, files = kyc_form(provider_type="certified", **base)
    form["country"] = country
    return form, files


def test_catalogue_and_options_per_country(client):
    H, _ = register(client, "advocate", provider_type="advocate_translator")
    india = client.get("/api/advocate/kyc/options", headers=H).json()           # default stays India
    assert india["country"] == "IN" and india["id_types"][:2] == ["pan", "aadhaar"] and "Bar Council of Delhi" in india["body_options"]
    assert {c["code"] for c in india["countries"]} >= {"IN", "US", "GB", "AE", "SG", "XX"} and india["countries"][-1]["code"] == "XX"
    uk = client.get("/api/advocate/kyc/options?country=gb", headers=H).json()
    assert uk["country"] == "GB" and uk["id_types"] == ["passport", "driving_licence", "other_id"] and "Law Society of Scotland" in uk["body_options"]
    assert "Bar Council of Delhi" not in uk["body_options"] and uk["body_options"][-1] == countries.OTHER_BAR
    assert client.get("/api/advocate/kyc/options?country=zz", headers=H).status_code == 422


def test_id_formats_and_checksums():
    assert countries.find_id("SG", "nric").check("S1234567D") and not countries.find_id("SG", "nric").check("S1234567A")
    assert countries.find_id("AE", "emirates_id").check(emirates()) and not countries.find_id("AE", "emirates_id").check("784199012345671")
    assert countries.find_id("GB", "passport").check("123456789") and not countries.find_id("GB", "passport").check("12345678")
    assert countries.find_id("CA", "passport").check("AB123456") and not countries.find_id("CA", "passport").check("A1234567")
    assert countries.find_id("IN", "passport").check("A1234567")
    assert countries.find_id("US", "pan") is None                                   # PAN is not a US document


def test_phone_numbers_per_country():
    n = countries.normalize_phone
    assert n("IN", "+91 98765 43210") == "9876543210" and n("IN", "12345") is None                  # India keeps its 10-digit form
    assert n("US", "(415) 555-0132") == "+14155550132" and n("US", "+1 415 555 0132") == "+14155550132" and n("US", "+44 415 555 0132") is None
    assert n("GB", "07700 900123") == "+447700900123" and n("GB", "+44 7700 900123") == "+447700900123"
    assert n("AE", "050 123 4567") == "+971501234567" and n("SG", "8123 4567") == "+6581234567"
    assert n("XX", "+33 6 12 34 56 78") == "+33612345678" and n("XX", "0612345678") is None         # unknown country: needs the + code
    assert n("US", "abc") is None


def test_international_advocate_verified_with_passport(client):
    H, _ = register(client, "advocate", "Rahul Sharma", provider_type="certified")
    form, files = intl("GB", phone="07700 900123", id_type="passport", id_number="123456789", city="London")
    r = post(client, H, form, files)
    assert r.status_code == 200, r.text
    k = r.json()["kyc"]
    assert r.json()["status"] == "verified" and k["country"] == "GB" and k["country_name"] == "United Kingdom"
    assert k["id_type"] == "passport" and k["id_label"] == "Passport" and k["id_masked"] == "XXXXX6789" and k["phone"] == "+447700900123"
    assert "123456789" not in str(k) and "id_hash" not in k


def test_country_specific_errors(client):
    H, _ = register(client, "advocate", "Rahul Sharma", provider_type="certified")
    cases = [
        (dict(phone="12345", id_type="passport", id_number="123456780", city="London"), "GB", "mobile number for United Kingdom"),
        (dict(phone="07700 900123", id_type="passport", id_number="12345", city="London"), "GB", "Passport number isn't valid for United Kingdom"),
        (dict(phone="07700 900123", id_type="pan", id_number="ABCPD1234E", city="London"), "GB", "Choose Passport, Driving licence or Other official ID"),
        (dict(phone="+971 50 123 4567", id_type="emirates_id", id_number="784199012345671", city="Dubai"), "AE", "Emirates ID isn't valid for United Arab Emirates"),
    ]
    for over, country, msg in cases:
        form, files = intl(country, **over)
        r = post(client, H, form, files)
        assert r.status_code == 422 and msg in r.json()["detail"], (country, r.text)
    form, files = intl("ZZ", phone="+1 415 555 0132", id_type="passport", id_number="123456789", city="X")
    assert post(client, H, form, files).status_code == 422
    assert client.get("/api/advocate/kyc", headers=H).json()["status"] == "not_submitted"           # nothing stored from the failures


def test_non_latin_and_accented_names_are_accepted(client):
    H, _ = register(client, "advocate", "Zoë Müller", provider_type="certified")
    form, files = intl("DE", full_name="Zoë Müller", phone="0151 2345 6789", id_type="national_id", id_number="L01X00T48", city="Berlin")
    r = post(client, H, form, files)
    assert r.status_code == 200 and r.json()["kyc"]["full_name"] == "Zoë Müller" and r.json()["status"] == "verified"


def test_same_id_cannot_be_used_twice_but_other_countries_do_not_collide(client):
    H1, _ = register(client, "advocate", "Rahul Sharma", provider_type="certified")
    H2, _ = register(client, "advocate", "Rahul Sharma", provider_type="certified")
    f1, fl1 = intl("US", phone="415 555 0132", id_type="passport", id_number="987654321", city="SF")
    assert post(client, H1, f1, fl1).status_code == 200
    f2, fl2 = intl("US", phone="415 555 0133", id_type="passport", id_number="987654321", city="SF", credential_no="ATA-777777")
    assert post(client, H2, f2, fl2).status_code == 409
    assert kyc_rules.id_fingerprint("passport", "123456789", "US") != kyc_rules.id_fingerprint("passport", "123456789", "GB")
    assert kyc_rules.id_fingerprint("pan", "ABCPD1234E") == kyc_rules.id_fingerprint("pan", "ABCPD1234E", "IN")   # legacy form unchanged


def test_international_advocate_translator_uses_generic_bar_number(client):
    H, _ = register(client, "advocate", "Rahul Sharma", provider_type="advocate_translator")
    form, files = kyc_form(provider_type="advocate_translator", credential_body="Law Society of Singapore", credential_no="SG 20 19 1234",
                           phone="8123 4567", city="Singapore", id_type="nric", id_number="S1234567D")
    form["country"] = "SG"
    r = post(client, H, form, files)
    assert r.status_code == 200, r.text
    assert r.json()["kyc"]["credential_no"] == "SG 20 19 1234" and r.json()["kyc"]["country"] == "SG"


def test_old_records_without_a_country_read_as_india(client):
    from app import db as database
    from app.routers.kyc import public_kyc
    H, u = register(client, "advocate", "Rahul Sharma", provider_type="advocate_translator")
    form, files = kyc_form(); assert post(client, H, form, files).status_code == 200
    database.kyc.update_one({"user_id": database.oid(u["id"])}, {"$unset": {"country": ""}})
    out = public_kyc(database.kyc.find_one({"user_id": database.oid(u["id"])}))
    assert out["country"] == "IN" and out["country_name"] == "India" and out["id_label"] == "PAN card"


def test_more_countries_and_other_official_id():
    assert len([c for c in countries.catalogue()]) >= 24 and countries.catalogue()[-1]["code"] == "XX"
    assert countries.find_id("ES", "dni_nie").check("12345678Z") and not countries.find_id("ES", "dni_nie").check("12345678A")
    assert countries.find_id("ES", "dni_nie").check("X1234567L") and not countries.find_id("ES", "dni_nie").check("X1234567A")
    assert countries.find_id("ZA", "national_id").check("8001015009087") and not countries.find_id("ZA", "national_id").check("8001015009088")
    assert countries.find_id("PK", "cnic").check("1234512345671") and countries.find_id("MY", "nric").check("900101015555")
    for code in countries.COUNTRIES:                                                       # every country accepts an "other official ID"
        assert countries.find_id(code, "other_id") is not None, code
    assert all(c["id_types"][-1]["id"] == "other_id" for c in countries.catalogue())
    assert countries.normalize_phone("NG", "0802 123 4567") == "+2348021234567" and countries.normalize_phone("FR", "06 12 34 56 78") == "+33612345678"


def test_foreign_professional_verified_with_other_official_id(client):
    H, _ = register(client, "advocate", "Rahul Sharma", provider_type="certified")
    form, files = intl("GB", phone="07700 900124", id_type="other_id", id_number="CARD-55501", city="Leeds")
    r = post(client, H, form, files)
    assert r.status_code == 200 and r.json()["kyc"]["id_label"] == "Other official ID" and r.json()["status"] == "verified"
