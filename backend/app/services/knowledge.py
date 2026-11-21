"""Tiny retrieval engine over knowledge/company.md (BM25-style keyword scoring — no embeddings, no extra API calls).
The chatbot answers only from the best-matching sections, so replies stay accurate to the company's own information."""
import math
import re
from collections import Counter
from pathlib import Path

from .. import pricing
from ..config import BASE_DIR
from .chunking import chunk_text

KB_PATH = BASE_DIR / "knowledge" / "company.md"
CHUNK_SIZE, CHUNK_OVERLAP = 700, 100  # characters; sections shorter than CHUNK_SIZE stay in one piece
STOP = set("a an the is are was were be to of in on for and or do does did can could i you your my we our it this that with "
           "how what when where why which who whom me us about from at by as if so not no yes please tell want need get have has".split())

_cache: dict = {"mtime": None, "chunks": [], "df": Counter(), "avg": 1.0}


# word families: "verified / verify / verification" or "cost / fee / price" should match each other
FAMILY_PREFIXES = ("verif", "certif", "accura", "earn", "pric", "upload", "regist", "refund", "payment", "languag")
SYNONYMS = {"cost": "pric", "fee": "pric", "charge": "pric", "rate": "pric", "much": "pric", "pay": "payment", "paid": "payment",
            "kyc": "verif", "legit": "verif", "genuine": "verif", "money": "pric", "size": "limit", "big": "limit", "large": "limit",
            "gb": "limit", "mb": "limit",
            "private": "privac", "privacy": "privac", "confidential": "privac", "confidentiality": "privac", "secure": "privac",
            "safe": "privac", "security": "privac", "protected": "privac",
            "long": "turnaround", "time": "turnaround", "fast": "turnaround", "quick": "turnaround", "soon": "turnaround",
            "duration": "turnaround", "wait": "turnaround", "days": "turnaround", "deadline": "turnaround", "urgent": "turnaround"}
# words that state what the user wants to know; they outweigh words that merely name an entity (advocate, translator…)
INTENT = {"verif", "pric", "refund", "payment", "earn", "accura", "privac", "turnaround", "upload", "limit", "languag", "regist", "certif"}
GENERIC = {"translation", "translate", "document", "glt", "service", "website", "site", "platform"}  # in almost every section


def _tokens(text: str) -> list[str]:
    out = []
    for w in re.findall(r"[a-z0-9₹]+", text.lower()):
        if w in STOP or len(w) < 2:
            continue
        w = w[:-1] if w.endswith("s") and len(w) > 3 else w  # crude plural folding
        w = SYNONYMS.get(w, w)
        for prefix in FAMILY_PREFIXES:
            if w.startswith(prefix):
                w = prefix
                break
        out.append(w)
    return out


def _fill(text: str) -> str:
    s = pricing.SERVICES
    return (text.replace("{{PRICE_AI}}", str(s["ai"]["per_page"])).replace("{{PRICE_CERTIFIED}}", str(s["certified"]["per_page"]))
            .replace("{{PRICE_COURT}}", str(s["court_certified"]["per_page"])).replace("{{PRICE_ADVOCATE}}", str(s["advocate_translator"]["per_page"]))
            .replace("{{ADVOCATE_SHARE}}", f"{round(pricing.ADVOCATE_SHARE * 100)}%"))


def _load() -> None:
    try:
        mtime = KB_PATH.stat().st_mtime
    except OSError:
        _cache.update(mtime=None, chunks=[], df=Counter(), avg=1.0)
        return
    if mtime == _cache["mtime"]:
        return
    raw = re.sub(r"<!--.*?-->", "", KB_PATH.read_text(encoding="utf-8"), flags=re.S)
    chunks = []
    for block in re.split(r"\n(?=## )", raw):
        block = block.strip()
        if not block.startswith("## "):
            continue
        title, _, body = block[3:].partition("\n")
        body = _fill(body.strip())
        for piece in (chunk_text(body, CHUNK_SIZE, CHUNK_OVERLAP) if body else []):  # text-splitter chunks, with overlap
            toks = _tokens(title + " " + title + " " + piece)  # title counts double
            chunks.append({"title": title.strip(), "text": piece, "tf": Counter(toks), "len": len(toks), "title_tokens": set(_tokens(title))})
    df = Counter(t for c in chunks for t in set(c["tf"]))
    _cache.update(mtime=mtime, chunks=chunks, df=df, avg=(sum(c["len"] for c in chunks) / len(chunks)) if chunks else 1.0)


def retrieve(query: str, k: int = 3, min_score: float = 0.6) -> list[dict]:
    """Best-matching knowledge sections for the query: [{title, text, score}]."""
    _load()
    chunks, df, n = _cache["chunks"], _cache["df"], len(_cache["chunks"])
    q = _tokens(query)
    q = [t for t in q if t not in GENERIC] or q  # ignore words found everywhere unless that's all the user said
    if chunks and not q and query.strip():  # e.g. "who are you?" — nothing specific to match, so introduce the company
        return [{"title": chunks[0]["title"], "text": chunks[0]["text"], "score": 0.5}]
    if not chunks or not q:
        return []
    scored = []
    for c in chunks:
        score = 0.0
        for t in set(q):
            f = c["tf"].get(t, 0)
            if not f:
                continue
            idf = math.log(1 + (n - df[t] + 0.5) / (df[t] + 0.5))
            w = 1.8 if t in INTENT else 1.0
            score += w * idf * (f * 2.2) / (f + 1.2 * (0.25 + 0.75 * c["len"] / _cache["avg"]))
            if t in c["title_tokens"]:  # a question about "verification" should find the section titled verification
                score += w * idf * 0.9
        if score >= min_score:
            scored.append({"title": c["title"], "text": c["text"], "score": round(score, 2)})
    return sorted(scored, key=lambda x: -x["score"])[:k]
