"""Worker: claims queued jobs from Postgres with FOR UPDATE SKIP LOCKED (run as many workers as you like, nothing is processed twice),
runs the Autopilot and inbox schedulers, and fails + refunds jobs that got stuck."""
import asyncio
import logging
import shutil
import sys
import time
from pathlib import Path
from datetime import datetime, timedelta, timezone

sys.path.insert(0, "/app")
from sqlalchemy import select  # noqa: E402

from app import credits  # noqa: E402
from app.db import SessionLocal  # noqa: E402
from app.models import Job  # noqa: E402
from app.services import keys  # noqa: E402
from app.services.llm import LLMError  # noqa: E402
from app.services.tts import TTSError  # noqa: E402
from app.services import autopilot, channels, comments, email_assistant, manager, upkeep  # noqa: E402
from app.services.pipeline import HANDLERS  # noqa: E402

HANDLERS["autopilot_run"] = autopilot.run_autopilot
HANDLERS["channel_check"] = manager.run_report
HANDLERS["find_shorts"] = manager.find_shorts
from app.services.pure_instagram import IGError  # noqa: E402
from app.services.youtube import YouTubeError  # noqa: E402


async def handle(job: Job, db) -> dict:
    handler = HANDLERS.get(job.kind)
    if not handler:
        raise ValueError(f"Unknown job type: {job.kind}")
    keys.use(await keys.load(db, job.user_id))   # the user's own provider keys, if any, for this job
    channels.use((job.payload or {}).get("channel_id"))
    if set((job.payload or {}).get("own_keys", [])) - keys.loaded():
        raise ValueError("An API key you had saved was removed before this started. Please try again.")
    return await handler(db, job)


async def claim(db):
    job = await db.scalar(select(Job).where(Job.status == "queued").order_by(Job.created_at)
                          .limit(1).with_for_update(skip_locked=True))
    if job:
        job.status = "running"
        await db.commit()
    return job


async def reap(db):
    """Fail + refund jobs stuck in 'running' (worker crashed mid-job). Idempotent, safe with many workers."""
    cutoff = datetime.now(timezone.utc) - timedelta(minutes=20)
    for j in (await db.scalars(select(Job).where(Job.status == "running", Job.updated_at < cutoff).with_for_update(skip_locked=True))).all():
        j.status, j.error = "failed", "This took too long and was stopped. Your credits were refunded."
        if j.credits_reserved:
            await credits.apply(db, j.user_id, j.credits_reserved, "job_refund", f"refund:{j.id}", j.id)
        if j.kind == "autopilot_run":
            await autopilot.abandon(db, (j.payload or {}).get("run_id"), "The server stopped during this run. The unfinished step was refunded.")
    await db.commit()


async def schedulers():
    """Autopilot starts and inbox polling. Safe to run in every worker: row locks make each due item run exactly once."""
    from app.config import settings
    while True:
        for name, fn in (("autopilot", autopilot.tick), ("email", email_assistant.tick), ("comments", comments.tick), ("manage", manager.tick), ("upkeep", upkeep.tick)):
            try:
                async with SessionLocal() as sdb:
                    await fn(sdb)
            except Exception:
                logging.getLogger("scheduler").exception("%s tick failed", name)
        await asyncio.sleep(settings.autopilot_tick_seconds)


async def heartbeat():
    from app.deps import _redis
    while True:
        try:
            await _redis.set("worker:alive", "1", ex=180)
        except Exception:
            logging.getLogger("worker").warning("Redis is not answering")
        await asyncio.sleep(30)


async def main():
    from app.config import settings
    logging.getLogger("httpx").setLevel(logging.WARNING)     # request URLs can contain tokens
    beat = asyncio.create_task(heartbeat())  # noqa: F841  (kept so it is not garbage collected)
    ticks = asyncio.create_task(schedulers())  # noqa: F841
    last_reap = 0.0
    while True:
        if time.monotonic() - last_reap > 60:
            async with SessionLocal() as rdb:
                await reap(rdb)
            last_reap = time.monotonic()
        async with SessionLocal() as db:
            job = await claim(db)
            if not job:
                await asyncio.sleep(1.5)
                continue
            jid, uid, reserved = job.id, job.user_id, job.credits_reserved  # read before any rollback expires the object
            try:
                job.result = await handle(job, db)
                job.status = "done"
                await db.commit()
            except Exception as e:
                await db.rollback()
                safe = isinstance(e, (YouTubeError, LLMError, ValueError, IGError, TTSError, manager.ManageError))
                job = await db.get(Job, jid)
                if not job:       # the account was deleted while this ran: remove what was just made
                    shutil.rmtree(Path(settings.media_dir) / uid, ignore_errors=True)
                    continue
                job.status = "failed"
                job.error = str(e)[:300] if safe else "Something went wrong on our side. Your credits were refunded."
                if job.kind == "autopilot_run":   # steps are charged inside the run, so the run does its own refund
                    await autopilot.abandon(db, (job.payload or {}).get("run_id"), "Something went wrong on our side.")
                if reserved:  # idempotent refund
                    await credits.apply(db, uid, reserved, "job_refund", f"refund:{jid}", jid)
                await db.commit()


if __name__ == "__main__":
    asyncio.run(main())
