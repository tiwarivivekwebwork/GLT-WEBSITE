import json
import pytest
import app.services.translate as T
from app.services import knowledge
from app.services.chunking import chunk_text
from conftest import fake_generate, get_request, register, upload

PARA = "The Tenant shall pay the rent on the first day of each month; late payment attracts interest at two percent. "
TEXTS = {
    "paragraphs": (PARA * 12 + "\n\n") * 4,
    "no punctuation": "word " * 900,
    "one giant word": "x" * 5000,
    "hindi": "किरायेदार प्रत्येक माह की पहली तारीख को किराया देगा। " * 120,
    "crlf lines": ("Line of the agreement text goes here.\r\n" * 150),
    "tabs and spaces": ("Name:\tJohn Smith   Address:\t12 Main St.  " * 100),
}


@pytest.mark.parametrize("name", list(TEXTS))
def test_chunks_rebuild_the_original_exactly(name):
    text = TEXTS[name]
    chunks = chunk_text(text, 500)
    assert "".join(chunks) == text and len(chunks) > 1
    if name != "one giant word":
        assert max(len(c) for c in chunks) <= 500


def test_short_text_is_one_chunk_and_overlap_repeats_context():
    assert chunk_text("short text", 500) == ["short text"]
    chunks = chunk_text(PARA * 20, 400, overlap=80)
    assert len(chunks) > 2 and any(chunks[i + 1][:40] in chunks[i] for i in range(len(chunks) - 1))


def test_long_passages_are_split_then_translated_and_glued_back(monkeypatch):
    sent = []
    def model(system, contents, cfg):
        items = json.loads(contents[0]["parts"][0]["text"]); sent.append(items)
        return json.dumps({"source_language": "English", "translations": ["  TR(" + i.strip() + ")  " for i in items], "confidence": 90, "issues": []})  # model pads with spaces
    monkeypatch.setattr(T, "generate", model)
    long = "".join(f"Clause {i}. " + PARA * 4 + "\n\n" for i in range(10))     # unique paragraphs (identical chunks are translated once)
    run = T.translate_segments([long, "Short heading", "12345"], "French")
    units = [u for batch in sent for u in batch]
    assert len(units) > 3 and max(map(len, units)) <= T.MAX_CHUNK_CHARS and "12345" not in units   # numbers are never sent
    out = run.translations[0]
    assert out.count("TR(") == len(units) - 1 and out.count("\n\n") == long.count("\n\n")        # layout survives the round trip
    assert run.translations[1] == "  TR(Short heading)  ".strip() or "TR(Short heading)" in run.translations[1]
    assert run.translations[2] == "12345"


def test_segments_with_formatting_tags_are_never_cut(monkeypatch):
    sent = []
    def model(system, contents, cfg):
        items = json.loads(contents[0]["parts"][0]["text"]); sent.append(items)
        return json.dumps({"source_language": "English", "translations": items, "confidence": 90, "issues": []})
    monkeypatch.setattr(T, "generate", model)
    tagged = "<0>" + "Bold start of a long clause. " * 120 + "</0><1> and a plain ending.</1>"
    T.translate_segments([tagged], "French")
    assert sent[0] == [tagged]


def test_long_txt_paragraph_round_trips_through_the_api(client, monkeypatch):
    monkeypatch.setattr(T, "generate", fake_generate)
    C, _ = register(client, "customer")
    text = TEXTS["paragraphs"].strip().encode()
    rid = upload(client, C, text, "big.txt", "text/plain").json()["request"]["id"]
    row = get_request(client, C, rid)
    assert row["status"] == "completed" and row["quality"]["checks"][0]["score"] is not None


def test_knowledge_base_is_chunked_with_overlap(monkeypatch, tmp_path):
    kb = tmp_path / "kb.md"
    filler = "Unrelated filler sentence about general office matters and nothing in particular. " * 12
    kb.write_text("## Alpha\n" + filler + "The secret handshake code is zebra-seven. " + filler + "\n\n## Beta\nShort section about parking.\n")
    monkeypatch.setattr(knowledge, "KB_PATH", kb); monkeypatch.setitem(knowledge._cache, "mtime", None)
    hit = knowledge.retrieve("what is the secret handshake code")[0]
    assert hit["title"] == "Alpha" and "zebra-seven" in hit["text"] and len(hit["text"]) <= knowledge.CHUNK_SIZE + 5   # a precise chunk, not the whole section
    assert len([c for c in knowledge._cache["chunks"] if c["title"] == "Alpha"]) > 1
    assert knowledge.retrieve("parking")[0]["title"] == "Beta"
    monkeypatch.setitem(knowledge._cache, "mtime", None)  # let the real file load again for later tests
