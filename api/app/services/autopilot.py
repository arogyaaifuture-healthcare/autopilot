"""Autopilot: runs the whole pipeline with no human step. analyse > pick topic > script > video > SEO > thumbnail > publish > email report.
Every paid step reserves its credits first and refunds them if that step fails. A per-run budget caps total spend."""
import asyncio
import json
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
from ..models import AutopilotPlan, AutopilotRun, Job, Script, Topic, User, Video
from . import channels, costing, keys, mailer, pure_schedule as S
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
    await db.execute(select(AutopilotPlan.id).where(AutopilotPlan.id == plan.id).with_for_update())
    busy = await db.scalar(select(AutopilotRun.id).where(AutopilotRun.plan_id == plan.id, AutopilotRun.status.in_(["queued", "running"])).limit(1))
    # everything the run needs is frozen now: editing the plan or switching channel later never changes a video already being made
    cfg = dict(plan.config)
    cfg["channel_id"] = cfg.get("channel_id") or await channels.current_channel_id(db, plan.user_id)
    run = AutopilotRun(plan_id=plan.id, user_id=plan.user_id, scheduled_for=scheduled_for,
                       config={**cfg, "_tz": plan.tz, "_start": plan.start_time, "_publish": plan.publish_time})
    db.add(run)
    await db.flush()
    if busy:
        run.status, run.error, run.finished_at = "failed", "The previous Autopilot run was still going, so this one was skipped.", _now()
    else:
        db.add(Job(user_id=plan.user_id, kind="autopilot_run", payload={"run_id": run.id}))
        await db.flush()
    return run


async def _enqueue_phase(db, run: AutopilotRun, phase: str) -> bool:
    """Queue the publishing part of a run, unless one is already queued or running."""
    active = (await db.scalars(select(Job).where(Job.user_id == run.user_id, Job.kind == "autopilot_run", Job.status.in_(["queued", "running"])))).all()
    if any((j.payload or {}).get("run_id") == run.id and (j.payload or {}).get(phase) for j in active):   # same phase only
        return False
    db.add(Job(user_id=run.user_id, kind="autopilot_run", payload={"run_id": run.id, phase: True}))
    await db.flush()
    return True


async def approve_run(db, run: AutopilotRun) -> None:
    run.status = "queued"
    await _enqueue_phase(db, run, "publish")


async def abandon(db, run_id: str | None, message: str) -> None:
    """A worker died or the job failed. Refund the step that was in flight and close the run; finished steps stay saved in Studio."""
    run = await db.get(AutopilotRun, run_id, with_for_update=True, populate_existing=True) if run_id else None
    if not run or run.status not in ("queued", "running", "waiting"):
        return
    res = run.result or {}
    interrupted = any(d.get("started") and not d.get("done") for d in res.get("deferred", []))
    if run.status == "waiting" and not interrupted:
        return                      # nothing was mid-upload: the scheduler simply tries again
    p = run.pending
    if p:
        await credits.apply(db, run.user_id, p["cost"], "autopilot_refund", f"ap-refund:{run.id}:{p['step']}")
        run.credits_spent, run.pending = max(0, run.credits_spent - p["cost"]), None
    run.status, run.finished_at = "failed", _now()
    run.error = message + (" An upload may have been cut off: check your channel before publishing again." if interrupted or res.get("publishing") else "")


async def sweep(db) -> None:
    """A queued or running run that no job is working on any more would block its plan for ever: close and refund it."""
    runs = (await db.scalars(select(AutopilotRun).where(AutopilotRun.status.in_(["queued", "running"])).limit(100).with_for_update(skip_locked=True))).all()
    if not runs:
        return
    jobs = (await db.scalars(select(Job).where(Job.kind == "autopilot_run", Job.status.in_(["queued", "running"])))).all()
    active = {(j.payload or {}).get("run_id") for j in jobs}
    for r in runs:
        if r.id not in active:
            await abandon(db, r.id, "This run stopped unexpectedly. The unfinished step was refunded.")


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
    await sweep(db)
    # the row lock makes sure only one worker hands a due post over
    waiting = (await db.scalars(select(AutopilotRun).where(AutopilotRun.status == "waiting", AutopilotRun.due_at <= now)
                                .order_by(AutopilotRun.due_at).limit(50).with_for_update(skip_locked=True))).all()
    for r in waiting:
        await _enqueue_phase(db, r, "deferred")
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
    run.pending = {"step": step, "cost": cost}
    await db.commit()


async def _refund(db, rid: str, uid: str, step: str, cost: int):
    if cost <= 0:
        return
    await credits.apply(db, uid, cost, "autopilot_refund", f"ap-refund:{rid}:{step}")
    run = await db.get(AutopilotRun, rid)
    run.credits_spent = max(0, run.credits_spent - cost)
    run.pending = None
    await db.commit()


async def _paid_step(db, rid, uid, cfg, step, cost, fn):
    """reserve > run > on failure refund and re-raise"""
    await _reserve(db, rid, uid, cfg, step, cost)
    try:
        out = await fn()
        (await db.get(AutopilotRun, rid)).pending = None
        await db.commit()
        return out
    except Exception:
        await db.rollback()
        await _refund(db, rid, uid, step, cost)
        raise


async def _topics(db, uid: str) -> list[dict]:
    cid = await channels.current_channel_id(db, uid)
    rows = [t for t in (await db.scalars(select(Topic).where(Topic.user_id == uid))).all() if (t.data or {}).get("channel_id", "") in ("", cid)]
    return [{"id": t.id, "status": t.status, "virality_score": (t.data or {}).get("virality_score"), "created": t.created_at.isoformat()} for t in rows]


async def _pipeline(db, rid: str, uid: str, cfg: dict) -> dict:
    """Makes every video of the run (no publishing). Returns what is needed to publish it, now or after approval."""
    out: dict = {"deferred": [], "pieces": [], "claims_to_verify": 0}
    own_llm = keys.mine("anthropic")
    if cfg.get("channel_id") and not await channels.google_account(db, uid):
        raise RunError("The YouTube channel chosen for this plan is not connected any more. Pick a channel on the Autopilot page.")

    # 1. channel analysis (free, reused for 24h)
    await _log(db, rid, "analyze", "running")
    plat = cfg.get("platform")
    prof = await channels.load_profile(db, uid, plat)
    if not prof or prof.analyzed_at < _now() - timedelta(hours=settings.analysis_ttl_hours):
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
    tid = topic.id
    out["topic"] = topic.title
    await db.commit()
    await _log(db, rid, "topic", "done", topic.title)

    for n, piece in enumerate(S.pieces(cfg)):
        made = await _make_piece(db, rid, uid, cfg, tid, piece, "" if n == 0 else f"_{piece['kind']}")
        out["pieces"].append(made)
        out["claims_to_verify"] += made["claims"]
    (await db.get(Topic, tid)).status = "used"
    await db.commit()
    return out


async def _make_piece(db, rid: str, uid: str, cfg: dict, tid: str, piece: dict, suffix: str) -> dict:
    own_llm = keys.mine("anthropic")
    (await db.get(Topic, tid)).status = "approved"
    await db.commit()

    # script (approved automatically; unverifiable claims are rewritten out, leftovers hold the video for review)
    await _log(db, rid, "script" + suffix, "running")
    res = await _paid_step(db, rid, uid, cfg, "script" + suffix, 0 if own_llm else math.ceil(piece["minutes"]),
                           lambda: write_script(db, FakeJob(uid, "write_script", {"topic_id": tid, "minutes": piece["minutes"], "language": cfg["language"], "fix_claims": True})))
    script = await db.get(Script, res["script_id"])
    script.status = "approved"
    claims = len(script.content.get("claims_to_verify") or [])
    sid = script.id
    await db.commit()
    await _log(db, rid, "script" + suffix, "done", f"{len(script.content['scenes'])} scenes")

    # video
    await _log(db, rid, "video" + suffix, "running")
    script = await db.get(Script, sid)
    try:
        plan = costing.video_plan(script, mode=cfg["mode"], voice_provider=cfg["voice_provider"], ai_fallback=cfg["ai_fallback"],
                                  ai_clips=cfg["ai_clips"], user_providers=await keys.providers_for(db, uid),
                                  google_full=await costing.google_full(db, script))
    except ValueError as e:
        raise RunError(str(e))
    cost = plan["total_credits"]
    job = FakeJob(uid, "produce_video", {"script_id": sid, "format": piece["format"], "resolution": cfg["resolution"], "voice_provider": plan["voice_provider"],
                                        "voice_id": cfg["voice_id"], "music_mood": cfg["music_mood"], "style": cfg["style"], "ai_fallback": cfg["ai_fallback"],
                                        "ai_clips": plan["ai"]["clips"], "ai_reserved": plan["ai_reserved"]}, credits_reserved=cost)
    vres = await _paid_step(db, rid, uid, cfg, "video" + suffix, cost, lambda: produce_video(db, job))
    if cost > job.credits_reserved:                  # unused AI credits were refunded inside produce_video
        run = await db.get(AutopilotRun, rid)
        run.credits_spent = max(0, run.credits_spent - (cost - job.credits_reserved))
        await db.commit()
    vid = vres["video_id"]
    await _log(db, rid, "video" + suffix, "done", f"{round(vres['duration'])}s")

    # title, description, tags
    await _log(db, rid, "seo" + suffix, "running")
    await _paid_step(db, rid, uid, cfg, "seo" + suffix, 0 if own_llm else settings.seo_credit_cost, lambda: build_seo(db, FakeJob(uid, "seo_pack", {"video_id": vid})))
    video = await db.get(Video, vid)
    await _log(db, rid, "seo" + suffix, "done", video.seo["titles"][0]["text"])

    # thumbnail (16:9 only; a failure here never blocks publishing)
    thumb = None
    if video.fmt == "landscape":
        try:
            await make_thumbnails_job(db, FakeJob(uid, "make_thumbnails", {"video_id": vid, "hooks": video.seo["thumbnail_hooks"], "ai": False}))
            thumb = (await db.get(Video, vid)).thumbnails[0]
            await _log(db, rid, "thumbnail" + suffix, "done")
        except Exception as e:
            await db.rollback()
            await _log(db, rid, "thumbnail" + suffix, "skipped", str(e))
    return {"kind": piece["kind"], "video_id": vid, "thumbnail": thumb, "claims": claims}


async def _save(db, rid: str, res: dict) -> None:
    run = await db.get(AutopilotRun, rid)
    run.result = json.loads(json.dumps(res))     # a fresh copy, so the JSON change is always persisted
    await db.commit()


def _next_due(res: dict) -> datetime | None:
    return min((datetime.fromisoformat(d["at"]) for d in res.get("deferred", []) if not d.get("done") and not d.get("started")), default=None)


async def _send(db, rid: str, uid: str, cfg: dict, piece: dict, target: str, publish_at: datetime | None = None) -> str:
    video = await db.get(Video, piece["video_id"])
    if not video:
        raise RunError("The video was deleted before it could be published.")
    seo, title = video.seo, video.seo["titles"][0]["text"]
    label = target + ("_short" if piece["kind"] == "short" and cfg.get("content") == "both" else "")
    await _log(db, rid, label, "running")
    done = video.youtube if target == "youtube" else video.ig
    if done:       # already published by hand from Studio: never post the same video twice
        url = done.get("url") or done.get("permalink") or ""
        await _log(db, rid, label, "done", url + " (was already published)")
        return url
    if target == "youtube":
        a = await channels.google_account(db, uid, (video.meta or {}).get("channel_id") or cfg.get("channel_id"))
        if not a or "youtube.upload" not in (a.scopes or ""):
            raise RunError("Your video is ready, but YouTube uploads are not allowed yet. Open Studio > Publish > Allow uploads. Your video is saved in Studio.")
        payload = {"video_id": video.id, "title": title, "description": seo["description"], "tags": seo["tags"], "privacy": cfg["privacy"],
                   "publish_at": publish_at.isoformat() if publish_at else None, "category_id": "22", "synthetic": True, "made_for_kids": False,
                   "thumbnail": piece["thumbnail"]}
        url = (await upload_video(db, FakeJob(uid, "upload_video", payload)))["url"]
    else:
        caption = default_caption(seo, title)
        url = (await publish_instagram(db, FakeJob(uid, "publish_instagram", {"video_id": video.id, "caption": caption, "share_to_feed": True}))).get("permalink") or ""
    await _log(db, rid, label, "done", url + (" (scheduled)" if publish_at else ""))
    return url


async def _publish(db, rid: str, uid: str, tz: str, st: str, pt: str | None, scheduled_for: datetime, cfg: dict, out: dict) -> None:
    when = S.publish_moment(tz, st, pt, scheduled_for)
    out["publishing"] = True
    await _save(db, rid, out)
    for n, piece in enumerate(out["pieces"]):
        targets = [t for t in cfg["targets"] if t == "youtube" or piece["kind"] == "short"]
        for target in targets:
            now = _now()
            # YouTube can schedule 16+ minutes ahead; closer than that (and for Instagram) we wait and post at the chosen time
            # publishAt turns a video public, so it is only used for public plans; private/unlisted are uploaded now and stay that way
            hidden = target == "youtube" and cfg["privacy"] != "public"
            schedule = when if target == "youtube" and not hidden and when and when >= now + timedelta(minutes=16) else None
            if when and not hidden and not schedule and when > now + timedelta(seconds=60):
                out["deferred"].append({"target": target, "at": when.isoformat(), "piece": n})
                await _log(db, rid, target, "waiting", f"will post at {when.isoformat()}")
            else:
                out[target] = await _send(db, rid, uid, cfg, piece, target, schedule)
            await _save(db, rid, out)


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


RUN_ERRORS = ("ValueError", "YouTubeError", "LLMError", "IGError", "TTSError")


async def _fail_run(db, rid: str, uid: str, cfg: dict, e: Exception) -> dict:
    await db.rollback()
    run = await db.get(AutopilotRun, rid)
    msg = str(e) if isinstance(e, RunError) or e.__class__.__name__ in RUN_ERRORS else "Something went wrong on our side."
    if msg == "Something went wrong on our side.":
        log.error("autopilot run %s crashed", rid, exc_info=e)
    run.status, run.error, run.finished_at, run.pending = "failed", msg, _now(), None
    await db.commit()
    await _email(db, uid, cfg, "Autopilot could not finish today's video", f"{msg}\n\nCredits used before it stopped: {run.credits_spent} (steps that failed were refunded).\nOpen Studio to see what was completed.")
    return {"status": "failed", "error": msg}


async def _finish(db, rid: str, uid: str, cfg: dict, out: dict) -> dict:
    run = await db.get(AutopilotRun, rid)
    waiting = any(not d.get("done") for d in out["deferred"])
    out.pop("publishing", None)
    run.result = json.loads(json.dumps(out))
    run.status, run.finished_at = ("waiting", None) if waiting else ("done", _now())
    run.due_at = _next_due(out) if waiting else None
    await db.commit()
    if not waiting:
        await _email(db, uid, cfg, f"Autopilot published: {out.get('topic', 'your video')}", _summary(out, run.credits_spent))
    return {"status": run.status}


async def _run_autopilot(db, job) -> dict:
    run = await db.get(AutopilotRun, job.payload["run_id"])
    cfg = dict(run.config or {})
    if not cfg:                                    # a run queued before settings were stored on runs
        plan = await db.get(AutopilotPlan, run.plan_id)
        cfg = {**plan.config, "_tz": plan.tz, "_start": plan.start_time, "_publish": plan.publish_time}
    rid, uid, tz, st, pt, sched = run.id, run.user_id, cfg["_tz"], cfg["_start"], cfg["_publish"], run.scheduled_for
    channels.use(cfg.get("channel_id"))
    if job.payload.get("deferred"):
        return await _run_deferred(db, rid, uid, cfg)
    if run.status != "queued":                     # cancelled or closed while the job was waiting its turn
        return {"status": run.status}
    approved = job.payload.get("publish")
    saved = dict(run.result or {})
    run.status = "running"
    await db.commit()
    try:
        if approved:
            out = saved
        else:
            out = await _pipeline(db, rid, uid, cfg)
            if cfg.get("approval") or out["claims_to_verify"]:
                run = await db.get(AutopilotRun, rid)
                run.result, run.status = out, "review"
                await db.commit()
                why = " The script still has claims to fact-check." if out["claims_to_verify"] else ""
                await _email(db, uid, cfg, f"Ready for your approval: {out['topic']}",
                             f"Your video is ready and has NOT been published.{why}\n\nWatch and approve it here: {settings.web_url}/autopilot")
                return {"status": "review"}
        await _publish(db, rid, uid, tz, st, pt, sched, cfg, out)
    except Exception as e:
        return await _fail_run(db, rid, uid, cfg, e)
    return await _finish(db, rid, uid, cfg, out)


def _summary(out: dict, spent: int) -> str:
    lines = [f"Topic: {out.get('topic')}"]
    for k in ("youtube", "instagram"):
        if out.get(k):
            lines.append(f"{k.title()}: {out[k]}")
    lines.append(f"Credits used: {spent}")
    return "\n".join(lines)


async def _run_deferred(db, rid: str, uid: str, cfg: dict) -> dict:
    """Posts what is due. Each item is claimed under a row lock first, so it can never be sent twice."""
    async def locked():
        return await db.get(AutopilotRun, rid, with_for_update=True, populate_existing=True)

    try:
        while True:
            run = await locked()
            if not run or run.status != "waiting":
                status = run.status if run else "gone"
                await db.commit()
                return {"status": status}
            out = json.loads(json.dumps(run.result or {}))
            items = out.get("deferred", [])
            n = next((i for i, d in enumerate(items) if not d.get("done") and not d.get("started") and datetime.fromisoformat(d["at"]) <= _now()), None)
            if n is None:
                break
            it = items[n]
            it["started"] = True
            run.result, run.due_at = out, _next_due(out)
            await db.commit()
            url = await _send(db, rid, uid, cfg, out["pieces"][it["piece"]], it["target"])
            run = await locked()
            out = json.loads(json.dumps(run.result))
            out["deferred"][n]["done"] = True
            out[it["target"]] = url
            run.result = out
            await db.commit()
    except Exception as e:
        return await _fail_run(db, rid, uid, cfg, e)
    if any(d.get("started") and not d.get("done") for d in items):     # another job is uploading right now; it will finish the run
        await db.commit()
        return {"status": "waiting"}
    return await _finish(db, rid, uid, cfg, out)
