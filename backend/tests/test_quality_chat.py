import json
from conftest import register
from app.services import knowledge
from app.services.quality import assess
from app.services.translate import TranslationRun


def run(translations, conf=90, issues=None, retries=0, detected="English"):
    return TranslationRun(translations=translations, detected=detected, confidence=conf, issues=issues or [], retries=retries)


def test_good_translation_scores_high_but_never_100():
    src = ["The tenant shall pay 5000 rupees on 5 March 2026 each month.", "Notice of termination must be in writing."]
    tr = ["किरायेदार प्रत्येक माह 5 March 2026 को 5000 रुपये का भुगतान करेगा।", "समाप्ति की सूचना लिखित में होनी चाहिए।"]
    q = assess(src, run(tr, conf=100), "Hindi")
    assert 85 <= q["score"] <= 97 and q["label"] in ("High", "Good")
    assert next(c for c in q["checks"] if c["key"] == "script")["score"] >= 95


def test_untranslated_text_is_punished():
    src = ["The tenant shall pay the monthly rent on time.", "The landlord shall repair the premises promptly."]
    q = assess(src, run(src, conf=95), "French")                      # model returned the originals unchanged
    assert q["score"] < 70 and next(c for c in q["checks"] if c["key"] == "completeness")["score"] == 0


def test_missing_numbers_and_wrong_script_are_detected():
    src = ["Pay 1200 by 15 June 2026 under clause 4 of this agreement."]
    q = assess(src, run(["Pay by June under clause of this agreement."]), "Hindi")      # numbers dropped, still Latin
    checks = {c["key"]: c["score"] for c in q["checks"]}
    assert checks["numbers"] == 0 and checks["script"] == 0 and q["score"] < 60 and q["label"] == "Low"


def test_native_digits_count_as_preserved():
    q = assess(["Total 2026 rupees owed to the party today."], run(["कुल २०२६ रुपये आज पार्टी को देय हैं।"]), "Hindi")
    assert next(c for c in q["checks"] if c["key"] == "numbers")["score"] == 100


def test_already_in_target_language_and_retries_are_flagged():
    q = assess(["Hello world agreement text here."], run(["TR Hello world agreement text here."], detected="French", retries=2), "French")
    assert q["score"] <= 50 and any("already" in n for n in q["notes"]) and any("re-translated" in n for n in q["notes"])


def test_model_issues_are_surfaced():
    q = assess(["Some clause text goes here today."], run(["Quelque texte de clause ici aujourd'hui."], issues=["Segment 3 was illegible"]), "French")
    assert "Segment 3 was illegible" in q["notes"] and q["disclaimer"]


def test_knowledge_retrieval_uses_live_prices():
    top = knowledge.retrieve("how much does court certified translation cost")[0]
    assert top["title"] == "Pricing" and "₹799" in top["text"] and "{{" not in top["text"]
    assert knowledge.retrieve("how do advocates get verified")[0]["title"] == "Translator verification (KYC)"
    assert knowledge.retrieve("what file size can I upload")[0]["title"] == "Supported files and size limit"
    assert knowledge.retrieve("what is the weather in paris") == []


def test_chat_answers_from_company_info_without_ai(client):
    r = client.post("/api/chat", json={"message": "What is the upload size limit?"}).json()
    assert r["mode"] == "knowledge_base" and "2 GB" in r["reply"] and r["sources"]
    r = client.post("/api/chat", json={"message": "what is the weather in paris"}).json()
    assert "don't have that information" in r["reply"] and r["sources"] == []         # never invents answers
    assert "Hello" in client.post("/api/chat", json={"message": "hello"}).json()["reply"]
    assert client.post("/api/chat", json={"message": "  "}).status_code == 400


def test_chat_passes_only_retrieved_facts_to_ai(client, monkeypatch):
    import app.services.chatbot as bot
    seen = {}
    def fake(system, contents, cfg):
        seen["system"] = system; return "AI answer"
    monkeypatch.setattr(bot, "generate", fake)
    r = client.post("/api/chat", json={"message": "How much is certified translation?", "history": []}).json()
    assert r["mode"] == "ai" and r["reply"] == "AI answer"
    assert "COMPANY KNOWLEDGE" in seen["system"] and "₹399" in seen["system"] and "ONLY" in seen["system"]
    monkeypatch.setattr(bot, "generate", lambda *a: (_ for _ in ()).throw(RuntimeError("quota")))   # AI down: falls back, no crash
    r = client.post("/api/chat", json={"message": "How much is certified translation?"}).json()
    assert r["mode"] == "knowledge_base" and "₹399" in r["reply"]


def test_public_pricing_and_unknown_api_route(client):
    p = client.get("/api/pricing").json()
    assert [s["id"] for s in p["services"]] == ["ai", "certified", "court_certified", "advocate_translator"] and p["symbol"] == "₹"
    assert client.get("/api/does-not-exist").status_code == 404
