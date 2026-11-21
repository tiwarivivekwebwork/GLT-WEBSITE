"""HTTPS enforcement and security headers for every response. Pure ASGI (no body buffering, negligible cost).

* FORCE_HTTPS=true  → plain-http requests are redirected (308) to https. Behind a reverse proxy that terminates TLS, set
  TRUST_PROXY=true so X-Forwarded-Proto is believed; /api/health stays reachable over http for container health checks.
* HSTS is sent on https responses, telling browsers to never use http for this site again.
* The other headers stop content sniffing, clickjacking and referrer leaks; /api/* responses are never cached by browsers/proxies.
* A Content-Security-Policy restricts where scripts, styles and data may come from (set SECURITY_CSP=false to switch it off).
"""
import hashlib
import base64
import re

from .config import BASE_DIR, settings

HEALTH = "/api/health"
NO_CSP_PREFIX = ("/api", "/docs", "/redoc", "/openapi.json")   # Swagger UI loads scripts from a CDN; the API returns JSON, not pages
INLINE_SCRIPT = re.compile(r"<script(?![^>]*\bsrc=)[^>]*>(.*?)</script>", re.S | re.I)


def _inline_script_hashes() -> str:
    """index.html has one small inline script (it applies the saved light/dark theme before the page paints). Allow exactly that
    script by hash instead of allowing all inline scripts."""
    try:
        html = (BASE_DIR.parent / "frontend" / "dist" / "index.html").read_text(encoding="utf-8")
    except OSError:
        return ""
    return " ".join(f"'sha256-{base64.b64encode(hashlib.sha256(body.encode()).digest()).decode()}'" for body in INLINE_SCRIPT.findall(html) if body.strip())


def build_csp() -> str:
    return "; ".join([
        "default-src 'self'",
        f"script-src 'self' {_inline_script_hashes()}".strip(),
        "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com",
        "font-src 'self' https://fonts.gstatic.com data:",
        "img-src 'self' data: blob:",
        "connect-src 'self'",
        "object-src 'self' blob:",       # the admin opens uploaded ID documents (PDF / image) from a blob: address
        "frame-src 'self' blob:",
        "worker-src 'self' blob:",
        "base-uri 'self'", "form-action 'self'", "frame-ancestors 'none'",
    ])


def is_https(scope) -> bool:
    if scope.get("scheme") in ("https", "wss"):
        return True
    if settings.trust_proxy:
        for k, v in scope.get("headers", []):
            if k == b"x-forwarded-proto":
                return v.decode("latin-1").split(",")[0].strip().lower() == "https"
    return False


class SecurityMiddleware:
    def __init__(self, app):
        self.app = app
        self.csp = build_csp().encode() if settings.security_csp else None

    async def __call__(self, scope, receive, send):
        if scope["type"] not in ("http", "websocket"):
            return await self.app(scope, receive, send)
        path = scope.get("path", "")
        https = is_https(scope)

        if scope["type"] == "http" and settings.force_https and not https and path != HEALTH:
            host = next((v.decode("latin-1") for k, v in scope.get("headers", []) if k == b"host"), "")
            query = scope.get("query_string", b"").decode("latin-1")
            location = f"https://{host}{path}" + (f"?{query}" if query else "")
            await send({"type": "http.response.start", "status": 308, "headers": [(b"location", location.encode("latin-1")), (b"content-length", b"0")]})
            return await send({"type": "http.response.body", "body": b""})

        async def send_wrapper(message):
            if message["type"] == "http.response.start":
                headers = message.setdefault("headers", [])
                present = {k.lower() for k, _ in headers}

                def add(name: bytes, value: bytes):
                    if name not in present:
                        headers.append((name, value))

                add(b"x-content-type-options", b"nosniff")
                add(b"x-frame-options", b"DENY")
                add(b"referrer-policy", b"strict-origin-when-cross-origin")
                add(b"permissions-policy", b"camera=(), microphone=(), geolocation=(), payment=(), usb=()")
                add(b"cross-origin-opener-policy", b"same-origin")
                if https:
                    add(b"strict-transport-security", b"max-age=31536000; includeSubDomains")
                if path.startswith("/api"):
                    add(b"cache-control", b"no-store")  # personal data and documents must not linger in browser or proxy caches
                if self.csp and not path.startswith(NO_CSP_PREFIX):
                    add(b"content-security-policy", self.csp)
            await send(message)

        await self.app(scope, receive, send_wrapper)
