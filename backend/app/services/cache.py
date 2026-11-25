"""Redis cache for translated segments: the same sentence (a heading, a standard clause, a repeated paragraph) is only ever paid
for once. A cache hit costs no AI tokens at all, which is the biggest saving after choosing a Flash model.

Privacy: legal text is sensitive, so nothing readable is stored. The cache KEY is a keyed hash (HMAC) of language + text, and the
VALUE is encrypted (Fernet) with a key derived from the app secret, then expires after CACHE_TTL_DAYS. Someone with only
read access to Redis sees random bytes. Never cached: anything the customer did not upload for translation.

Redis is optional: with no REDIS_URL, or when Redis is unreachable, every function degrades to "nothing cached" and the app works
exactly as before (the failure is logged once and retried after a minute — it can never break a translation).
"""
import base64
import hashlib
import hmac
import json
import logging
import threading
import time

from ..config import settings

log = logging.getLogger("glt.cache")
PREFIX = "glt:tr:v1:"
RETRY_AFTER = 60  # seconds to wait before trying a Redis that was down

_client = None
_down_until = 0.0
_lock = threading.Lock()
_stats = {"hits": 0, "misses": 0, "stored": 0, "errors": 0}


def enabled() -> bool:
    return bool(settings.redis_url)


def _redis():
    """A connected client, or None (cache off / Redis down)."""
    global _client, _down_until
    if not enabled():
        return None
    if _client is not None:
        return _client
    if time.time() < _down_until:
        return None
    with _lock:
        if _client is not None:
            return _client
        try:
            import redis

            c = redis.Redis.from_url(settings.redis_url, socket_timeout=1.5, socket_connect_timeout=1.5, health_check_interval=30)
            c.ping()
            _client = c
            log.info("Translation cache: connected to Redis")
        except Exception as err:  # noqa: BLE001 - redis missing, refused, auth failed…
            _down_until = time.time() + RETRY_AFTER
            _stats["errors"] += 1
            log.warning("Translation cache unavailable (%s). Continuing without it.", err.__class__.__name__)
    return _client


def _fernet():
    from cryptography.fernet import Fernet

    return Fernet(base64.urlsafe_b64encode(hashlib.sha256(f"glt-cache|{settings.jwt_secret}".encode()).digest()))


def make_key(model: str, target: str, source: str, text: str) -> str:
    raw = "\x1f".join((model, target.lower(), source.lower(), text))  # a different model may translate differently: it gets its own entries
    return PREFIX + hmac.new(settings.jwt_secret.encode(), raw.encode(), hashlib.sha256).hexdigest()


def get_many(keys: list[str]) -> dict[str, dict]:
    """{key: {"t": translation, "c": confidence}} for the keys found. Empty when the cache is off or down."""
    c = _redis()
    if not c or not keys:
        return {}
    try:
        values = c.mget(keys)
        f = _fernet()
        out: dict[str, dict] = {}
        for k, v in zip(keys, values):
            if v is None:
                _stats["misses"] += 1
                continue
            try:
                out[k] = json.loads(f.decrypt(v))
                _stats["hits"] += 1
            except Exception:  # noqa: BLE001 - tampered / key changed: treat as a miss
                _stats["misses"] += 1
        return out
    except Exception as err:  # noqa: BLE001
        _mark_down(err)
        return {}


def set_many(items: dict[str, dict]) -> None:
    c = _redis()
    if not c or not items:
        return
    try:
        f = _fernet()
        ttl = max(1, settings.cache_ttl_days) * 86400
        pipe = c.pipeline()
        for k, v in items.items():
            pipe.set(k, f.encrypt(json.dumps(v, ensure_ascii=False).encode()), ex=ttl)
        pipe.execute()
        _stats["stored"] += len(items)
    except Exception as err:  # noqa: BLE001
        _mark_down(err)


def _mark_down(err: Exception) -> None:
    global _client, _down_until
    _client, _down_until = None, time.time() + RETRY_AFTER
    _stats["errors"] += 1
    log.warning("Translation cache error (%s). Skipping the cache for a minute.", err.__class__.__name__)


def status() -> dict:
    """For admin → Logs → System."""
    state = "off" if not enabled() else "connected" if _client is not None else "unavailable"
    return {"backend": "redis" if enabled() else "none", "state": state, **_stats, "ttl_days": settings.cache_ttl_days}
