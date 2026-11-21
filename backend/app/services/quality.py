"""Honest, evidence-based translation quality estimate.

There is no way to *prove* a machine translation is 100 % accurate, so we never show a made-up percentage. The score is
built only from checks we can actually run on the document (completeness, numbers, script, structure) plus the model's
own self-assessment, which is weighted low because models over-rate themselves. It is always labelled an estimate and
capped below 100.
"""
import re
import unicodedata

from .translate import AUTO_DETECT, TranslationRun

SCORE_CAP = 97
DISCLAIMER = (
    "Automated estimate based on completeness, number and script checks and the AI's own self-assessment. It is not a "
    "guarantee of accuracy. For legal use, have the translation reviewed through one of the certification options."
)
TAG = re.compile(r"</?\d+>")

# language -> (label, regex of letters expected in the output script). Latin-script languages are not script-checked.
_SCRIPTS = {
    "Devanagari": (r"[\u0900-\u097F]", ["Hindi", "Marathi", "Nepali", "Sanskrit", "Konkani", "Maithili", "Dogri", "Bodo"]),
    "Arabic": (r"[\u0600-\u06FF\u0750-\u077F]", ["Arabic", "Persian (Farsi)", "Urdu", "Pashto", "Kurdish", "Sindhi"]),
    "Cyrillic": (r"[\u0400-\u04FF]", ["Russian", "Ukrainian", "Bulgarian", "Serbian", "Belarusian", "Macedonian", "Kazakh", "Mongolian"]),
    "Greek": (r"[\u0370-\u03FF]", ["Greek"]),
    "Hebrew": (r"[\u0590-\u05FF]", ["Hebrew", "Yiddish"]),
    "Thai": (r"[\u0E00-\u0E7F]", ["Thai"]),
    "Korean": (r"[\uAC00-\uD7AF\u1100-\u11FF]", ["Korean"]),
    "Japanese": (r"[\u3040-\u30FF\u4E00-\u9FFF]", ["Japanese"]),
    "Chinese": (r"[\u4E00-\u9FFF]", ["Chinese (Simplified)", "Chinese (Traditional)", "Chinese", "Cantonese"]),
    "Bengali": (r"[\u0980-\u09FF]", ["Bengali", "Assamese"]),
    "Tamil": (r"[\u0B80-\u0BFF]", ["Tamil"]),
    "Telugu": (r"[\u0C00-\u0C7F]", ["Telugu"]),
    "Kannada": (r"[\u0C80-\u0CFF]", ["Kannada"]),
    "Malayalam": (r"[\u0D00-\u0D7F]", ["Malayalam"]),
    "Gujarati": (r"[\u0A80-\u0AFF]", ["Gujarati"]),
    "Gurmukhi": (r"[\u0A00-\u0A7F]", ["Punjabi"]),
    "Odia": (r"[\u0B00-\u0B7F]", ["Odia"]),
    "Sinhala": (r"[\u0D80-\u0DFF]", ["Sinhala"]),
    "Armenian": (r"[\u0530-\u058F]", ["Armenian"]),
    "Georgian": (r"[\u10A0-\u10FF]", ["Georgian"]),
}
TARGET_SCRIPT = {lang: (name, re.compile(rx)) for name, (rx, langs) in _SCRIPTS.items() for lang in langs}


def _clean(s: str) -> str:
    return TAG.sub("", s).strip()


def _numbers(s: str) -> list[str]:
    out = []
    for m in re.findall(r"\d+", _clean(s)):
        try:
            out.append(str(int("".join(str(unicodedata.decimal(c)) for c in m))))  # normalise ०१२ / ٠١٢ to 012
        except (ValueError, TypeError):
            out.append(m)
    return out


def _check(key, label, score, detail):
    return {"key": key, "label": label, "score": None if score is None else round(max(0, min(100, score))), "detail": detail}


def assess(segments: list[str], run: TranslationRun, target: str, structure: tuple[int, int] | None = None) -> dict:
    """segments / run.translations are parallel lists. structure = (formatting fallbacks, tagged paragraphs)."""
    pairs = [(_clean(s), _clean(t)) for s, t in zip(segments, run.translations) if any(c.isalpha() for c in s)]
    checks = []

    # 1) Completeness: nothing empty, nothing silently left in the original language
    if pairs:
        empty = sum(1 for _, t in pairs if not t)
        long_pairs = [(s, t) for s, t in pairs if len(s.split()) >= 3]
        unchanged = sum(1 for s, t in long_pairs if s.casefold() == t.casefold())
        cov = 100 - 100 * (empty / len(pairs)) - 100 * (unchanged / len(long_pairs) if long_pairs else 0)
        detail = "All text segments were translated."
        if empty or unchanged:
            detail = f"{unchanged} longer passage(s) came back unchanged and {empty} came back empty."
        checks.append(_check("completeness", "Completeness", max(0, cov), detail))
    else:
        checks.append(_check("completeness", "Completeness", None, "No translatable text found."))

    # 2) Numbers, dates and amounts must survive translation
    src_nums = [n for s, _ in pairs for n in _numbers(s)]
    if src_nums:
        out_pool = [n for _, t in pairs for n in _numbers(t)]
        missing = 0
        for n in src_nums:
            if n in out_pool:
                out_pool.remove(n)
            else:
                missing += 1
        checks.append(_check("numbers", "Numbers & dates preserved", 100 * (1 - missing / len(src_nums)),
                             f"{len(src_nums) - missing} of {len(src_nums)} numbers found unchanged in the translation."))
    else:
        checks.append(_check("numbers", "Numbers & dates preserved", None, "The document contains no numbers to check."))

    # 3) Script: output should actually be written in the target language's script
    if target in TARGET_SCRIPT:
        name, rx = TARGET_SCRIPT[target]
        letters = [c for _, t in pairs for c in t if c.isalpha()]
        if letters:
            ratio = sum(1 for c in letters if rx.match(c)) / len(letters)
            checks.append(_check("script", f"{name} script", max(0.0, min(100.0, (ratio - 0.5) / 0.4 * 100)),
                                 f"{round(ratio * 100)}% of the translated letters are in the {name} script."))
        else:
            checks.append(_check("script", f"{name} script", None, "No letters to check."))
    else:
        checks.append(_check("script", "Script check", None, f"Not applicable for {target} (Latin script)."))

    # 4) Formatting structure kept intact
    if structure and structure[1]:
        bad, total = structure
        checks.append(_check("structure", "Formatting preserved", 100 * (1 - bad / total),
                             f"{total - bad} of {total} mixed-format paragraphs kept their bold/italic styling."))

    # 5) The model's own opinion — weighted low, models flatter themselves
    if run.confidence is not None:
        checks.append(_check("model", "AI self-assessment", run.confidence, "Reported by the AI itself; treated as a weak signal."))

    weights = {"completeness": 35, "numbers": 25, "script": 20, "structure": 10, "model": 10}
    live = [(weights[c["key"]], c["score"]) for c in checks if c["score"] is not None]
    score = sum(w * s for w, s in live) / sum(w for w, _ in live) if live else 0
    score = min(SCORE_CAP, round(score))
    if run.retries:  # batches the model got wrong the first time: small, visible penalty
        score = max(0, score - min(5, run.retries))

    notes = list(run.issues)
    if run.detected and run.detected.casefold() == target.casefold():
        notes.insert(0, f"The document already appears to be written in {target}.")
        score = min(score, 50)
    if run.retries:
        notes.append(f"{run.retries} part(s) of the document had to be re-translated after an unreadable AI answer.")

    label = "High" if score >= 90 else "Good" if score >= 75 else "Fair" if score >= 60 else "Low"
    return {"score": score, "label": label, "checks": checks, "notes": notes[:8], "disclaimer": DISCLAIMER}
