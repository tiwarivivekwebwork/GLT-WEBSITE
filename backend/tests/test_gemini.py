import json, os, sys, tempfile
os.environ.setdefault("DATA_DIR", tempfile.mkdtemp())
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import pytest
import app.services.gemini as G


class Resp:
    def __init__(self, status, body):
        self.status_code, self._b = status, body
        self.content = b"x"
    def json(self):
        return self._b


OK = {"candidates": [{"content": {"parts": [{"text": "hello"}]}}]}
QUOTA = {"error": {"message": "You exceeded your current quota. Please retry in 12.18s.", "details": [{"retryDelay": "12s"}]}}


def test_waits_as_google_asks_then_succeeds(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "k1")
    monkeypatch.delenv("GEMINI_API_KEY_2", raising=False)
    sleeps, replies = [], [Resp(429, QUOTA), Resp(429, QUOTA), Resp(200, OK)]
    monkeypatch.setattr(G.httpx, "post", lambda *a, **k: replies.pop(0))
    monkeypatch.setattr(G.time, "sleep", sleeps.append)
    assert G.generate("s", [{"role": "user", "parts": [{"text": "x"}]}], {}) == "hello"
    assert sleeps == [13.0, 13.0]  # 12s asked by Google + 1s margin


def test_gives_friendly_error_when_quota_is_really_gone(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "k1")
    monkeypatch.setattr(G.httpx, "post", lambda *a, **k: Resp(429, {"error": {"message": "quota. retry in 3600s"}}))
    monkeypatch.setattr(G.time, "sleep", lambda s: None)
    with pytest.raises(RuntimeError, match="rate/usage limit"):
        G.generate("s", [{"role": "user", "parts": [{"text": "x"}]}], {})


def test_second_key_used_without_waiting(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "k1")
    monkeypatch.setenv("GEMINI_API_KEY_2", "k2")
    sleeps = []
    monkeypatch.setattr(G.time, "sleep", sleeps.append)
    monkeypatch.setattr(G.httpx, "post", lambda url, params, **k: Resp(429, QUOTA) if params["key"] == "k1" else Resp(200, OK))
    assert G.generate("s", [{"role": "user", "parts": [{"text": "x"}]}], {}) == "hello"
    assert sleeps == []


def test_switches_model_when_google_retires_it(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "k1"); monkeypatch.delenv("GEMINI_API_KEY_2", raising=False)
    monkeypatch.setitem(G._state, "model", None)
    used = []
    GONE = {"error": {"message": "This model models/gemini-2.5-flash is no longer available to new users. Please update your code to use models/gemini-3.8-flash"}}
    def post(url, params, **k):
        used.append(url.split("/models/")[1].split(":")[0])
        return Resp(404, GONE) if used[-1] == G.settings.gemini_model else Resp(200, OK)
    models = {"models": [{"name": "models/gemini-2.5-flash", "supportedGenerationMethods": ["generateContent"]},
                         {"name": "models/gemini-3.8-flash", "supportedGenerationMethods": ["generateContent"]},
                         {"name": "models/gemini-3.9-flash-lite", "supportedGenerationMethods": ["generateContent"]},
                         {"name": "models/gemini-3.8-flash-image", "supportedGenerationMethods": ["generateContent"]},
                         {"name": "models/gemini-embedding-001", "supportedGenerationMethods": ["embedContent"]}]}
    monkeypatch.setattr(G.httpx, "post", post)
    monkeypatch.setattr(G.httpx, "get", lambda *a, **k: Resp(200, models))
    assert G.generate("s", [{"role": "user", "parts": [{"text": "x"}]}], {}) == "hello"
    assert used == [G.settings.gemini_model, "gemini-3.8-flash"] and G.current_model() == "gemini-3.8-flash"
    used.clear(); G.generate("s", [{"role": "user", "parts": [{"text": "x"}]}], {})
    assert used == ["gemini-3.8-flash"]            # remembered: no wasted failing call next time
    monkeypatch.setitem(G._state, "model", None)


def test_unrelated_errors_do_not_trigger_model_switch(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "k1"); monkeypatch.setitem(G._state, "model", None)
    called = []
    monkeypatch.setattr(G.httpx, "get", lambda *a, **k: called.append(1) or Resp(200, {"models": []}))
    monkeypatch.setattr(G.httpx, "post", lambda *a, **k: Resp(400, {"error": {"message": "API key not valid. Please pass a valid API key."}}))
    with pytest.raises(RuntimeError, match="API key not valid"):
        G.generate("s", [{"role": "user", "parts": [{"text": "x"}]}], {})
    assert called == [] and G.current_model() == G.settings.gemini_model
