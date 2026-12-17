"""Autopilot: runs the whole pipeline with no human step. analyse > pick topic > script > video > SEO > thumbnail > publish > email report.
Every paid step reserves its credits first and refunds them if that step fails. A per-run budget caps total spend."""
import asyncio
import logging
import math
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError

from .. import credits
from ..config import settings
from ..db import SessionLocal
from ..models import AutopilotPlan, AutopilotRun, ChannelProfile, Job, OAuthAccount, Script, Topic, User, Video
from . import costing, keys, mailer, pure_schedule as S
from .instagram import publish_instagram
from .pipeline import analyze_channel, find_topics, write_script
from .produce import produce_video
from .pure_instagram import default_caption
from .seo import build_seo, make_thumbnails_job
from .yt_upload import upload_video

log = logging.getLogger("autopilot")


class RunError(Exception):
    """Message is safe to show the user."""


@dataclass
class FakeJob:
    """Lets the existing step functions run inside one Autopilot job without creating separate Job rows."""
    user_id: str
    kind: str
    payload: dict
    credits_reserved: int = 0
    progress: int = 0
    result: dict | None = None
    id: str = field(default_factory=lambda: uuid.uuid4().hex)


def _now() -> datetime:
    return datetime.now(timezone.utc)


async def queue_run(db, plan: AutopilotPlan, scheduled_for: datetime) -> AutopilotRun:
    run = AutopilotRun(plan_id=plan.id, user_id=plan.user_id, scheduled_for=scheduled_for)
    db.add(run)
    await db.flush()
    try:
        async with db.begin_nested():       # savepoint: a busy user must not roll back the whole scheduler transaction
            db.add(Job(user_id=plan.user_id, kind="autopilot_run", payload={"run_id": run.id}))
            await db.flush()
    except IntegrityError:
        run.status, run.error, run.finished_at = "failed", "The previous Autopilot run was still going, so this one was skipped.", _now()
    return run


async def tick(db) -> int:
    """Called every few seconds by the worker. Starts due runs exactly once (row lock + unique run key) and hands over deferred posts."""
    now, started = _now(), 0
    plans = (await db.scalars(select(AutopilotPlan).where(AutopilotPlan.enabled.is_(True), AutopilotPlan.next_run_at <= now)
                              .order_by(AutopilotPlan.next_run_at).limit(20).with_for_update(skip_locked=True))).all()
    for p in plans:
        due = p.next_run_at
        p.next_run_at = S.next_run(p.tz, p.start_time, p.days, max(now, due))
        p.last_run_at = now
        if S.is_missed(due, now):
            db.add(AutopilotRun(plan_id=p.id, user_id=p.user_id, scheduled_for=due, status="failed", finished_at=now,
                                error="The server was offline at the scheduled time, so this run was skipped instead of posting at a strange hour."))
        else:
            await queue_run(db, p, due)
            started += 1
    waiting = (await db.scalars(select(AutopilotRun).where(AutopilotRun.status == "waiting").limit(50))).all()
    for r in waiting:
        due_items = [d for d in (r.result or {}).get("deferred", []) if not d.get("done") and datetime.fromisoformat(d["at"]) <= now]
        if due_items:
            try:
                async with db.begin_nested():
                    db.add(Job(user_id=r.user_id, kind="autopilot_run", payload={"run_id": r.id, "deferred": True}))
                    await db.flush()
            except IntegrityError:
                pass     # a job for this user is already active; try again on the next tick
    await db.commit()
    return started


async def _log(db, rid: str, step: str, status: str, detail: str = ""):
    run = await db.get(AutopilotRun, rid)
    run.steps = [*(run.steps or []), {"step": step, "status": status, "detail": detail[:300], "at": _now().isoformat()}]
    await db.commit()


async def _reserve(db, rid: str, uid: str, cfg: dict, step: str, cost: int):
    if cost <= 0:
        return
    run = await db.get(AutopilotRun, rid)
    if run.credits_spent + cost > cfg["max_credits_per_run"]:
        raise RunError(f"This run would pass your budget of {cfg['max_credits_per_run']} credits at the '{step}' step. Nothing more was spent.")
    try:
        await credits.apply(db, uid, -cost, f"autopilot_{step}", f"ap:{rid}:{step}")
    except credits.InsufficientCredits as e:
        raise RunError(f"Not enough credits for '{step}': needs {e.needed}, you have {e.available}. Top up and the next run will continue.")
    run.credits_spent += cost
    await db.commit()


async def _refund(db, rid: str, uid: str, step: str, cost: int):
    if cost <= 0:
        return
    await credits.apply(db, uid, cost, "autopilot_refund", f"ap-refund:{rid}:{step}")
    run = await db.get(AutopilotRun, rid)
    run.credits_spent = max(0, run.credits_spent - cost)
    await db.commit()


async def _paid_step(db, rid, uid, cfg, step, cost, fn):
    """reserve > run > on failure refund and re-raise"""
    await _reserve(db, rid, uid, cfg, step, cost)
    try:
        return await fn()
    except Exception:
        await db.rollback()
        await _refund(db, rid, uid, step, cost)
        raise


async def _topics(db, uid: str) -> list[dict]:
    rows = (await db.scalars(select(Topic).where(Topic.user_id == uid))).all()
    return [{"id": t.id, "status": t.status, "virality_score": (t.data or {}).get("virality_score"), "created": t.created_at.isoformat()} for t in rows]


async def _pipeline(db, rid: str, uid: str, plan_tz: str, start_time: str, publish_time: str | None, scheduled_for: datetime, cfg: dict) -> dict:
    out: dict = {"deferred": []}
    own_llm = keys.mine("anthropic")

    # 1. channel analysis (free, reused for 24h)
    await _log(db, rid, "analyze", "running")
    prof = await db.get(ChannelProfile, uid)
    plat = cfg.get("platform")
    if not prof or prof.analyzed_at < _now() - timedelta(hours=settings.analysis_ttl_hours) or (plat and prof.data.get("platform", "youtube") != plat):
        await analyze_channel(db, FakeJob(uid, "analyze_channel", {"platform": plat} if plat else {}))
    await _log(db, rid, "analyze", "done")

    # 2. topic
    await _log(db, rid, "topic", "running")
    pick = S.pick_topic(await _topics(db, uid), cfg["topic_strategy"])
    if not pick:
        await _paid_step(db, rid, uid, cfg, "topics", 0 if own_llm else settings.topics_credit_cost, lambda: find_topics(db, FakeJob(uid, "find_topics", {"count": 8})))
        pick = S.pick_topic(await _topics(db, uid), cfg["topic_strategy"])
    if not pick:
        raise RunError("No topic ideas could be produced for this channel.")
    topic = await db.get(Topic, pick["id"])
    topic.status = "approved"
    out["topic"] = topic.title
    await db.commit()
    await _log(db, rid, "topic", "done", topic.title)

    # 3. script (approved automatically: that is what Autopilot means)
    await _log(db, rid, "script", "running")
    tid = topic.id
    res = await _paid_step(db, rid, uid, cfg, "script", 0 if own_llm else math.ceil(cfg["minutes"]),
                           lambda: write_script(db, FakeJob(uid, "write_script", {"topic_id": tid, "minutes": cfg["minutes"], "language": cfg["language"]})))
    script = await db.get(Script, res["script_id"])
    script.status = "approved"
    (await db.get(Topic, tid)).status = "used"
    out["claims_to_verify"] = len(script.content.get("claims_to_verify") or [])
    sid = script.id
    await db.commit()
    await _log(db, rid, "script", "done", f"{len(script.content['scenes'])} scenes")

    # 4. video
    await _log(db, rid, "video", "running")
    script = await db.get(Script, sid)
    try:
        plan = costing.video_plan(script, mode=cfg["mode"], voice_provider=cfg["voice_provider"], ai_fallback=cfg["ai_fallback"],
                                  ai_clips=cfg["ai_clips"], user_providers=await keys.providers_for(db, uid))
    except ValueError as e:
        raise RunError(str(e))
    cost = plan["total_credits"]
    job = FakeJob(uid, "produce_video", {"script_id": sid, "format": cfg["format"], "resolution": cfg["resolution"], "voice_provider": plan["voice_provider"],
                                        "voice_id": cfg["voice_id"], "music_mood": cfg["music_mood"], "style": cfg["style"], "ai_fallback": cfg["ai_fallback"],
                                        "ai_clips": plan["ai"]["clips"], "ai_reserved": plan["ai_reserved"]}, credits_reserved=cost)
    vres = await _paid_step(db, rid, uid, cfg, "video", cost, lambda: produce_video(db, job))
    if cost > job.credits_reserved:                  # unused AI credits were refunded inside produce_video
        run = await db.get(AutopilotRun, rid)
        run.credits_spent = max(0, run.credits_spent - (cost - job.credits_reserved))
        await db.commit()
    vid = vres["video_id"]
    out["video_id"] = vid
    await _log(db, rid, "video", "done", f"{round(vres['duration'])}s")

    # 5. title, description, tags
    await _log(db, rid, "seo", "running")
    await _paid_step(db, rid, uid, cfg, "seo", 0 if own_llm else settings.seo_credit_cost, lambda: build_seo(db, FakeJob(uid, "seo_pack", {"video_id": vid})))
    video = await db.get(Video, vid)
    seo = video.seo
    await _log(db, rid, "seo", "done", seo["titles"][0]["text"])

    # 6. thumbnail (16:9 only; a failure here never blocks publishing)
    thumb = None
    if video.fmt == "landscape":
        try:
            await make_thumbnails_job(db, FakeJob(uid, "make_thumbnails", {"video_id": vid, "hooks": seo["thumbnail_hooks"], "ai": False}))
            thumb = (await db.get(Video, vid)).thumbnails[0]
            await _log(db, rid, "thumbnail", "done")
        except Exception as e:
            await db.rollback()
            await _log(db, rid, "thumbnail", "skipped", str(e))

    # 7. publish
    when = S.publish_moment(plan_tz, start_time, publish_time, scheduled_for)
    video = await db.get(Video, vid)
    title = seo["titles"][0]["text"]
    if "youtube" in cfg["targets"]:
        await _log(db, rid, "youtube", "running")
        a = await db.scalar(select(OAuthAccount).where(OAuthAccount.user_id == uid, OAuthAccount.provider == "google"))
        if not a or "youtube.upload" not in (a.scopes or ""):
            raise RunError("Your video is ready, but YouTube uploads are not allowed yet. Open Studio > Publish > Allow uploads. Your video is saved in Studio.")
        late = bool(when and when < _now() + timedelta(minutes=16))
        payload = {"video_id": vid, "title": title, "description": seo["description"], "tags": seo["tags"], "privacy": cfg["privacy"],
                   "publish_at": when.isoformat() if (when and not late) else None, "category_id": "22", "synthetic": True, "made_for_kids": False, "thumbnail": thumb}
        info = await upload_video(db, FakeJob(uid, "upload_video", payload))
        out["youtube"] = info["url"]
        await _log(db, rid, "youtube", "done", info["url"] + (" (scheduled)" if payload["publish_at"] else ""))
    if "instagram" in cfg["targets"]:
        caption = default_caption(seo, title)
        if when and when > _now() + timedelta(minutes=2):
            out["deferred"].append({"target": "instagram", "at": when.isoformat(), "video_id": vid, "caption": caption})
            await _log(db, rid, "instagram", "waiting", f"will post at {when.isoformat()}")
        else:
            await _log(db, rid, "instagram", "running")
            info = await publish_instagram(db, FakeJob(uid, "publish_instagram", {"video_id": vid, "caption": caption, "share_to_feed": True}))
            out["instagram"] = info.get("permalink")
            await _log(db, rid, "instagram", "done", info.get("permalink") or "")
    return out


async def _email(db, uid: str, cfg: dict, subject: str, body: str):
    user = await db.get(User, uid)
    if cfg.get("notify_email") and user and user.email:
        try:
            await mailer.send(user.email, subject, body)
        except Exception:
            log.exception("autopilot email failed")


async def _heartbeat(job_id: str):
    """The outer Job row is not touched while the pipeline runs, so keep it alive for the stuck-job reaper (which fails jobs idle > 20 min)."""
    while True:
        await asyncio.sleep(240)
        try:
            async with SessionLocal() as s:
                await s.execute(update(Job).where(Job.id == job_id).values(updated_at=_now()))
                await s.commit()
        except Exception:
            log.warning("heartbeat failed", exc_info=True)


async def run_autopilot(db, job) -> dict:
    hb = asyncio.create_task(_heartbeat(job.id))
    try:
        return await _run_autopilot(db, job)
    finally:
        hb.cancel()


async def _run_autopilot(db, job) -> dict:
    run = await db.get(AutopilotRun, job.payload["run_id"])
    plan = await db.get(AutopilotPlan, run.plan_id)
    rid, uid, tz, st, pt, sched, cfg = run.id, run.user_id, plan.tz, plan.start_time, plan.publish_time, run.scheduled_for, dict(plan.config)
    if job.payload.get("deferred"):
        return await _run_deferred(db, rid, uid, cfg)
    run.status = "running"
    await db.commit()
    try:
        out = await _pipeline(db, rid, uid, tz, st, pt, sched, cfg)
    except Exception as e:
        await db.rollback()
        run = await db.get(AutopilotRun, rid)
        msg = str(e) if isinstance(e, RunError) or e.__class__.__name__ in ("ValueError", "YouTubeError", "LLMError", "IGError", "TTSError") else "Something went wrong on our side."
        if not isinstance(e, RunError) and msg == "Something went wrong on our side.":
            log.exception("autopilot run %s crashed", rid)
        run.status, run.error, run.finished_at = "failed", msg, _now()
        await db.commit()
        await _email(db, uid, cfg, "Autopilot could not finish today's video", f"{msg}\n\nCredits used before it stopped: {run.credits_spent} (steps that failed were refunded).\nOpen Studio to see what was completed.")
        return {"status": "failed", "error": msg}
    run = await db.get(AutopilotRun, rid)
    run.result = out
    run.status = "waiting" if out["deferred"] else "done"
    run.finished_at = None if out["deferred"] else _now()
    await db.commit()
    if not out["deferred"]:
        await _email(db, uid, cfg, f"Autopilot published: {out.get('topic', 'your video')}", _summary(out, run.credits_spent))
    return {"status": run.status}


def _summary(out: dict, spent: int) -> str:
    lines = [f"Topic: {out.get('topic')}"]
    for k in ("youtube", "instagram"):
        if out.get(k):
            lines.append(f"{k.title()}: {out[k]}")
    if out.get("claims_to_verify"):
        lines.append(f"Note: the script lists {out['claims_to_verify']} claim(s) worth fact-checking. Open Studio to review them.")
    lines.append(f"Credits used: {spent}")
    return "\n".join(lines)


async def _run_deferred(db, rid: str, uid: str, cfg: dict) -> dict:
    run = await db.get(AutopilotRun, rid)
    res = dict(run.result or {})
    items = list(res.get("deferred", []))
    now = _now()
    try:
        for it in items:
            if it.get("done") or datetime.fromisoformat(it["at"]) > now:
                continue
            info = await publish_instagram(db, FakeJob(uid, "publish_instagram", {"video_id": it["video_id"], "caption": it["caption"], "share_to_feed": True}))
            it["done"], res["instagram"] = True, info.get("permalink")
    except Exception as e:
        await db.rollback()
        run = await db.get(AutopilotRun, rid)
        run.status, run.error, run.finished_at = "failed", f"Instagram posting failed: {e}", _now()
        await db.commit()
        await _email(db, uid, cfg, "Autopilot could not post to Instagram", f"{e}\n\nYour video is saved in Studio.")
        return {"status": "failed"}
    run = await db.get(AutopilotRun, rid)
    res["deferred"] = items
    run.result = res
    if all(i.get("done") for i in items):
        run.status, run.finished_at = "done", _now()
    await db.commit()
    if run.status == "done":
        await _email(db, uid, cfg, f"Autopilot published: {res.get('topic', 'your video')}", _summary(res, run.credits_spent))
    return {"status": run.status}
