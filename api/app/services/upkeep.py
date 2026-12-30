"""Looking after the server: delete old video files, and email the owner when something is wrong.
Runs from the worker's scheduler. Safe in several workers at once."""
import logging
import shutil
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

from sqlalchemy import func, select

from ..config import settings
from ..deps import _redis
from ..models import AutopilotRun, Job, Video
from . import mailer

log = logging.getLogger("upkeep")
CACHE_KEEP_DAYS = 14
ALERT_REPEAT_SECONDS = 6 * 3600
FAILURES_PER_HOUR = 3
QUEUE_WAIT_MINUTES = 60
_last = {"cleanup": float("-inf"), "alerts": float("-inf")}


def admins() -> list[str]:
    return [e.strip().lower() for e in settings.admin_emails.split(",") if e.strip()]


async def _videos_in_use(db) -> set[str]:
    """Videos a waiting job or a not-yet-finished Autopilot run still has to read."""
    used = set()
    for payload in (await db.scalars(select(Job.payload).where(Job.status.in_(["queued", "running"])))).all():
        used.add((payload or {}).get("video_id"))
    for result in (await db.scalars(select(AutopilotRun.result).where(AutopilotRun.status.not_in(["done", "failed"])))).all():
        used.update(p.get("video_id") for p in (result or {}).get("pieces", []))
    return used


async def remove_old_videos(db) -> int:
    """Deletes the files, keeps the record (title, YouTube link, history)."""
    if settings.video_keep_days <= 0:
        return 0
    cutoff = datetime.now(timezone.utc) - timedelta(days=settings.video_keep_days)
    used = await _videos_in_use(db)
    root = Path(settings.media_dir).resolve()
    removed = 0
    rows = (await db.scalars(select(Video).where(Video.created_at < cutoff).order_by(Video.created_at))).all()
    for v in rows:
        if (v.meta or {}).get("files_removed") or v.id in used:
            continue
        folder = (root / v.rel_dir).resolve()
        if root not in folder.parents:
            continue
        shutil.rmtree(folder, ignore_errors=True)
        if folder.exists():
            log.warning("could not delete %s", folder)
            continue
        v.meta = {**(v.meta or {}), "files_removed": True}
        v.thumbnails = []
        removed += 1
    await db.commit()
    return removed


def trim_cache() -> int:
    """Downloaded footage and sounds are only a cache; anything old is fetched again if needed."""
    cache = Path(settings.media_dir) / "_asset_cache"
    cutoff, removed = time.time() - CACHE_KEEP_DAYS * 86400, 0
    for f in cache.rglob("*") if cache.is_dir() else []:
        try:
            if f.is_file() and f.stat().st_mtime < cutoff:
                f.unlink()
                removed += 1
        except OSError:
            pass
    return removed


def disk_percent() -> int:
    d = Path(settings.media_dir)
    u = shutil.disk_usage(d if d.is_dir() else ".")
    return round(u.used * 100 / u.total)


async def problems(db) -> dict[str, str]:
    now = datetime.now(timezone.utc)
    out = {}
    used = disk_percent()
    if used >= settings.disk_alert_percent:
        out["disk"] = f"The server disk is {used}% full. New videos will fail when it is full."
    since = now - timedelta(hours=1)
    failed = (await db.scalars(select(Job).where(Job.status == "failed", Job.updated_at >= since,
                                                 Job.kind.in_(["video", "produce_video", "autopilot_run", "upload_video",
                                                               "publish_instagram"])))).all()
    if len(failed) >= FAILURES_PER_HOUR:
        reasons = "\n".join(sorted({f"- {j.kind}: {j.error}" for j in failed})[:5])
        out["failures"] = f"{len(failed)} videos or uploads failed in the last hour.\n{reasons}"
    oldest = await db.scalar(select(func.min(Job.created_at)).where(Job.status == "queued"))
    if oldest:
        oldest = oldest if oldest.tzinfo else oldest.replace(tzinfo=timezone.utc)
        if now - oldest > timedelta(minutes=QUEUE_WAIT_MINUTES):
            out["queue"] = f"A job has been waiting for more than {QUEUE_WAIT_MINUTES} minutes. The server may be too slow for the load."
    return out


async def _first_time(name: str) -> bool:
    try:
        return bool(await _redis.set(f"alert:{name}", "1", nx=True, ex=ALERT_REPEAT_SECONDS))
    except Exception:
        return False       # no Redis: stay quiet rather than email every few minutes


async def send_alerts(db) -> list[str]:
    to = [settings.alert_email] if settings.alert_email else admins()
    sent = []
    for name, text in (await problems(db)).items():
        if not to or not await _first_time(name):
            continue
        try:
            for address in to:
                await mailer.send(address, f"{settings.app_name} alert: {name}", f"{text}\n\n{settings.web_url}/admin")
            sent.append(name)
        except Exception:
            log.exception("could not send the %s alert", name)
            await _redis.delete(f"alert:{name}")
    return sent


async def tick(db) -> None:
    now = time.monotonic()
    if now - _last["alerts"] >= 300:
        _last["alerts"] = now
        await send_alerts(db)
    if now - _last["cleanup"] >= 3600:
        _last["cleanup"] = now
        n = await remove_old_videos(db)
        c = trim_cache()
        if n or c:
            log.info("cleanup: %s old videos, %s cached files", n, c)
