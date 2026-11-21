"""Preview-only translation, complexity pricing + token usage, urgency pricing, and the admin activity logs."""
import io, json
import pytest
from docx import Document
from fastapi.testclient import TestClient
from conftest import DOCX, GOOD_CARD, docx_bytes, fake_generate, get_request, pay_translation, register, upload, verified_advocate
import app.services.translate as T
from app import pricing, db as database
from app.routers import customer as customer_router
from app.services import complexity, preview, usage
from app.main import app

SIMPLE = "The cat sat on the mat. We went to the shop today. It was a nice day. I like my big red dog. "
LEGAL = ("WHEREAS the Lessor, hereinafter the Landlord, and the Lessee, notwithstanding anything in Clause 4.2 of this Agreement, shall "
         "indemnify and hold harmless the Lessor against all liabilities arising from any breach of the covenants in Schedule 3, and whereas "
         "the jurisdiction of the arbitral tribunal under Article 12 is governed by the statute of 1996, subject to Section 9 and without "
         "prejudice to any assignee or subrogated party in respect of any encumbrance. ")


def doc(text, repeat=20):
    d = Document()
    for i in range(repeat):
        d.add_paragraph(f"{i + 1}. {text}")
    b = io.BytesIO(); d.save(b); return b.getvalue()


def up(client, H, data, urgency=None, target="French"):
    form = {"target_language": target, **({"urgency": urgency} if urgency else {})}
    return client.post("/api/customer/requests", headers=H, data=form, files={"document": ("a.docx", io.BytesIO(data), DOCX)})


def admin(client):
    r = client.post("/api/admin/login", json={"key": "test-admin-key"})
    return {"Authorization": f"Bearer {r.json()['token']}"}


# ---------- 1. preview ----------
def test_preview_policy_unit():
    assert preview.make_preview("")["text"] == ""
    long = " ".join(f"word{i}" for i in range(2000))
    p = preview.make_preview(long)
    assert p["truncated"] and len(p["text"]) <= len(long) / 3 + 2 and 30 <= p["percent"] <= 34 and p["total_chars"] == len(long)   # one third
    tiny = preview.make_preview("This is a very short translated sentence that should not be shown whole.")
    assert tiny["truncated"] and tiny["shown_chars"] < tiny["total_chars"]
    assert preview.make_preview(long) == p                      # same sample every time: nothing more to gain by asking again


def test_customer_only_ever_gets_a_sample(client, fake_ai):
    C, _ = register(client, "customer")
    rid = up(client, C, doc(SIMPLE, 60)).json()["request"]["id"]
    assert get_request(client, C, rid)["status"] == "completed"
    r = client.get(f"/api/customer/requests/{rid}/text", headers=C).json()
    assert r["preview"] is True and r["truncated"] is True and len(r["text"]) <= r["total_chars"] / 3 + 2 and "60. " not in r["text"] and "30. " not in r["text"]    # the end of the document is not in it
    assert r["total_chars"] > 3000 and 30 <= r["percent"] <= 34 and "download" in r["notice"]
    assert client.get(f"/api/customer/requests/{rid}/text", headers=C).json() == r
    assert pay_translation(client, C, rid).status_code == 200
    again = client.get(f"/api/customer/requests/{rid}/text", headers=C).json()
    assert again["truncated"] and again["text"] == r["text"]                                                         # still a sample after paying
    row = get_request(client, C, rid)
    assert "translated_text" not in row and "usage" not in row
    out = Document(io.BytesIO(client.get(f"/api/customer/requests/{rid}/translation", headers=C).content))          # the real file is the paid download
    assert len(out.paragraphs) == 60
    other, _ = register(client, "customer")
    assert client.get(f"/api/customer/requests/{rid}/text", headers=other).status_code == 404


# ---------- 2. complexity pricing + tokens ----------
def test_complexity_levels():
    assert complexity.analyze(SIMPLE * 5)["level"] == "simple"
    legal = complexity.analyze(LEGAL * 3, "Hindi")
    assert legal["level"] == "complex" and legal["score"] >= complexity.COMPLEX_FROM and {f["key"] for f in legal["factors"]} >= {"legal", "sentences"}
    mid = complexity.analyze("This Agreement is made on 1 March 2026 between the Lessor and the Lessee. The Lessee shall pay a monthly rent of Rs. 25,000 and shall be liable "
                             "for any breach of this Agreement. Either party may terminate the Agreement by giving sixty days written notice, subject to the jurisdiction "
                             "of the courts of Delhi. The security deposit will be returned within thirty days after the Lessee vacates the premises. " * 2)
    plain = complexity.analyze("The tenant must pay the rent on the first day of every month. The landlord will repair any damage to the property within thirty days of a notice. " * 3)
    assert plain["level"] == "simple"
    assert mid["level"] == "standard"
    assert complexity.analyze("Hello")["level"] == "simple"


def test_ai_price_follows_complexity(client, fake_ai):
    C, _ = register(client, "customer")
    simple = get_request(client, C, up(client, C, doc(SIMPLE)).json()["request"]["id"])
    hard = get_request(client, C, up(client, C, doc(LEGAL)).json()["request"]["id"])
    assert simple["complexity"]["level"] == "simple" and hard["complexity"]["level"] == "complex"
    assert simple["price"] == pricing.quote("ai", simple["pages"], "simple") and hard["price"] == pricing.quote("ai", hard["pages"], "complex")
    assert simple["price"] / simple["pages"] == 39 and hard["price"] / hard["pages"] == 69 and hard["price_breakdown"]["complexity_multiplier"] == 1.4
    assert hard["complexity"]["factors"]                                            # the customer can see why
    pay = pay_translation(client, C, hard["id"]).json()["payment"]
    assert pay["amount"] == hard["price"] and pay["complexity"] == "complex"       # checkout charges the same server-side price


def test_simple_text_uses_a_leaner_prompt_and_less_effort(client, monkeypatch):
    seen = []

    def spy(system, contents, cfg):
        seen.append((len(system), cfg.get("_thinking_budget")))
        return fake_generate(system, contents, cfg)

    monkeypatch.setattr(T, "generate", spy)
    C, _ = register(client, "customer")
    s = get_request(client, C, up(client, C, doc(SIMPLE, 3)).json()["request"]["id"])
    h = get_request(client, C, up(client, C, doc(LEGAL, 3)).json()["request"]["id"])
    (simple_len, simple_think), (hard_len, hard_think) = seen[0], seen[-1]
    assert simple_len < hard_len * 0.5 and simple_think == 0 and hard_think == 1024
    assert s["tokens"] > 0 and h["tokens"] > 0
    assert usage.estimate_tokens("x" * 400) == 100


def test_real_usage_from_the_ai_is_recorded(monkeypatch):
    def fake_call_result():
        usage.record(1200, 800)
    with usage.track("complex") as u:
        fake_call_result(); fake_call_result()
    assert u.total_tokens == 4000 and u.calls == 2 and u.as_dict()["estimated"] is False
    usage.record(5, 5)                                                              # outside a scope: ignored, no error


# ---------- 4. urgency ----------
def test_urgency_pricing_rules():
    assert [pricing.per_page_price("certified", "standard", u) for u in ("normal", "urgent", "express")] == [399, 599, 798]
    assert pricing.quote("court_certified", 2, "complex", "express") == 799 * 2 * 2          # professional price ignores complexity
    assert pricing.quote("ai", 1, "simple", "urgent") == 59 and pricing.quote("ai", 1, "complex", "express") == 137
    assert pricing.quote("ai", 1, "nonsense", "nonsense") == 49                            # unknown values fall back to the standard rate
    assert pricing.delivery_label("certified", "urgent") == "Within 24 hours" and pricing.delivery_label("advocate_translator") == "Within 5 days"
    cat = pricing.catalogue()
    assert [u["id"] for u in cat["urgency"]] == ["normal", "urgent", "express"] and cat["delivery"]["court_certified"]["express"] == "Within 12 hours"


def test_urgent_ai_translation_and_validation(client, fake_ai):
    C, _ = register(client, "customer")
    assert up(client, C, doc(SIMPLE), urgency="warp").status_code == 400
    row = get_request(client, C, up(client, C, doc(SIMPLE), urgency="urgent").json()["request"]["id"])
    assert row["urgency"] == "urgent" and row["price"] == pricing.quote("ai", row["pages"], "simple", "urgent")
    assert get_request(client, C, up(client, C, doc(SIMPLE)).json()["request"]["id"])["urgency"] == "normal"


def test_certification_urgency_end_to_end(client, fake_ai):
    C, _ = register(client, "customer")
    rid = up(client, C, docx_bytes()).json()["request"]["id"]
    row = get_request(client, C, rid)
    assert row["quotes"]["court_certified"]["express"]["total"] == 799 * 2 * row["pages"] and row["quotes"]["certified"]["normal"]["delivery"] == "Within 3 days"
    assert client.post("/api/customer/payments/checkout", headers=C, json={"kind": "certification", "request_id": rid, "certification_type": "certified", "urgency": "turbo", **GOOD_CARD}).status_code == 422
    r = client.post("/api/customer/payments/checkout", headers=C, json={"kind": "certification", "request_id": rid, "certification_type": "court_certified", "urgency": "express", **GOOD_CARD})
    assert r.status_code == 200 and r.json()["payment"]["amount"] == 1598 and r.json()["payment"]["urgency"] == "express"
    assert client.post("/api/customer/payments/checkout", headers=C, json={"kind": "certification", "request_id": rid, "certification_type": "certified", **GOOD_CARD}).status_code == 200
    cert = next(c for c in client.get("/api/customer/certifications", headers=C).json()["certifications"] if c["type"] == "court_certified")
    assert cert["urgency"] == "express" and cert["delivery_hours"] == 12 and cert["due_at"]
    A, _ = verified_advocate(client)
    jobs = client.get("/api/advocate/jobs", headers=A).json()["jobs"]
    mine = [j for j in jobs if j["type"] in ("court_certified", "certified")]
    assert mine[0]["urgency"] == "express" and mine[0]["payout"] == pricing.advocate_payout(1598)     # most urgent first, paid on the higher price
    assert {j["urgency"] for j in mine} >= {"express", "normal"}


# ---------- 3. logs ----------
def test_logs_need_the_admin_session(client):
    C, _ = register(client, "customer")
    assert client.get("/api/admin/logs").status_code == 401
    assert client.get("/api/admin/logs", headers=C).status_code == 401
    assert client.get("/api/admin/logs/summary", headers=C).status_code == 401


def test_logs_record_requests_translations_payments_without_secrets(client, fake_ai):
    C, user = register(client, "customer")
    rid = up(client, C, doc(SIMPLE)).json()["request"]["id"]; row = get_request(client, C, rid)
    pay_translation(client, C, rid)
    client.post("/api/auth/login", json={"email": "nobody@x.com", "password": "SuperSecret99", "role": "customer"})
    A = admin(client)
    tr = client.get("/api/admin/logs?kind=translation", headers=A).json()["logs"]
    top = next(l for l in tr if l["meta"].get("request_id") == rid)
    assert top["user"] == user["id"] and top["meta"]["complexity"] == "simple" and top["meta"]["total_tokens"] > 0 and top["meta"]["pages"] >= 1
    assert any(l["kind"] == "payment" and l["meta"]["amount"] == row["price"] for l in client.get("/api/admin/logs?kind=payment", headers=A).json()["logs"])
    reqs = client.get("/api/admin/logs?kind=request&q=requests", headers=A).json()["logs"]
    assert any(l["path"] == "/api/customer/requests/{request_id}/translation" or l["path"] == "/api/customer/requests" for l in reqs)
    assert all("?" not in (l["path"] or "") for l in reqs) and all(l["ms"] is not None for l in reqs)
    bad = client.get("/api/admin/logs?kind=auth&level=warn", headers=A).json()["logs"]
    assert any(l["status"] == 401 for l in bad)
    everything = json.dumps(client.get("/api/admin/logs?limit=200&hours=2160", headers=A).json())
    assert "SuperSecret99" not in everything and "nobody@x.com" not in everything and "4242 4242" not in everything and "42424242" not in everything and "password" not in everything.lower().replace('"password_', "")
    assert client.get("/api/admin/logs?kind=bogus", headers=A).status_code == 200            # unknown filters are ignored, not errors
    assert client.get("/api/admin/logs?limit=9999", headers=A).status_code == 422
    n = client.get("/api/admin/logs", headers=A).json()["total"]
    client.get("/api/admin/logs", headers=A)
    assert client.get("/api/admin/logs", headers=A).json()["total"] == n                     # reading the logs doesn't write to them


def test_summary_numbers(client, fake_ai):
    C, _ = register(client, "customer")
    get_request(client, C, up(client, C, doc(SIMPLE), urgency="express").json()["request"]["id"])
    s = client.get("/api/admin/logs/summary", headers=admin(client)).json()
    assert s["requests"]["total"] > 0 and 0 <= s["requests"]["error_rate"] <= 100 and s["requests"]["p95_ms"] >= s["requests"]["p50_ms"]
    t = s["translations"]
    assert t["completed"] >= 1 and t["tokens_total"] > 0 and t["by_complexity"]["simple"]["avg_tokens"] > 0 and t["by_urgency"]["express"] >= 1
    assert len(s["series"]) > 0 and sum(b["requests"] for b in s["series"]) == s["requests"]["total"]
    assert s["system"]["uptime_seconds"] >= 0 and s["system"]["memory_mb"] > 0 and "database" in s["system"] and s["slowest"]


def test_unhandled_errors_are_logged_with_where_but_no_data(monkeypatch):
    def boom(_):
        raise RuntimeError("kaboom with detail")
    monkeypatch.setattr(customer_router, "make_preview", boom)
    with TestClient(app, raise_server_exceptions=False) as c:
        C, _ = register(c, "customer")
        monkeypatch.setattr(T, "generate", fake_generate)
        rid = up(c, C, doc(SIMPLE)).json()["request"]["id"]; get_request(c, C, rid)
        assert c.get(f"/api/customer/requests/{rid}/text", headers=C).status_code == 500
        logs = c.get("/api/admin/logs?level=error", headers=admin(c)).json()["logs"]
    hit = next(l for l in logs if l["meta"].get("error_type") == "RuntimeError")
    assert hit["kind"] == "error" and hit["status"] == 500 and hit["path"].endswith("/text") and any("customer.py" in w for w in hit["meta"]["where"])


def test_failed_translation_is_logged_as_an_error(client, monkeypatch):
    def boom(*a, **k): raise RuntimeError("quota exhausted")
    monkeypatch.setattr(T, "generate", boom)
    C, _ = register(client, "customer")
    rid = up(client, C, doc(SIMPLE)).json()["request"]["id"]
    assert get_request(client, C, rid)["status"] == "failed"
    logs = client.get("/api/admin/logs?kind=error", headers=admin(client)).json()["logs"]
    assert any("Translation failed" in l["message"] and l["meta"]["request_id"] == rid for l in logs)


# ---------- token use by language and document type ----------
def test_token_use_is_broken_down_by_language_and_document_type(client, fake_ai):
    database.activity_logs.delete_many({})          # logs from other tests share this in-memory database
    C, _ = register(client, "customer")
    for target in ("French", "French", "German"):
        get_request(client, C, up(client, C, doc(SIMPLE, 3), target=target).json()["request"]["id"])
    get_request(client, C, client.post("/api/customer/requests", headers=C, data={"target_language": "French"}, files={"document": ("a.txt", io.BytesIO((SIMPLE * 8).encode()), "text/plain")}).json()["request"]["id"])
    t = client.get("/api/admin/logs/summary", headers=admin(client)).json()["translations"]
    langs = {r["name"]: r for r in t["by_language"]}
    assert langs["French"]["documents"] == 3 and langs["German"]["documents"] == 1 and langs["French"]["tokens"] > 0 and langs["French"]["tokens_per_page"] > 0
    kinds = {r["name"]: r for r in t["by_doc_type"]}
    assert kinds["docx"]["documents"] == 3 and kinds["txt"]["documents"] == 1
    assert all(r["cost_index"] is not None for r in t["by_language"])              # 1.0 = average cost per page
    top = client.get("/api/admin/logs?kind=translation", headers=admin(client)).json()["logs"][0]["meta"]
    assert top["doc_type"] in ("docx", "txt") and top["target"] in ("French", "German") and top["tokens_per_page"] > 0 and "cached_segments" in top
    assert "cache" in client.get("/api/admin/logs/summary", headers=admin(client)).json()["system"]
