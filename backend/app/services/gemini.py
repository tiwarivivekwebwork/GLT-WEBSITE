"""Shared Gemini REST helper: key fallback, retry on temporary errors, and automatic model recovery.

If Google retires or restricts the configured model (e.g. "gemini-2.5-flash is no longer available to new users"), the
helper asks Google which models this API key can use, switches to the newest Flash model and remembers it until restart.
You can also pin a model yourself with GEMINI_MODEL in .env.
"""
import logging
import re
import time

import httpx

from ..config import settings
from . import usage

log = logging.getLogger("glt.gemini")
API_ROOT = "https://generativelanguage.googleapis.com/v1beta"
RETRY_STATUS = {429, 500, 502, 503, 504}
MODEL_UNAVAILABLE = re.compile(r"no longer available|not found|is not supported|deprecated|retired|unsupported model|not available to new users", re.I)
_state: dict = {"model": None}  # model chosen by auto-recovery (None = use GEMINI_MODEL from .env)


class NotConfiguredError(Exception):
    """No Gemini key set in .env."""


class GeminiError(RuntimeError):
    def __init__(self, message: str, status: int | None = None, retry_after: float | None = None):
        super().__init__(message)
        self.status = status
        self.retry_after = retry_after


def current_model() -> str:
    return _state["model"] or settings.gemini_model


def _retry_after(error: dict) -> float | None:
    """Google says how long to wait, either as RetryInfo ("12s") or inside the message ("retry in 12.18s")."""
    for detail in error.get("details", []) or []:
        match = re.match(r"^([\d.]+)s$", str(detail.get("retryDelay", "")))
        if match:
            return float(match.group(1))
    match = re.search(r"retry in ([\d.]+)\s*s", str(error.get("message", "")), re.I)
    return float(match.group(1)) if match else None


# ---------- picking a working model ----------
_SKIP_STRICT = ("lite", "image", "tts", "live", "audio", "embedding", "preview", "exp", "thinking", "native", "robotics", "computer", "vision", "gemma", "learnlm", "aqa")
_SKIP_LOOSE = ("image", "tts", "live", "audio", "embedding", "native", "robotics", "computer", "vision", "gemma", "learnlm", "aqa")


def _discover_model(key: str) -> str | None:
    """Newest Flash model this key may use for generateContent (stable ones first, then lite/preview as a last resort)."""
    try:
        resp = httpx.get(f"{API_ROOT}/models", params={"key": key, "pageSize": 200}, timeout=30)
        models = resp.json().get("models", []) if resp.status_code < 400 else []
    except (httpx.HTTPError, ValueError):
        return None
    for skip in (_SKIP_STRICT, _SKIP_LOOSE):
        found = []
        for m in models:
            name = str(m.get("name", "")).removeprefix("models/")
            if "generateContent" not in m.get("supportedGenerationMethods", []) or "flash" not in name or any(s in name for s in skip):
                continue
            version = re.search(r"gemini-(\d+(?:\.\d+)*)-flash", name)
            if version:
                found.append((tuple(int(x) for x in version.group(1).split(".")), name))
        if found:
            return max(found)[1]
    return None


# ---------- one request ----------
def _call(key: str, model: str, system: str, contents: list[dict], generation_config: dict) -> str:
    cfg = dict(generation_config)
    budget = cfg.pop("_thinking_budget", None)  # internal hint from translate.py: extra "thinking" tokens for hard text, none for easy text
    if "2.5-flash" in model:
        cfg.setdefault("thinkingConfig", {"thinkingBudget": budget or 0})  # 0 = faster and cheaper; only complex text gets a budget
    try:
        resp = httpx.post(
            f"{API_ROOT}/models/{model}:generateContent",
            params={"key": key},
            json={"systemInstruction": {"parts": [{"text": system}]}, "contents": contents, "generationConfig": cfg},
            timeout=240,
        )
    except httpx.HTTPError as err:
        raise GeminiError(f"Could not reach Gemini ({err.__class__.__name__})", status=503)
    data = resp.json() if resp.content else {}
    if resp.status_code >= 400:
        err = data.get("error", {}) if isinstance(data, dict) else {}
        raise GeminiError(err.get("message") or f"Gemini request failed (HTTP {resp.status_code})", resp.status_code, _retry_after(err))
    meta = data.get("usageMetadata") or {}
    if meta:  # the real token counts, for the Logs page and for choosing the effort per document
        usage.record(meta.get("promptTokenCount", 0), (meta.get("candidatesTokenCount", 0) or 0) + (meta.get("thoughtsTokenCount", 0) or 0))
    candidate = (data.get("candidates") or [{}])[0]
    text = "".join(p.get("text", "") for p in candidate.get("content", {}).get("parts", [])).strip()
    if not meta and text:  # the API gave no counts: record an ESTIMATE, clearly flagged, instead of silently counting zero
        sent = system + "".join(part.get("text", "") for c in contents for part in c.get("parts", []) if isinstance(part, dict))
        usage.record(usage.estimate_tokens(sent), usage.estimate_tokens(text), estimated=True)
    if not text:
        reason = f" (finishReason: {candidate['finishReason']})" if candidate.get("finishReason") else ""
        raise GeminiError(f"Gemini returned an empty reply{reason}. Please try again.")
    return text


def _call_recovering(key: str, system: str, contents: list[dict], generation_config: dict) -> str:
    model = current_model()
    try:
        return _call(key, model, system, contents, generation_config)
    except GeminiError as err:
        if err.status == 429 or not MODEL_UNAVAILABLE.search(str(err)):
            raise
        replacement = _discover_model(key)
        if not replacement or replacement == model:
            raise
        log.warning("Model '%s' is unavailable (%s). Switching to '%s'.", model, err, replacement)
        _state["model"] = replacement
        return _call(key, replacement, system, contents, generation_config)


MAX_ROUNDS = 6
MAX_WAIT_SECONDS = 75  # a longer wait means the quota is used up (e.g. daily limit) — retrying would just hang


def generate(system: str, contents: list[dict], generation_config: dict) -> str:
    keys = settings.gemini_keys
    if not keys:
        raise NotConfiguredError()
    last: GeminiError | None = None
    for round_ in range(MAX_ROUNDS):
        waits: list[float] = []
        for i, key in enumerate(keys):
            try:
                return _call_recovering(key, system, contents, generation_config)
            except GeminiError as err:
                last = err
                if err.status in RETRY_STATUS:
                    waits.append(err.retry_after if err.retry_after else 3.0 * (round_ + 1))
                log.warning("Gemini key #%d failed (%s)", i + 1, err)
        # every key failed this round: wait only if at least one failure was temporary
        if not waits or min(waits) > MAX_WAIT_SECONDS or round_ == MAX_ROUNDS - 1:
            break
        wait = min(waits) + 1
        log.warning("Rate limit hit; waiting %.0fs before retrying (attempt %d/%d)…", wait, round_ + 2, MAX_ROUNDS)
        time.sleep(wait)

    if last is not None and last.status == 429:
        raise RuntimeError(
            f"Gemini's rate/usage limit was reached (free keys allow only a few requests per minute and per day for "
            f"{current_model()}). Wait a minute and upload again, add a second key as GEMINI_API_KEY_2, set "
            f"GEMINI_MODEL=gemini-2.5-flash-lite in .env (higher free limits), or enable billing on your Google key."
        )
    raise RuntimeError(f"Request failed on all configured Gemini keys: {last}")
