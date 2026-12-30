import asyncio
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from .. import credits
from ..config import settings
from ..db import get_db
from ..deps import rate_limit
from ..models import AutopilotPlan, AutopilotRun, ChannelProfile, EmailAutomation, EmailLog, OAuthAccount, User
from ..security import encrypt
from ..services import autopilot, channels, email_assistant, keys, pure_schedule as S

router = APIRouter(prefix="/automation", tags=["automation"])
MAX_PLANS = 3


def _plan_dict(p: AutopilotPlan) -> dict:
    return {"id": p.id, "name": p.name, "enabled": p.enabled, "tz": p.tz, "start_time": p.start_time, "publish_time": p.publish_time, "days": p.days,
            "config": p.config, "next_run_at": p.next_run_at, "last_run_at": p.last_run_at}


def _run_dict(r: AutopilotRun) -> dict:
    return {"id": r.id, "status": r.status, "scheduled_for": r.scheduled_for, "steps": r.steps, "result": r.result, "credits_spent": r.credits_spent,
            "error": r.error, "finished_at": r.finished_at}


class PlanIn(BaseModel):
    name: str = "My channel"
    tz: str = "Asia/Kolkata"
    start_time: str = "07:00"
    publish_time: str | None = None
    days: list[int] = Field(default_factory=lambda: [0, 1, 2, 3, 4, 5, 6])
    config: dict = Field(default_factory=dict)
    enabled: bool = False


async def _own_plan(pid: str, user: User, db: AsyncSession, lock: bool = False) -> AutopilotPlan:
    p = await db.get(AutopilotPlan, pid, with_for_update=lock)
    if not p or p.user_id != user.id:
        raise HTTPException(404, "Plan not found")
    return p


async def _readiness(user: User, db: AsyncSession, cfg: dict | None) -> list[dict]:
    accts = {a.provider: a for a in (await db.scalars(select(OAuthAccount).where(OAuthAccount.user_id == user.id))).all()}
    cfg = cfg or {}
    targets = cfg.get("targets", ["youtube"])
    plat = (cfg.get("platform") or ("youtube" if "google" in accts else "instagram"))
    mine = await channels.google_account(db, user.id, cfg.get("channel_id"))
    if mine:
        accts["google"] = mine
    checks = [
        {"ok": user.email_verified, "label": "Email confirmed", "fix": "/settings"},
        {"ok": bool(mine) if plat == "youtube" else ("instagram" in accts), "label": f"{plat.title()} connected for channel analysis", "fix": "/studio"},
    ]
    if "youtube" in targets:
        checks.append({"ok": bool(mine and "youtube.upload" in (mine.scopes or "")), "label": "YouTube uploads allowed", "fix": "/studio"})
    if "instagram" in targets:
        checks.append({"ok": bool(accts.get("instagram") and "content_publish" in (accts["instagram"].scopes or "")), "label": "Instagram publishing allowed", "fix": "/studio"})
    bal = await credits.balance(db, user.id)
    checks.append({"ok": bal >= min(cfg.get("max_credits_per_run", 100), 20), "label": f"Credits available ({bal})", "fix": "/dashboard"})
    return checks


def _apply(plan: AutopilotPlan, c: dict, enabled: bool):
    plan.name, plan.tz, plan.start_time, plan.publish_time, plan.days, plan.config = c["name"], c["tz"], c["start_time"], c["publish_time"], c["days"], c["config"]
    plan.enabled = enabled
    plan.next_run_at = S.next_run(plan.tz, plan.start_time, plan.days, datetime.now(timezone.utc)) if enabled else None


@router.get("/autopilot")
async def list_plans(user: User = Depends(rate_limit), db: AsyncSession = Depends(get_db)):
    plans = (await db.scalars(select(AutopilotPlan).where(AutopilotPlan.user_id == user.id).order_by(AutopilotPlan.created_at))).all()
    out = []
    for p in plans:
        runs = (await db.scalars(select(AutopilotRun).where(AutopilotRun.plan_id == p.id).order_by(AutopilotRun.created_at.desc()).limit(10))).all()
        out.append({**_plan_dict(p), "runs": [_run_dict(r) for r in runs], "readiness": await _readiness(user, db, p.config)})
    return out


@router.post("/autopilot/readiness")
async def readiness(body: PlanIn, user: User = Depends(rate_limit), db: AsyncSession = Depends(get_db)):
    try:
        cleaned = S.validate_plan(body.model_dump())
    except ValueError as e:
        raise HTTPException(400, str(e))
    return await _readiness(user, db, cleaned["config"])


@router.post("/autopilot")
async def create_plan(body: PlanIn, user: User = Depends(rate_limit), db: AsyncSession = Depends(get_db)):
    if len((await db.scalars(select(AutopilotPlan.id).where(AutopilotPlan.user_id == user.id))).all()) >= MAX_PLANS:
        raise HTTPException(400, f"You can have up to {MAX_PLANS} Autopilot plans")
    try:
        c = S.validate_plan(body.model_dump())
    except ValueError as e:
        raise HTTPException(400, str(e))
    if body.enabled and not user.email_verified:
        raise HTTPException(403, "Please confirm your email first")
    p = AutopilotPlan(user_id=user.id)
    _apply(p, c, body.enabled)
    db.add(p)
    await db.commit()
    return _plan_dict(p)


@router.put("/autopilot/{pid}")
async def update_plan(pid: str, body: PlanIn, user: User = Depends(rate_limit), db: AsyncSession = Depends(get_db)):
    p = await _own_plan(pid, user, db)
    try:
        c = S.validate_plan(body.model_dump())
    except ValueError as e:
        raise HTTPException(400, str(e))
    if body.enabled and not user.email_verified:
        raise HTTPException(403, "Please confirm your email first")
    _apply(p, c, body.enabled)
    await db.commit()
    return _plan_dict(p)


async def _review_run(rid: str, user: User, db: AsyncSession, allowed: tuple = ("review",)) -> AutopilotRun:
    run = await db.get(AutopilotRun, rid, with_for_update=True)
    if not run or run.user_id != user.id:
        raise HTTPException(404, "Run not found")
    if run.status not in allowed:
        raise HTTPException(409, "This run is not waiting for approval")
    return run


@router.post("/runs/{rid}/approve")
async def approve_run(rid: str, user: User = Depends(rate_limit), db: AsyncSession = Depends(get_db)):
    run = await _review_run(rid, user, db)
    await autopilot.approve_run(db, run)
    await db.commit()
    return _run_dict(run)


@router.post("/runs/{rid}/reject")
async def reject_run(rid: str, user: User = Depends(rate_limit), db: AsyncSession = Depends(get_db)):
    run = await _review_run(rid, user, db, ("review", "waiting"))
    if any(d.get("started") and not d.get("done") for d in (run.result or {}).get("deferred", [])):
        raise HTTPException(409, "This post is being uploaded right now and can no longer be cancelled.")
    note = ("You cancelled the scheduled post. Anything already uploaded or scheduled on YouTube stays there." if run.status == "waiting"
            else "You chose not to publish this. The video is saved in Studio.")
    run.status, run.error, run.finished_at, run.due_at = "failed", note, datetime.now(timezone.utc), None
    await db.commit()
    return _run_dict(run)


@router.delete("/autopilot/{pid}")
async def delete_plan(pid: str, user: User = Depends(rate_limit), db: AsyncSession = Depends(get_db)):
    p = await _own_plan(pid, user, db, lock=True)     # same lock as queue_run, so no run can start meanwhile
    if await db.scalar(select(AutopilotRun.id).where(AutopilotRun.plan_id == p.id, AutopilotRun.status.in_(["queued", "running"])).limit(1)):
        raise HTTPException(409, "A video is being made for this plan right now. Turn the plan off and delete it when the run has finished.")
    await db.delete(p)
    await db.commit()
    return {"ok": True}


@router.post("/autopilot/{pid}/run-now")
async def run_now(pid: str, user: User = Depends(rate_limit), db: AsyncSession = Depends(get_db)):
    p = await _own_plan(pid, user, db)
    if not user.email_verified:
        raise HTTPException(403, "Please confirm your email first")
    run = await autopilot.queue_run(db, p, datetime.now(timezone.utc))
    await db.commit()
    return _run_dict(run)


# ---------------- email assistant ----------------
class EmailIn(BaseModel):
    name: str = Field(default="Inbox assistant", max_length=100)
    imap_host: str = Field(max_length=200)
    imap_port: int = 993
    smtp_host: str = Field(max_length=200)
    smtp_port: int = 587
    username: str = Field(max_length=320)
    password: str | None = Field(default=None, max_length=300)     # omit on update to keep the stored one
    instructions: str = Field(default="", max_length=4000)
    signature: str = Field(default="", max_length=500)
    mode: str = "draft"
    poll_minutes: int = Field(default=5, ge=1, le=60)
    max_per_day: int = Field(default=30, ge=1, le=200)
    enabled: bool = False


def _email_dict(a: EmailAutomation) -> dict:
    return {"id": a.id, "name": a.name, "enabled": a.enabled, "imap_host": a.imap_host, "imap_port": a.imap_port, "smtp_host": a.smtp_host, "smtp_port": a.smtp_port,
            "username": a.username, "instructions": a.instructions, "signature": a.signature, "mode": a.mode, "poll_minutes": a.poll_minutes,
            "max_per_day": a.max_per_day, "last_error": a.last_error}


@router.get("/email")
async def list_email(user: User = Depends(rate_limit), db: AsyncSession = Depends(get_db)):
    return [_email_dict(a) for a in (await db.scalars(select(EmailAutomation).where(EmailAutomation.user_id == user.id))).all()]


async def _save_email(a: EmailAutomation, body: EmailIn, user: User, db: AsyncSession):
    if body.mode not in ("draft", "approve", "send"):
        raise HTTPException(400, "Mode must be draft, approve or send")
    if not a.id and not body.password:
        raise HTTPException(400, "Enter the mailbox password (use an app password)")
    pw = body.password
    if body.enabled:
        if not user.email_verified:
            raise HTTPException(403, "Please confirm your email first")
        from ..security import decrypt
        plain = pw or decrypt(a.password_enc)
        err = await asyncio.to_thread(email_assistant.test_connection, {"imap_host": body.imap_host, "imap_port": body.imap_port, "smtp_host": body.smtp_host,
                                                                          "smtp_port": body.smtp_port, "username": body.username, "password": plain})
        if err:
            raise HTTPException(400, err)
    changed = a.username != body.username or a.imap_host != body.imap_host
    for f in ("name", "imap_host", "imap_port", "smtp_host", "smtp_port", "username", "instructions", "signature", "mode", "poll_minutes", "max_per_day"):
        setattr(a, f, getattr(body, f))
    if pw:
        a.password_enc = encrypt(pw)
    if changed:
        a.last_uid = 0     # a different mailbox: start from "now" again, never answer its old mail
    a.enabled, a.next_poll_at = body.enabled, None
    a.user_id = user.id


@router.post("/email")
async def create_email(body: EmailIn, user: User = Depends(rate_limit), db: AsyncSession = Depends(get_db)):
    if len((await db.scalars(select(EmailAutomation.id).where(EmailAutomation.user_id == user.id))).all()) >= 3:
        raise HTTPException(400, "You can connect up to 3 mailboxes")
    a = EmailAutomation(imap_host="", smtp_host="", username="", password_enc="")
    await _save_email(a, body, user, db)
    db.add(a)
    await db.commit()
    return _email_dict(a)


@router.put("/email/{eid}")
async def update_email(eid: str, body: EmailIn, user: User = Depends(rate_limit), db: AsyncSession = Depends(get_db)):
    a = await db.get(EmailAutomation, eid)
    if not a or a.user_id != user.id:
        raise HTTPException(404, "Not found")
    await _save_email(a, body, user, db)
    await db.commit()
    return _email_dict(a)


@router.delete("/email/{eid}")
async def delete_email(eid: str, user: User = Depends(rate_limit), db: AsyncSession = Depends(get_db)):
    a = await db.get(EmailAutomation, eid)
    if not a or a.user_id != user.id:
        raise HTTPException(404, "Not found")
    await db.delete(a)
    await db.commit()
    return {"ok": True}


@router.get("/email/{eid}/logs")
async def email_logs(eid: str, user: User = Depends(rate_limit), db: AsyncSession = Depends(get_db)):
    a = await db.get(EmailAutomation, eid)
    if not a or a.user_id != user.id:
        raise HTTPException(404, "Not found")
    rows = (await db.scalars(select(EmailLog).where(EmailLog.automation_id == eid).order_by(EmailLog.id.desc()).limit(50))).all()
    return [{"from": r.from_addr, "subject": r.subject, "action": r.action, "reason": r.reason, "reply": r.reply_text, "at": r.created_at} for r in rows]
