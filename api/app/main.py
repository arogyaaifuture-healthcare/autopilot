from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text

from .config import settings
from .db import Base, engine
from .routes import account, admin, auth, automation, billing, core, manage, ops, public, studio, tools


@asynccontextmanager
async def lifespan(_):
    weak = settings.jwt_secret in ("", "change-me") or len(settings.jwt_secret) < 32 or not settings.fernet_key
    if weak and not settings.allow_insecure_dev:
        raise RuntimeError("Set a JWT_SECRET (32+ chars) and FERNET_KEY in .env (see README), or ALLOW_INSECURE_DEV=true for local dev only.")
    if settings.dev_auto_verify and settings.cookie_secure:
        raise RuntimeError("DEV_AUTO_VERIFY must be off in production (COOKIE_SECURE=true).")
    if settings.auto_create_tables:
        async with engine.begin() as conn:
            if conn.dialect.name == "postgresql":
                await conn.execute(text("SELECT pg_advisory_xact_lock(610274117)"))
            await conn.run_sync(Base.metadata.create_all)
    yield


import json
import logging
import time

from fastapi import Request


class _Json(logging.Formatter):
    def format(self, r):
        d = {"t": self.formatTime(r), "level": r.levelname, "logger": r.name, "msg": r.getMessage()}
        if r.exc_info:
            d["exc"] = self.formatException(r.exc_info)
        return json.dumps(d, ensure_ascii=False)


def _setup_logging():
    h = logging.StreamHandler()
    h.setFormatter(_Json() if settings.log_json else logging.Formatter("%(asctime)s %(levelname)s %(name)s %(message)s"))
    root = logging.getLogger()
    root.handlers[:] = [h]
    root.setLevel(logging.INFO)
    logging.getLogger("httpx").setLevel(logging.WARNING)     # request URLs can contain tokens
    if settings.sentry_dsn:
        try:
            import sentry_sdk
            sentry_sdk.init(dsn=settings.sentry_dsn, traces_sample_rate=0.05, send_default_pii=False)
        except ImportError:
            logging.getLogger("startup").warning("SENTRY_DSN is set but sentry-sdk is not installed")


_setup_logging()
app = FastAPI(title=f"{settings.app_name} API", lifespan=lifespan)


@app.middleware("http")
async def observe(request: Request, call_next):
    t0 = time.perf_counter()
    status = 500
    try:
        response = await call_next(request)
        status = response.status_code
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "same-origin")
        return response
    finally:
        route = getattr(request.scope.get("route"), "path", "unmatched")
        ops.record(request.method, route, status, time.perf_counter() - t0)


@app.middleware("http")
async def same_origin_writes(request: Request, call_next):
    """A signed-in browser may only change things from our own site (the cookie alone is not proof: sibling subdomains send it too)."""
    origin = request.headers.get("origin")
    if request.method not in ("GET", "HEAD", "OPTIONS") and origin and "session" in request.cookies \
            and origin.rstrip("/") not in (settings.web_url.rstrip("/"), settings.api_url.rstrip("/")):
        return JSONResponse({"detail": "This request came from another site."}, status_code=403)
    return await call_next(request)


app.add_middleware(CORSMiddleware, allow_origins=[settings.web_url], allow_credentials=True,
                   allow_methods=["*"], allow_headers=["*"])
app.include_router(auth.router)
app.include_router(core.router)
app.include_router(studio.router)
app.include_router(billing.router)
app.include_router(manage.router)
app.include_router(tools.router)
app.include_router(account.router)
app.include_router(public.router)
app.include_router(automation.router)
app.include_router(ops.router)
app.include_router(admin.router)


