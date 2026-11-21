import io, json, re
import pymupdf
from docx import Document
from conftest import DOCX, docx_bytes, fake_generate, get_request, register, upload
import app.services.translate as T

CALLS = {"n": 0, "fail_once": False}


def counting_generate(system, contents, cfg):
    CALLS["n"] += 1
    data = json.loads(fake_generate(system, contents, cfg))
    if CALLS["fail_once"] and len(data["translations"]) > 1:   # the model drops a segment once: must self-heal
        CALLS["fail_once"] = False
        data["translations"] = data["translations"][:-1]
    return json.dumps(data)


def pdf_bytes():
    doc = pymupdf.open(); pg = doc.new_page()
    pg.insert_htmlbox(pymupdf.Rect(40, 40, 400, 80), "<p>Hello world agreement text.</p>")
    return doc.tobytes()


def test_formats_batches_and_self_healing(client, monkeypatch):
    monkeypatch.setattr(T, "generate", counting_generate)
    C, _ = register(client, "customer")
    CALLS.update(n=0, fail_once=True)
    rid = upload(client, C, docx_bytes(400), "big.docx", DOCX, "Arabic").json()["request"]["id"]
    row = get_request(client, C, rid)
    assert row["status"] == "completed" and row["output_format"] == "docx" and CALLS["n"] > 2 and row["quality"]["notes"]
    assert client.post("/api/customer/payments/checkout", headers=C, json={"kind": "translation", "request_id": rid, "method": "upi", "upi_id": "test@okbank"}).status_code == 200
    out = Document(io.BytesIO(client.get(f"/api/customer/requests/{rid}/translation", headers=C).content))
    texts = [p.text for p in out.paragraphs]
    assert len(texts) == 400 and all(t.startswith("TR Clause") for t in texts) and "w:bidi" in out.paragraphs[0]._p.xml

    rid = upload(client, C, pdf_bytes(), "a.pdf", "application/pdf", "Arabic").json()["request"]["id"]
    assert get_request(client, C, rid)["output_format"] == "pdf"
    client.post("/api/customer/payments/checkout", headers=C, json={"kind": "translation", "request_id": rid, "method": "upi", "upi_id": "test@okbank"})
    dl = client.get(f"/api/customer/requests/{rid}/translation", headers=C)
    assert dl.content[:4] == b"%PDF" and "TR" in pymupdf.open(stream=dl.content, filetype="pdf")[0].get_text()

    rid = upload(client, C, b"Para one.\n\nPara two.", "a.txt", "text/plain", "French").json()["request"]["id"]
    assert get_request(client, C, rid)["output_format"] == "txt"
    client.post("/api/customer/payments/checkout", headers=C, json={"kind": "translation", "request_id": rid, "method": "upi", "upi_id": "test@okbank"})
    assert client.get(f"/api/customer/requests/{rid}/translation", headers=C).text == "TR Para one.\n\nTR Para two."


def test_progress_callback_reports_every_batch(monkeypatch):
    monkeypatch.setattr(T, "generate", counting_generate)
    seen = []
    T.translate_segments([f"Segment number {i} of the contract text." for i in range(400)], "French", progress=lambda d, t: seen.append((d, t)))
    assert seen[0][0] == 0 and seen[-1][0] == seen[-1][1] and len(seen) >= 3


# ---------- very large PDFs are shrunk before translation ----------
def _heavy_pdf():
    """A PDF that is mostly one large, noisy picture (the case compression is for)."""
    import os as _os, io as _io
    from PIL import Image
    img = Image.frombytes("RGB", (1800, 1800), _os.urandom(1800 * 1800 * 3))
    buf = _io.BytesIO(); img.save(buf, "PNG")
    doc = pymupdf.open(); pg = doc.new_page()
    pg.insert_htmlbox(pymupdf.Rect(40, 40, 500, 90), "<p>Hello world agreement text.</p>")
    pg.insert_image(pymupdf.Rect(40, 120, 540, 620), stream=buf.getvalue())
    return doc.tobytes(garbage=3, deflate=True)


def test_large_pdf_is_compressed_before_translation(client, fake_ai, monkeypatch):
    from app.config import settings
    data = _heavy_pdf()
    monkeypatch.setattr(settings, "pdf_compress_bytes", 1_000_000)           # stand-in for the real 500 MB limit
    assert len(data) > 1_000_000
    C, _ = register(client, "customer")
    rid = upload(client, C, data, "big.pdf", "application/pdf", "French").json()["request"]["id"]
    row = get_request(client, C, rid)
    assert row["status"] == "completed" and row["compression"]["used"] is True and row["compression"]["compressed_bytes"] < len(data) * 0.5
    assert row["compression"]["original_bytes"] == len(data)
    assert client.get(f"/api/customer/requests/{rid}/file", headers=C).content == data     # the customer's original is untouched
    assert not list((settings.upload_dir).rglob("compressed-*"))                              # temporary copy removed
    from app import db as database
    assert any("Compressed a large PDF" in l["message"] for l in database.activity_logs.find({"kind": "system"}))


def test_normal_pdf_is_not_compressed(client, fake_ai):
    C, _ = register(client, "customer")
    rid = upload(client, C, pdf_bytes(), "a.pdf", "application/pdf", "French").json()["request"]["id"]
    assert "compression" not in get_request(client, C, rid)


def test_compression_that_saves_little_keeps_the_original(client, fake_ai, monkeypatch):
    from app.config import settings
    from app.services import pdf_compress
    monkeypatch.setattr(settings, "pdf_compress_bytes", 100)                   # compress everything…
    monkeypatch.setattr(pdf_compress, "MIN_SAVING", 0.99)                      # …but only keep the copy if it is 99 % smaller
    C, _ = register(client, "customer")
    rid = upload(client, C, pdf_bytes(), "a.pdf", "application/pdf", "French").json()["request"]["id"]
    row = get_request(client, C, rid)
    assert row["status"] == "completed" and row["compression"]["used"] is False   # the original is used when the saving is too small
