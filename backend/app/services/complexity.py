"""How hard is this document to translate? A fast, offline estimate from the text itself (no AI call, no extra cost).

Signals (each adds points, total 0-100): long words, long sentences, legal terminology, numbers / clause references,
a hard source or target script, and table-like structure. The score maps to simple / standard / complex, which drives the AI
price and how much effort (tokens) the translation gets. The reasons are kept so the customer can see why the price is what it is.
"""
import re

SAMPLE_CHARS = 60_000     # looking at the first 60k characters is plenty to judge a document
SIMPLE_BELOW = 25
COMPLEX_FROM = 55

_CJK = re.compile(r"[぀-ヿ㐀-䶿一-鿿가-힯]")
_NON_LATIN = re.compile(r"[Ͱ-῿Ⰰ-퟿]")  # Greek, Cyrillic, Hebrew, Arabic, Indic, Thai … and CJK
_SENTENCE = re.compile(r"(?<!\d)[.!?;।。！？]+\s+|\n+")  # a "1." clause number is not the end of a sentence
_NUMBER = re.compile(r"\d[\d,./-]*")
_REFS = re.compile(r"\b(?:art(?:icle)?s?|sec(?:tion)?s?|clauses?|schedules?|annex(?:ure)?s?|para(?:graph)?s?|rule|order)\b\.?\s*\d|§", re.I)
# Stems of common legal terms in English, French, Spanish, German, Italian and Portuguese (a hit = a term a translator must get right).
_LEGAL = re.compile(
    r"hereinafter|hereby|herein|thereof|whereas|notwithstanding|indemnif|jurisdiction|plaintiff|defendant|respondent|petitioner|"
    r"affidavit|arbitrat|covenant|lessee|lessor|liabilit|warrant(?:y|ies)|statut|tribunal|injunction|breach|"
    r"force majeure|governing law|severab|assign(?:ee|or)|escrow|encumbranc|fiduciar|subrogat|tort|"
    r"attendu|consid[eé]rant|r[eé]siliation|contractant|cl[aá]usula|arrendatari|demandante|demandado|"
    r"vertragspartei|gem[aä][sß]|haftung|k[uü]ndigung|clausola|conduttore|locatore|contratante|cl[aá]usula",
    re.I)
_HARD_TARGETS = {"Arabic", "Chinese (Simplified)", "Chinese (Traditional)", "Chinese", "Japanese", "Korean", "Thai", "Hebrew", "Persian (Farsi)", "Urdu",
                 "Hindi", "Bengali", "Tamil", "Telugu", "Kannada", "Malayalam", "Gujarati", "Punjabi", "Marathi", "Odia", "Sinhala", "Burmese", "Khmer", "Amharic"}


def _scale(value: float, low: float, high: float, points: float) -> float:
    """0 points at/below `low`, all `points` at/above `high`, linear in between."""
    if high <= low:
        return 0.0
    return max(0.0, min(1.0, (value - low) / (high - low))) * points


def analyze(text: str, target: str | None = None) -> dict:
    """{level, score, words, factors:[{key,label,detail,points}]} for the document text (and the language it goes into)."""
    text = (text or "")[:SAMPLE_CHARS]
    cjk = len(_CJK.findall(text))
    tokens = _CJK.sub(" x ", text).split()
    words = [t for t in tokens if any(c.isalnum() for c in t)]
    n = len(words)
    if n < 15:
        return {"level": "simple", "score": 0, "words": n, "factors": [{"key": "short", "label": "Very short text", "detail": "Only a few words, nothing difficult to translate.", "points": 0}]}

    factors: list[dict] = []

    def add(key, label, detail, points):
        factors.append({"key": key, "label": label, "detail": detail, "points": round(points)})

    latin_words = [w for w in words if w != "x" and not _NON_LATIN.search(w)]
    if latin_words and cjk < n * 0.3:
        avg_len = sum(len(re.sub(r"\W", "", w)) for w in latin_words) / len(latin_words)
        add("words", "Word length", f"Average word length {avg_len:.1f} letters.", _scale(avg_len, 4.6, 7.4, 20))
    sentences = [s for s in _SENTENCE.split(text) if s.strip()]
    avg_sentence = n / max(1, len(sentences))
    add("sentences", "Sentence length", f"About {avg_sentence:.0f} words per sentence.", _scale(avg_sentence, 14, 40, 20))
    legal = len(_LEGAL.findall(text)) / n * 100
    add("legal", "Legal terminology", f"{legal:.1f} legal terms per 100 words.", _scale(legal, 0.3, 4.5, 28))
    nums = len(_NUMBER.findall(text)) / n * 100
    refs = len(_REFS.findall(text)) / n * 100
    add("numbers", "Numbers and references", f"{nums:.0f} numbers and {refs:.1f} clause references per 100 words.", _scale(nums + refs * 3, 3, 22, 12))
    script = 0.0
    why = []
    if (len(_NON_LATIN.findall(text)) + cjk) / max(1, len(text)) > 0.3:
        script += 10; why.append("source is in a non-Latin script")
    if target in _HARD_TARGETS:
        script += 5; why.append(f"translating into {target}")
    add("script", "Language and script", ("; ".join(why) + ".").capitalize() if why else "Latin-script languages.", script)
    structured = sum(1 for line in text.splitlines() if "\t" in line or line.count("|") >= 2) / max(1, text.count("\n") + 1) * 100
    add("structure", "Tables and layout", f"{structured:.0f}% of lines look like table rows.", _scale(structured, 5, 40, 5))

    score = max(0, min(100, round(sum(f["points"] for f in factors))))
    level = "simple" if score < SIMPLE_BELOW else "complex" if score >= COMPLEX_FROM else "standard"
    return {"level": level, "score": score, "words": n, "factors": [f for f in factors if f["points"] > 0] or factors[:1]}
