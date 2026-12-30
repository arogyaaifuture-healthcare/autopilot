"""Health, readiness and Prometheus metrics. /health = process is up. /ready = database and Redis answer. /metrics = request + queue stats."""
import time

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import PlainTextResponse
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from ..config import settings
from ..db import get_db
from ..deps import _redis
from ..models import Job

router = APIRouter(tags=["ops"])
BUCKETS = (0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10)
_req: dict = {}          # (method, route, status) -> count
_lat: dict = {}          # route -> [bucket counts..., +Inf, sum]


def record(method: str, route: str, status: int, seconds: float) -> None:
    _req[(method, route, status)] = _req.get((method, route, status), 0) + 1
    h = _lat.setdefault(route, [0] * (len(BUCKETS) + 2))
    for i, b in enumerate(BUCKETS):
        if seconds <= b:
            h[i] += 1
    h[len(BUCKETS)] += 1
    h[len(BUCKETS) + 1] += seconds


@router.get("/health")
async def health():
    return {"ok": True}


@router.get("/health/worker")
async def worker_health():
    """For the outside uptime check: a dead worker cannot report itself."""
    try:
        alive = await _redis.get("worker:alive")
    except Exception:
        alive = None
    if not alive:
        raise HTTPException(503, "no worker is running")
    return {"ok": True}


@router.get("/ready")
async def ready(db: AsyncSession = Depends(get_db)):
    try:
        await db.execute(text("SELECT 1"))
        await _redis.ping()
    except Exception:
        raise HTTPException(503, "not ready")
    return {"ok": True}


@router.get("/metrics", response_class=PlainTextResponse)
async def metrics(request: Request, db: AsyncSession = Depends(get_db)):
    if settings.metrics_token and request.headers.get("authorization") != f"Bearer {settings.metrics_token}":
        raise HTTPException(401)
    out = ["# TYPE http_requests_total counter"]
    out += [f'http_requests_total{{method="{m}",route="{r}",status="{s}"}} {n}' for (m, r, s), n in sorted(_req.items())]
    out.append("# TYPE http_request_seconds histogram")
    for route, h in sorted(_lat.items()):
        for i, b in enumerate(BUCKETS):
            out.append(f'http_request_seconds_bucket{{route="{route}",le="{b}"}} {h[i]}')
        out.append(f'http_request_seconds_bucket{{route="{route}",le="+Inf"}} {h[len(BUCKETS)]}')
        out.append(f'http_request_seconds_sum{{route="{route}"}} {h[len(BUCKETS) + 1]:.4f}')
        out.append(f'http_request_seconds_count{{route="{route}"}} {h[len(BUCKETS)]}')
    # queue health: scale workers on jobs_queued, alert on jobs_oldest_queued_seconds
    out.append("# TYPE jobs gauge")
    for status, n in (await db.execute(select(Job.status, func.count()).group_by(Job.status))).all():
        out.append(f'jobs{{status="{status}"}} {n}')
    oldest = await db.scalar(select(func.min(Job.created_at)).where(Job.status == "queued"))
    from datetime import datetime, timezone
    out.append(f"jobs_oldest_queued_seconds {int((datetime.now(timezone.utc) - oldest).total_seconds()) if oldest else 0}")
    return "\n".join(out) + "\n"
