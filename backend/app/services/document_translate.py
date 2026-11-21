import re
from pathlib import Path

from .docx_translate import translate_docx
from .pdf_translate import translate_pdf
from .quality import assess
from .translate import translate_segments

DOCX_MIME = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
OUTPUT_EXT = {DOCX_MIME: "docx", "application/pdf": "pdf", "text/plain": "txt"}
OUTPUT_MIME = {
    "docx": DOCX_MIME,
    "pdf": "application/pdf",
    "txt": "text/plain; charset=utf-8",
}


def _translate_txt(src: Path, dst: Path, target: str, source: str, progress=None) -> tuple[str, str, dict]:
    text = src.read_text(encoding="utf-8-sig", errors="replace")
    parts = re.split(r"(\n[ \t]*\n+)", text)  # paragraphs + the exact blank-line separators between them
    paragraphs = parts[0::2]
    if not any(c.isalpha() for c in text):
        raise ValueError("Couldn't find any readable text in that file.")
    run = translate_segments(paragraphs, target, source, progress)
    parts[0::2] = run.translations
    out = "".join(parts)
    dst.write_text(out, encoding="utf-8")
    return out, run.detected, assess(paragraphs, run, target)


def estimate_pages(src: Path, mime: str) -> int:
    """Billing unit. PDF = real page count; Word ≈ 300 words/page; TXT ≈ 2,000 characters/page."""
    if mime == "application/pdf":
        import pymupdf

        with pymupdf.open(str(src)) as doc:
            if doc.needs_pass:
                raise ValueError("This PDF is password-protected. Please remove the password and upload it again.")
            return max(1, doc.page_count)
    if mime == DOCX_MIME:
        from docx import Document

        words = sum(len(p.text.split()) for p in Document(str(src)).paragraphs)
        return max(1, -(-words // 300))
    if mime == "text/plain":
        return max(1, -(-len(src.read_text(encoding="utf-8-sig", errors="replace")) // 2000))
    return 1


def sample_text(src: Path, mime: str, limit: int = 60_000) -> str:
    """The start of the document's text, used only to judge how difficult it is (never sent anywhere). '' if it can't be read."""
    try:
        if mime == "text/plain":
            return src.read_text(encoding="utf-8-sig", errors="replace")[:limit]
        if mime == DOCX_MIME:
            from docx import Document

            doc = Document(str(src))
            out, size = [], 0
            for t in [p.text for p in doc.paragraphs] + [c.text for tb in doc.tables for row in tb.rows for c in row.cells]:
                out.append(t)
                size += len(t)
                if size >= limit:
                    break
            return "\n".join(out)[:limit]
        if mime == "application/pdf":
            import pymupdf

            with pymupdf.open(str(src)) as pdf:
                out, size = [], 0
                for page in pdf:
                    t = page.get_text()
                    out.append(t)
                    size += len(t)
                    if size >= limit:
                        break
                return "\n".join(out)[:limit]
    except Exception:  # noqa: BLE001 - an unreadable file is reported by the translation itself
        return ""
    return ""


def translate_document(src: Path, mime: str, dst: Path, target: str, source: str, progress=None) -> tuple[str, str, dict]:
    """Translate the whole file into `dst` (same format as `src`). Returns (text preview, source language, quality)."""
    if mime == DOCX_MIME:
        return translate_docx(src, dst, target, source, progress)
    if mime == "application/pdf":
        return translate_pdf(src, dst, target, source, progress)
    if mime == "text/plain":
        return _translate_txt(src, dst, target, source, progress)
    if mime == "application/msword":
        raise ValueError("Legacy .doc files aren't supported — please save the file as .docx or PDF and upload again.")
    raise ValueError("Images can't be translated yet — please upload a PDF, Word (.docx) or TXT file.")
