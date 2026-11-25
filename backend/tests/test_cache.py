"""Redis translation cache: repeated text costs no AI tokens; what is stored is encrypted; Redis problems never break a translation."""
import io
import fakeredis
import pytest
from docx import Document
from conftest import DOCX, fake_generate, get_request, register
import app.services.translate as T
from app.config import settings
from app.services import cache

PARA = "The tenant shall pay the monthly rent on the first day of every month without any delay or deduction whatsoever."


def doc(n=6):
    d = Document()
    for i in range(n):
        d.add_paragraph(f"{PARA} Clause number {i}.")
    b = io.BytesIO(); d.save(b); return b.getvalue()


def up(client, H, data, target="French"):
    return client.post("/api/customer/requests", headers=H, data={"target_language": target}, files={"document": ("a.docx", io.BytesIO(data), DOCX)})


@pytest.fixture
def redis_on(monkeypatch):
    r = fakeredis.FakeRedis()
    monkeypatch.setattr(settings, "redis_url", "redis://fake")
    monkeypatch.setattr(cache, "_client", r)
    monkeypatch.setitem(cache._stats, "hits", 0)
    return r


@pytest.fixture
def calls(monkeypatch):
    seen = []
    def spy(system, contents, cfg):
        seen.append(1)
        return fake_generate(system, contents, cfg)
    monkeypatch.setattr(T, "generate", spy)
    return seen


def test_second_upload_is_served_from_cache(client, redis_on, calls):
    C, _ = register(client, "customer")
    first = get_request(client, C, up(client, C, doc()).json()["request"]["id"])
    n = len(calls)
    assert n >= 1 and first["tokens"] > 0
    second = get_request(client, C, up(client, C, doc()).json()["request"]["id"])
    assert len(calls) == n                     # the AI was not called again
    assert second["status"] == "completed" and second["tokens"] == 0
    assert second["source_language"] == first["source_language"]
    assert cache.status()["hits"] > 0 and cache.status()["state"] == "connected"
    a = client.get(f"/api/customer/requests/{first['id']}/text", headers=C).json()
    b = client.get(f"/api/customer/requests/{second['id']}/text", headers=C).json()
    assert a["text"] == b["text"]              # same translation either way


def test_other_language_is_a_miss(client, redis_on, calls):
    C, _ = register(client, "customer")
    get_request(client, C, up(client, C, doc(), "French").json()["request"]["id"])
    n = len(calls)
    get_request(client, C, up(client, C, doc(), "German").json()["request"]["id"])
    assert len(calls) > n


def test_cache_holds_no_readable_text(client, redis_on, calls):
    C, _ = register(client, "customer")
    get_request(client, C, up(client, C, doc()).json()["request"]["id"])
    keys = redis_on.keys("*")
    assert keys and all(k.decode().startswith("glt:tr:v1:") for k in keys)
    blob = b" ".join(k + redis_on.get(k) for k in keys)
    assert b"tenant" not in blob and b"rent" not in blob and b"TR " not in blob   # neither the source nor the translation is readable
    assert all(0 < redis_on.ttl(k) <= settings.cache_ttl_days * 86400 for k in keys)


def test_tampered_entry_is_ignored(client, redis_on, calls):
    C, _ = register(client, "customer")
    get_request(client, C, up(client, C, doc()).json()["request"]["id"])
    for k in redis_on.keys("*"):
        redis_on.set(k, b"garbage")
    n = len(calls)
    assert get_request(client, C, up(client, C, doc()).json()["request"]["id"])["status"] == "completed"
    assert len(calls) > n


def test_redis_down_never_breaks_translation(client, monkeypatch, calls):
    monkeypatch.setattr(settings, "redis_url", "redis://127.0.0.1:1/0")      # nothing listens there
    monkeypatch.setattr(cache, "_client", None)
    monkeypatch.setattr(cache, "_down_until", 0.0)
    C, _ = register(client, "customer")
    row = get_request(client, C, up(client, C, doc()).json()["request"]["id"])
    assert row["status"] == "completed" and row["tokens"] > 0
    assert cache.status()["state"] == "unavailable"


def test_cache_is_off_without_redis_url(client, calls):
    assert cache.status()["backend"] == "none"
    C, _ = register(client, "customer")
    get_request(client, C, up(client, C, doc()).json()["request"]["id"])
    n = len(calls)
    get_request(client, C, up(client, C, doc()).json()["request"]["id"])
    assert len(calls) == 2 * n


# ---- against a REAL Redis server (skipped when none is reachable; CI/dev: `redis-server --port 6390` or set REDIS_TEST_URL) ----
import os
import socket


def _real_redis_url():
    url = os.environ.get("REDIS_TEST_URL", "redis://127.0.0.1:6390/0")
    host, port = url.split("//")[1].split("/")[0].rsplit(":", 1)
    try:
        socket.create_connection((host, int(port)), timeout=0.5).close()
        return url
    except OSError:
        return None


@pytest.mark.skipif(_real_redis_url() is None, reason="no real Redis server reachable")
def test_real_redis_roundtrip_encryption_and_ttl(monkeypatch):
    import redis
    url = _real_redis_url()
    monkeypatch.setattr(settings, "redis_url", url)
    monkeypatch.setattr(cache, "_client", None)
    monkeypatch.setattr(cache, "_down_until", 0.0)
    raw = redis.Redis.from_url(url)
    raw.flushdb()
    k = cache.make_key("m", "French", "English", "Confidential clause")
    cache.set_many({k: {"t": "Clause confidentielle", "c": 0.9}})
    assert cache.get_many([k])[k]["t"] == "Clause confidentielle" and cache.status()["state"] == "connected"
    stored = raw.get(k)
    assert b"confidentielle" not in stored and b"Confidential" not in stored             # only ciphertext is in Redis
    assert all(b"Confidential" not in key for key in raw.keys("*"))                      # and the key is a hash, not the text
    ttl = raw.ttl(k)
    assert 0 < ttl <= settings.cache_ttl_days * 86400
    raw.flushdb()


@pytest.mark.skipif(_real_redis_url() is None, reason="no real Redis server reachable")
def test_real_redis_serves_second_upload_end_to_end(client, monkeypatch, calls):
    import redis
    url = _real_redis_url()
    monkeypatch.setattr(settings, "redis_url", url)
    monkeypatch.setattr(cache, "_client", None)
    monkeypatch.setattr(cache, "_down_until", 0.0)
    redis.Redis.from_url(url).flushdb()
    C, _ = register(client, "customer")
    first = get_request(client, C, up(client, C, doc()).json()["request"]["id"])
    n = len(calls)
    second = get_request(client, C, up(client, C, doc()).json()["request"]["id"])
    assert n >= 1 and len(calls) == n and second["tokens"] == 0 and first["tokens"] > 0        # second run: zero AI calls, zero tokens
    assert redis.Redis.from_url(url).dbsize() > 0 and cache.status()["state"] == "connected"
    redis.Redis.from_url(url).flushdb()
