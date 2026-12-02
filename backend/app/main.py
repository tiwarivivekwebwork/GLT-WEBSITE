from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from .config import BASE_DIR, settings
import logging
import threading

from .db import init_db
from .services import allocation
from . import pricing
from .logging_mw import ActivityMiddleware
from .security_mw import SecurityMiddleware
from .routers import account, admin, admin_accounts, admin_dispatch, admin_ops, advocate, auth, chat, customer, kyc, languages, logs, notifications, password, payments


def _start_sweeper() -> threading.Event:
    """Every ALLOC_SWEEP_SECONDS: expire offers nobody answered and re-offer the queue (so jobs keep moving even when nobody opens a page)."""
    stop = threading.Event()
    if settings.alloc_auto and settings.alloc_sweep_seconds:
        def loop():
            while not stop.wait(settings.alloc_sweep_seconds):
                try:
                    allocation.sweep()
                except Exception:  # noqa: BLE001
                    logging.getLogger("glt.alloc").exception("allocation sweep failed")
        threading.Thread(target=loop, name="glt-allocation-sweeper", daemon=True).start()
    return stop


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db()
    stop = _start_sweeper()
    print(f"[GLT] Gemini API key loaded: {'YES' if settings.gemini_keys else 'NO - add GEMINI_API_KEY to .env and restart'}")
    yield
    stop.set()


app = FastAPI(title="Global Legal Translations API", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware, allow_origins=settings.cors_origins, allow_credentials=True, allow_methods=["*"], allow_headers=["*"]
)


app.add_middleware(ActivityMiddleware)  # records every /api request (route, status, time) for admin → Logs
app.add_middleware(SecurityMiddleware)  # outermost: https redirect + security headers on every response


@app.exception_handler(RequestValidationError)
async def validation_handler(_, exc: RequestValidationError):
    # Turn FastAPI's technical validation list into one readable sentence the UI can show
    friendly = {"email": "Please enter a valid email address (for example name@example.com).",
                "password": "Your password must be at least 8 characters."}
    messages = []
    for e in exc.errors():
        field = str(e["loc"][-1]) if e["loc"] else ""
        messages.append(friendly.get(field) or f"{field}: {e['msg']}")
    return JSONResponse(status_code=422, content={"detail": " ".join(dict.fromkeys(messages)) or "Invalid request"})


for module in (auth, password, account, languages, customer, payments, advocate, kyc, admin, admin_accounts, admin_ops, admin_dispatch, notifications, chat, logs):
    app.include_router(module.router)


@app.get("/api/pricing")
def get_pricing():
    return {**pricing.catalogue(), "payment_required": settings.payment_required}


@app.get("/api/health")
def health():
    # Lets you verify setup from the browser (never exposes the key itself)
    return {"status": "ok", "gemini_configured": bool(settings.gemini_keys)}


# Optional: serve the built React app (frontend/dist) from the same server in production
DIST = BASE_DIR.parent / "frontend" / "dist"
if DIST.exists():
    app.mount("/assets", StaticFiles(directory=DIST / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    def spa(path: str):
        if path.startswith("api/"):  # unknown API routes must be JSON 404s, never the web page
            return JSONResponse(status_code=404, content={"detail": "Not Found"})
        file = (DIST / path).resolve()
        if path and file.is_file() and DIST.resolve() in file.parents:
            return FileResponse(file)
        return FileResponse(DIST / "index.html")
else:

    @app.get("/", include_in_schema=False)
    def frontend_not_built():
        return HTMLResponse(
            "<body style='font-family:system-ui;max-width:640px;margin:4rem auto;line-height:1.6'>"
            "<h2>GLT backend is running ✅</h2>"
            "<p>The website isn't served from this address yet. Pick one:</p>"
            "<ul><li><b>Dev mode:</b> in a second terminal run <code>cd frontend</code> → <code>npm run dev</code>, "
            "then open <a href='http://localhost:5173'>http://localhost:5173</a></li>"
            "<li><b>Single server:</b> run <code>npm run build</code> inside <code>frontend</code>, "
            "restart uvicorn, and this page becomes the website.</li></ul>"
            "<p>API docs: <a href='/docs'>/docs</a></p></body>"
        )
