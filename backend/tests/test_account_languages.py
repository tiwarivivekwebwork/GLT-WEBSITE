"""Profile + completion checklist, password change, language suggestions (popular from real usage, per-user recents), country at sign-up."""
import io
from conftest import DOCX, register
from app import db as database
from app.routers import languages
import app.services.translate as T
from conftest import fake_generate
from docx import Document


def upload(client, H, target, source="Auto-detect"):
    d = Document(); d.add_paragraph("The tenant shall pay the rent on the first day of every month."); b = io.BytesIO(); d.save(b)
    return client.post("/api/customer/requests", headers=H, data={"target_language": target, "source_language": source}, files={"document": ("a.docx", io.BytesIO(b.getvalue()), DOCX)})


def seed(user_id, target, n, source="English"):
    now = database.now()
    database.translation_requests.insert_many([{"client_id": user_id, "target_language": target, "source_language": source, "created_at": now, "status": "completed"} for _ in range(n)])


# ---------- profile ----------
def test_profile_and_completion_for_a_customer(client):
    C, user = register(client, "customer")
    p = client.get("/api/account/profile", headers=C).json()
    assert p["email"] == user["email"] and p["role"] == "customer" and p["completion"]["percent"] == 33
    assert [s["id"] for s in p["completion"]["steps"]] == ["account", "translate", "pay"]
    assert client.patch("/api/account/profile", headers=C, json={"name": "  Jane   Q  Public "}).json()["name"] == "Jane Q Public"
    assert client.patch("/api/account/profile", headers=C, json={"name": "   "}).status_code == 422
    assert client.patch("/api/account/profile", headers=C, json={"country": "GB"}).status_code == 422       # customers have no country
    assert client.get("/api/account/profile").status_code == 401


def test_professional_profile_country_and_kyc_steps(client):
    H, user = register(client, "advocate", provider_type="certified")
    p = client.get("/api/account/profile", headers=H).json()
    assert p["provider_type"] == "certified" and p["country"] == "" and any(c["code"] == "GB" for c in p["countries"])
    assert {s["id"] for s in p["completion"]["steps"]} == {"account", "country", "kyc", "verified"}
    r = client.patch("/api/account/profile", headers=H, json={"country": "gb"})
    assert r.json()["country"] == "GB" and r.json()["country_name"] == "United Kingdom"
    assert client.patch("/api/account/profile", headers=H, json={"country": "ZZ"}).status_code == 422
    assert next(s for s in client.get("/api/account/profile", headers=H).json()["completion"]["steps"] if s["id"] == "country")["done"]
    assert client.get("/api/advocate/kyc/options", headers=H).json()["country"] == "GB"                   # KYC opens on the chosen country


def test_country_can_be_chosen_at_sign_up(client):
    r = client.post("/api/auth/register", json={"name": "Foreign Pro", "email": "fp1@example.com", "password": "password1", "role": "advocate", "provider_type": "certified", "country": "AE"})
    assert r.status_code == 201 and r.json()["user"]["country"] == "AE"
    bad = client.post("/api/auth/register", json={"name": "Foreign Pro", "email": "fp2@example.com", "password": "password1", "role": "advocate", "provider_type": "certified", "country": "ZZ"})
    assert bad.status_code == 422
    plain = client.post("/api/auth/register", json={"name": "Plain Pro", "email": "fp3@example.com", "password": "password1", "role": "advocate", "provider_type": "certified"})
    assert plain.status_code == 201 and "country" not in plain.json()["user"]                              # optional: old behaviour unchanged


# ---------- change password ----------
def test_change_password_signs_out_other_devices_only(client):
    C, user = register(client, "customer")
    other = client.post("/api/auth/login", json={"email": user["email"], "password": "password1", "role": "customer"}).json()["token"]
    assert client.post("/api/account/password", headers=C, json={"current_password": "nope-nope", "new_password": "fresh-pass-99"}).status_code == 400
    assert client.post("/api/account/password", headers=C, json={"current_password": "password1", "new_password": "short"}).status_code == 422
    assert client.post("/api/account/password", headers=C, json={"current_password": "password1", "new_password": "password1"}).status_code == 422
    r = client.post("/api/account/password", headers=C, json={"current_password": "password1", "new_password": "fresh-pass-99"})
    assert r.status_code == 200
    assert client.get("/api/auth/me", headers=C).status_code == 401                                        # old token
    assert client.get("/api/auth/me", headers={"Authorization": f"Bearer {other}"}).status_code == 401     # other device
    assert client.get("/api/auth/me", headers={"Authorization": f"Bearer {r.json()['token']}"}).status_code == 200
    assert client.post("/api/auth/login", json={"email": user["email"], "password": "fresh-pass-99", "role": "customer"}).status_code == 200


# ---------- languages ----------
def test_languages_use_defaults_until_there_is_real_usage(client):
    database.translation_requests.delete_many({}); languages.reset_cache()
    s = client.get("/api/languages/suggestions").json()
    assert s["basis"] == "default" and s["popular_target"] == [] and s["recent_target"] == []


def test_popular_languages_come_from_the_database(client):
    database.translation_requests.delete_many({}); languages.reset_cache()
    C, user = register(client, "customer"); uid = database.oid(user["id"])
    seed(uid, "Spanish", 12); seed(uid, "German", 7); seed(uid, "Tamil", 3); seed(uid, "French", 1)
    seed(uid, "Hindi", 2, source="Auto-detect")
    s = client.get("/api/languages/suggestions").json()
    assert s["basis"] == "usage" and s["popular_target"][:4] == ["Spanish", "German", "Tamil", "Hindi"]
    assert s["popular_source"] == ["English"] and "Auto-detect" not in s["popular_source"]
    assert "count" not in str(s) and s["recent_target"] == []                                             # visitors: names only, no personal history


def test_recent_languages_are_per_user_and_newest_first(client):
    database.translation_requests.delete_many({}); languages.reset_cache()
    A, a = register(client, "customer"); B, b = register(client, "customer")
    base = database.now()
    for i, lang in enumerate(["French", "German", "French", "Italian"]):      # oldest → newest
        database.translation_requests.insert_one({"client_id": database.oid(a["id"]), "target_language": lang, "source_language": "English", "created_at": base.replace(microsecond=i * 1000)})
    seed(database.oid(b["id"]), "Japanese", 1)
    sa = client.get("/api/languages/suggestions", headers=A).json()
    assert sa["recent_target"] == ["Italian", "French", "German"] and sa["recent_source"] == ["English"]
    assert client.get("/api/languages/suggestions", headers=B).json()["recent_target"] == ["Japanese"]    # never someone else's
    assert client.get("/api/languages/suggestions", headers={"Authorization": "Bearer junk"}).status_code == 200   # bad token = visitor


def test_a_real_upload_shows_up_in_recents(client, monkeypatch):
    monkeypatch.setattr(T, "generate", fake_generate)
    database.translation_requests.delete_many({}); languages.reset_cache()
    C, _ = register(client, "customer")
    assert upload(client, C, "Portuguese").status_code == 201
    assert client.get("/api/languages/suggestions", headers=C).json()["recent_target"] == ["Portuguese"]


def test_public_country_list_for_the_sign_up_form(client):
    r = client.get("/api/account/countries")
    assert r.status_code == 200 and {"code": "IN", "name": "India"} in r.json()["countries"] and r.json()["countries"][-1]["code"] == "XX"
