import io, itertools, json, os, re, sys, tempfile, uuid

os.environ["DATA_DIR"] = tempfile.mkdtemp()
os.environ["ADMIN_KEY"] = "test-admin-key"
os.environ["EMAIL_VERIFICATION"] = "false"  # most tests just want an account; test_signup_verification.py switches it on
os.environ.pop("GEMINI_API_KEY", None)
os.environ.pop("GEMINI_API_KEY_2", None)
import mongomock, pymongo

pymongo.MongoClient = mongomock.MongoClient  # in-memory MongoDB stand-in
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import pytest
from docx import Document
from fastapi.testclient import TestClient

import app.services.translate as T
from app.main import app

DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
_seq = itertools.count(1)


@pytest.fixture(scope="session")
def client():
    with TestClient(app) as c:
        yield c


def fake_generate(system, contents, cfg):
    items = json.loads(contents[0]["parts"][0]["text"])

    def tr(seg):
        if re.search(r"<\d+>", seg):
            return re.sub(r"<(\d+)>(.*?)</\1>", lambda m: f"<{m.group(1)}>TR {m.group(2)}</{m.group(1)}>", seg, flags=re.S)
        return "TR " + seg

    return json.dumps({"source_language": "English", "translations": [tr(i) for i in items], "confidence": 88, "issues": []})


@pytest.fixture
def fake_ai(monkeypatch):
    monkeypatch.setattr(T, "generate", fake_generate)


def register(client, role, name=None, provider_type="advocate_translator"):
    n = next(_seq)
    body = {"name": name or f"{role.title()} {n}", "email": f"{role}{n}-{uuid.uuid4().hex[:6]}@x.com", "password": "password1", "role": role}
    if role == "advocate":
        body["provider_type"] = provider_type
    r = client.post("/api/auth/register", json=body)
    assert r.status_code == 201, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}, r.json()["user"]


def docx_bytes(paragraphs=3):
    d = Document()
    for i in range(paragraphs):
        d.add_paragraph(f"Clause {i}: the party shall comply with all obligations in 2026.")
    b = io.BytesIO(); d.save(b); return b.getvalue()


def upload(client, H, data=None, name="a.docx", mime=DOCX, target="French"):
    r = client.post("/api/customer/requests", headers=H, data={"target_language": target},
                    files={"document": (name, io.BytesIO(data if data is not None else docx_bytes()), mime)})
    return r


def get_request(client, H, request_id):
    rows = client.get("/api/customer/requests", headers=H).json()["requests"]
    return next(r for r in rows if r["id"] == request_id)


GOOD_CARD = dict(method="card", card_number="4242 4242 4242 4242", expiry="12/40", cvc="123", holder="Test User")


def pay_translation(client, H, request_id):
    return client.post("/api/customer/payments/checkout", headers=H, json={"kind": "translation", "request_id": request_id, **GOOD_CARD})


CREDENTIALS = {  # a valid body + number for each of the three user types
    "advocate_translator": ("Bar Council of Delhi", lambda n: f"D/{1000 + n}/2015"),
    "court_certified": ("High Court empanelment", lambda n: f"HC-DEL-2019-{1000 + n}"),
    "certified": ("American Translators Association (ATA)", lambda n: f"ATA-{100000 + n}"),
}


def kyc_form(n=None, provider_type="advocate_translator", **over):
    n = n or next(_seq)
    body, number = CREDENTIALS[provider_type]
    form = {"full_name": "Rahul Sharma", "credential_body": body, "credential_no": number(n),
            "phone": "9876543210", "city": "Delhi", "id_type": "pan", "id_number": f"ABCP{chr(65 + n % 26)}{1000 + n:04d}E"}
    form.update(over)
    files = {"id_document": ("id.pdf", io.BytesIO(b"%PDF-1.4 fake id"), "application/pdf"),
             "credential_document": ("cred.png", io.BytesIO(b"\x89PNG\r\n\x1a\n fake"), "image/png")}
    return form, files


def verified_advocate(client, name="Rahul Sharma", provider_type="advocate_translator"):
    H, user = register(client, "advocate", name, provider_type)
    form, files = kyc_form(provider_type=provider_type)
    r = client.post("/api/advocate/kyc", headers=H, data=form, files=files)
    assert r.status_code == 200 and r.json()["status"] == "verified", r.text
    return H, user


@pytest.fixture(autouse=True)
def _clean_admin_accounts():
    """Admin accounts / audit trail live in the shared in-memory DB — start every test without any."""
    import app.db as d
    d.admins.delete_many({}); d.admin_audit.delete_many({})
    yield


@pytest.fixture(autouse=True)
def _legacy_job_board(request, monkeypatch):
    """Tests written for the self-service job board run with automatic allocation OFF (the original behaviour, still supported via
    ALLOC_AUTO=false). tests/test_allocation.py opts in to the allocation engine with @pytest.mark.alloc."""
    from app.config import settings
    monkeypatch.setattr(settings, "alloc_auto", request.node.get_closest_marker("alloc") is not None)
    yield


def pytest_configure(config):
    config.addinivalue_line("markers", "alloc: run with the automatic translator allocation engine switched on")
