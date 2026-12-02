import os
import secrets
from pathlib import Path

from dotenv import dotenv_values

BASE_DIR = Path(__file__).resolve().parent.parent


def _load_env_files() -> None:
    """Read project-root .env and backend/.env (backend wins). Only NON-EMPTY values count, so an empty
    `GEMINI_API_KEY=` in one file can never hide a real key in the other. Real environment variables win over files."""
    values: dict[str, str] = {}
    for path in (BASE_DIR.parent / ".env", BASE_DIR / ".env"):
        for key, value in dotenv_values(path).items():
            value = (value or "").strip().strip('"').strip("'").strip()
            if value:
                values[key] = value
    for key, value in values.items():
        if not os.environ.get(key):
            os.environ[key] = value


_load_env_files()

DATA_DIR = Path(os.getenv("DATA_DIR", BASE_DIR / "data"))
DATA_DIR.mkdir(parents=True, exist_ok=True)


def _jwt_secret() -> str:
    """Use JWT_SECRET if set; otherwise generate one once and keep it in the data folder."""
    configured = os.getenv("JWT_SECRET", "").strip()
    if configured and not configured.startswith("replace-this"):
        return configured
    file = DATA_DIR / "jwt_secret"
    if file.exists():
        return file.read_text().strip()
    generated = secrets.token_urlsafe(48)
    file.write_text(generated)
    return generated


def _flag(name: str, default: bool) -> bool:
    raw = os.getenv(name, "").strip().lower()
    return default if not raw else raw in ("1", "true", "yes", "on")


class Settings:
    mongodb_uri: str = os.getenv("MONGODB_URI", "mongodb://localhost:27017")
    mongodb_db: str = os.getenv("MONGODB_DB", "glt")
    jwt_secret: str = _jwt_secret()
    jwt_days: int = 7
    cors_origins: list[str] = [o.strip() for o in os.getenv("CORS_ORIGINS", "http://localhost:5173").split(",") if o.strip()]
    gemini_model: str = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")
    upload_dir: Path = DATA_DIR / "uploads"
    max_upload_bytes: int = 2 * 1024 * 1024 * 1024  # 2 GB (streamed to disk, never held in memory)
    pdf_compress_bytes: int = int(float(os.getenv("PDF_COMPRESS_MB", "500") or 500) * 1024 * 1024)  # PDFs larger than this are shrunk before translation
    max_proof_bytes: int = 15 * 1024 * 1024  # KYC documents
    # Dummy payments: no real money moves. Set PAYMENT_REQUIRED=false to let customers download without paying.
    payment_required: bool = os.getenv("PAYMENT_REQUIRED", "true").lower() in ("1", "true", "yes")
    # Advocate KYC: with auto-approve ON (prototype) a submission that passes all automated checks is verified at once.
    # For real use set KYC_AUTO_APPROVE=false and review submissions through the /api/admin endpoints (needs ADMIN_KEY).
    kyc_auto_approve: bool = os.getenv("KYC_AUTO_APPROVE", "true").lower() in ("1", "true", "yes")
    admin_key: str = os.getenv("ADMIN_KEY", "").strip()
    admin_session_seconds: int = 2 * 60 * 60  # an admin sign-in lasts 2 hours, then the key must be entered again

    # If MongoDB isn't running on THIS computer, start anyway with a temporary in-memory database (data is lost on restart).
    # Only ever applies to a localhost MONGODB_URI; set ALLOW_MEMORY_DB=false to make a missing database a hard error.
    allow_memory_db: bool = _flag("ALLOW_MEMORY_DB", True)

    # Sign-up e-mail verification: a 6-digit code is e-mailed (or printed in the backend terminal when SMTP isn't configured).
    email_verification: bool = _flag("EMAIL_VERIFICATION", True)
    verification_code_ttl: int = 10 * 60  # a code is valid for 10 minutes
    verification_resend_after: int = 60  # seconds between "send code" requests
    smtp_host: str = os.getenv("SMTP_HOST", "").strip()
    smtp_port: int = int(os.getenv("SMTP_PORT", "587") or 587)
    smtp_user: str = os.getenv("SMTP_USER", "").strip()
    smtp_password: str = os.getenv("SMTP_PASSWORD", "")
    smtp_from: str = os.getenv("SMTP_FROM", "").strip()  # e.g. "Global Legal Translations <no-reply@yourdomain.com>"
    smtp_security: str = os.getenv("SMTP_SECURITY", "starttls").strip().lower()  # starttls | ssl | none

    # Translation cache (Redis). Empty REDIS_URL = no cache. Cached text is encrypted and expires after CACHE_TTL_DAYS.
    redis_url: str = os.getenv("REDIS_URL", "").strip()
    cache_ttl_days: int = int(os.getenv("CACHE_TTL_DAYS", "7") or 7)

    # Activity logs (admin → Logs). Entries are deleted automatically after LOG_RETENTION_DAYS.
    log_retention_days: int = int(os.getenv("LOG_RETENTION_DAYS", "30") or 30)
    log_slow_ms: int = int(os.getenv("LOG_SLOW_MS", "2000") or 2000)      # a request slower than this is flagged "slow"
    log_to_file: bool = _flag("LOG_TO_FILE", False)                        # also write data/logs/glt-activity.log (rotating)
    # HTTPS: FORCE_HTTPS redirects http → https and (with the headers in security_mw.py) makes browsers insist on https.
    force_https: bool = _flag("FORCE_HTTPS", False)
    security_csp: bool = _flag("SECURITY_CSP", True)   # Content-Security-Policy header; set false if you embed the site elsewhere
    # Sign-in protection: this many wrong passwords for one account (or LOGIN_MAX_PER_IP from one address) in LOGIN_WINDOW_MINUTES = blocked.
    login_max_failures: int = int(os.getenv("LOGIN_MAX_FAILURES", "5") or 5)
    login_max_per_ip: int = int(os.getenv("LOGIN_MAX_PER_IP", "20") or 20)
    login_window_minutes: int = int(os.getenv("LOGIN_WINDOW_MINUTES", "15") or 15)
    # Admin sign-in. Named admin accounts (password + authenticator code) are the normal way in. ADMIN_KEY is the bootstrap / break-glass secret:
    # it creates the first super admin and, once one exists, key sign-in is OFF unless ADMIN_KEY_LOGIN=true (use that only to recover access).
    # Translator allocation (FIFO queue per category, fair workload spread)
    alloc_auto: bool = _flag("ALLOC_AUTO", True)                                              # false = old behaviour: a self-service job board only
    alloc_max_active: int = max(1, int(os.getenv("ALLOC_MAX_ACTIVE", "3") or 3))              # offered + in-progress jobs one translator may hold
    alloc_response_minutes: int = max(1, int(os.getenv("ALLOC_RESPONSE_MINUTES", "30") or 30))  # time to accept an offer before it goes to the next translator
    alloc_sweep_seconds: int = max(0, int(os.getenv("ALLOC_SWEEP_SECONDS", "60") or 0))       # how often the server checks for expired offers (0 = only when pages are used)
    admin_key_login: bool = _flag("ADMIN_KEY_LOGIN", False)
    admin_require_2fa: bool = _flag("ADMIN_REQUIRE_2FA", True)
    # Password reset by e-mail. PUBLIC_URL = the address customers use (https://glt.example.com): reset links are built from it, never
    # from the request's Host header (which an attacker controls). Without it, links are only built when e-mail is NOT configured (local testing).
    public_url: str = os.getenv("PUBLIC_URL", "").strip().rstrip("/")
    reset_token_minutes: int = int(os.getenv("RESET_TOKEN_MINUTES", "30") or 30)
    reset_max_per_hour: int = int(os.getenv("RESET_MAX_PER_HOUR", "3") or 3)          # reset e-mails per account per hour
    reset_max_per_ip_hour: int = int(os.getenv("RESET_MAX_PER_IP_HOUR", "10") or 10)  # reset requests per address per hour
    # Only trust X-Forwarded-For when the app really sits behind your own reverse proxy (otherwise anyone could fake it).
    trust_proxy: bool = _flag("TRUST_PROXY", False)

    @property
    def gemini_keys(self) -> list[str]:
        return [k.strip() for k in (os.getenv("GEMINI_API_KEY"), os.getenv("GEMINI_API_KEY_2")) if k and k.strip() and not k.startswith("your-")]


settings = Settings()
