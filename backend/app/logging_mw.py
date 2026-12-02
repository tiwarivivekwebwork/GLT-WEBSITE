"""Records every API request (route, status, duration, who) in the activity log. Pure ASGI middleware: it adds a few
milliseconds and never changes a request or a response."""
import time

import jwt
from starlette.concurrency import run_in_threadpool

from .config import settings
from .services import activity

SKIP_EXACT = {"/api/health"}
SKIP_PREFIX = ("/api/admin/logs",)   # looking at the logs must not fill the logs


def _client_ip(scope) -> str | None:
    if settings.trust_proxy:
        for k, v in scope.get("headers", []):
            if k == b"x-forwarded-for":
                return v.decode("latin-1").split(",")[0].strip() or None
    client = scope.get("client")
    return client[0] if client else None


def _who(scope) -> tuple[str | None, str | None]:
    """(user id, role) from the bearer token, without touching the database. Admin sessions are signed with another secret."""
    for k, v in scope.get("headers", []):
        if k == b"authorization" and v[:7].lower() == b"bearer ":
            try:
                p = jwt.decode(v[7:].decode("latin-1"), settings.jwt_secret, algorithms=["HS256"])
                return p.get("sub"), p.get("role")
            except jwt.PyJWTError:
                return None, ("admin?" if scope.get("path", "").startswith("/api/admin") else None)
    return None, None


class ActivityMiddleware:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        path = scope.get("path", "")
        if scope["type"] != "http" or not path.startswith("/api/") or path in SKIP_EXACT or path.startswith(SKIP_PREFIX):
            return await self.app(scope, receive, send)
        started = time.perf_counter()
        status = 500
        failure: BaseException | None = None

        async def send_wrapper(message):
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
            await send(message)

        try:
            await self.app(scope, receive, send_wrapper)
        except BaseException as exc:  # noqa: BLE001 - recorded, then re-raised untouched
            failure = exc
            raise
        finally:
            ms = (time.perf_counter() - started) * 1000
            route = scope.get("route")
            template = getattr(route, "path", None) or path       # "/api/customer/requests/{request_id}/text", not the real id
            user, role = _who(scope)
            level = "error" if status >= 500 else "warn" if status >= 400 else "info"
            meta = {"slow": True} if ms >= settings.log_slow_ms else {}
            if failure is not None:
                level = "error"
                meta.update(activity.describe_exception(failure))
            if meta.get("slow") and level == "info":
                level = "warn"
            is_auth = template.startswith(("/api/auth", "/api/admin/login", "/api/admin/auth"))
            kind = "error" if failure is not None else "auth" if is_auth else "security" if status in (401, 403, 429) else "request"  # refused access = a security event
            if kind == "security":
                meta["event"] = "access_denied" if status != 429 else "rate_limited"
            await run_in_threadpool(
                lambda: activity.log(kind, f"{scope.get('method', '')} {template} → {status}", level,
                                     user=user, role=role, ip=_client_ip(scope), method=scope.get("method"), path=template, status=status, ms=ms, **meta))
