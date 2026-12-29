"""Channel manager: the owner chooses what is handled, and approves whatever is set to "ask"."""
from datetime import datetime, timedelta, timezone
from urllib.parse import urlencode

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from ..config import settings
from ..db import get_db
from ..deps import rate_limit
from ..models import AutopilotRun, ChannelAssistant, CommentItem, EmailAutomation, EmailLog, Job, User, VideoSuggestion
from ..security import decrypt
from ..services import channels, comments, email_assistant, keys, manager
from ..services import pure_comments as P
from ..services import pure_email as E
from ..services.netguard import check_mail_server
from .studio import _enqueue

router = APIRouter(prefix="/manage", tags=["manage"])


async def _own_channel(db, user: User, channel_id: str):
    acct = await channels.google_account(db, user.id, channel_id) if channel_id else None
    if not acct:
        raise HTTPException(404, "Channel not found")
    return acct


@router.get("")
async def overview(user: User = Depends(rate_limit), db: AsyncSession = Depends(get_db)):
    out = []
    for acct in await channels.google_accounts(db, user.id):
        if not acct.channel_id:
            continue
        a = await db.get(ChannelAssistant, (user.id, acct.channel_id))
        out.append({"channel_id": acct.channel_id, "title": acct.channel_title or acct.display_name,
                    "can_manage": comments.SCOPE in (acct.scopes or ""), "enabled": bool(a and a.enabled),
                    "modes": P.clean_modes(a.modes if a else None), "voice": a.voice if a else "",
                    "daily_limit": a.daily_limit if a else 20, "last_error": a.last_error if a else None, "audit": a.audit if a else None,
                    "video_mode": a.video_mode if a else "off", "weekly_report": bool(a and a.weekly_report),
                    "manage_error": a.manage_error if a else None})
    return {"channels": out, "batch_credits": settings.comment_batch_credits, "batch_size": comments.BATCH}


class AssistantIn(BaseModel):
    enabled: bool = False
    modes: dict = Field(default_factory=dict)
    voice: str = Field(default="", max_length=3000)
    daily_limit: int = Field(default=20, ge=1, le=50)
    video_mode: str = Field(default="off", pattern="^(off|ask|auto)$")
    weekly_report: bool = False


@router.post("/channels/{channel_id}")
async def save(channel_id: str, body: AssistantIn, user: User = Depends(rate_limit), db: AsyncSession = Depends(get_db)):
    acct = await _own_channel(db, user, channel_id)
    if (body.enabled or body.weekly_report or body.video_mode != "off") and not user.email_verified:
        raise HTTPException(403, "Please confirm your email first")
    if body.enabled or body.video_mode != "off":
        if comments.SCOPE not in (acct.scopes or ""):
            raise HTTPException(400, "Allow channel management for this channel first")
    try:
        modes = P.clean_modes(body.modes)
    except ValueError as e:
        raise HTTPException(400, str(e))
    a = await db.get(ChannelAssistant, (user.id, channel_id))
    if not a:
        a = ChannelAssistant(user_id=user.id, channel_id=channel_id)
        db.add(a)
    if body.enabled and not a.enabled:       # only comments from now on: switching on never answers old ones
        a.watch_from, a.next_poll_at = datetime.now(timezone.utc), None
    a.enabled, a.modes, a.voice, a.daily_limit = body.enabled, modes, body.voice.strip(), body.daily_limit
    if a.video_mode in (None, "off") and body.video_mode != "off":
        a.next_care_at = None
    a.video_mode, a.weekly_report = body.video_mode, body.weekly_report
    await db.commit()
    return {"ok": True}


@router.post("/channels/{channel_id}/check")
async def check(channel_id: str, user: User = Depends(rate_limit), db: AsyncSession = Depends(get_db)):
    await _own_channel(db, user, channel_id)
    running = await db.scalar(select(Job).where(Job.user_id == user.id, Job.kind == "channel_check", Job.status.in_(["queued", "running"])))
    if running and running.payload.get("channel_id") != channel_id:    # never show one channel's result under another
        raise HTTPException(409, "Another channel is being checked. Try again when it has finished.")
    channels.use(channel_id)      # this request only: the channel chosen in Studio stays as it is
    cost = 0 if "anthropic" in await keys.providers_for(db, user.id) else settings.channel_check_credits
    return await _enqueue(db, user, "channel_check", {}, cost)


@router.get("/inbox")
async def inbox(user: User = Depends(rate_limit), db: AsyncSession = Depends(get_db)):
    """Everything waiting for the owner, plus what was recently done."""
    since = datetime.now(timezone.utc) - timedelta(days=7)
    rows = (await db.scalars(select(CommentItem).where(CommentItem.user_id == user.id, CommentItem.created_at >= since, CommentItem.status != "skipped")
                             .order_by(CommentItem.created_at.desc()).limit(100))).all()
    mails = (await db.scalars(select(EmailLog).where(EmailLog.user_id == user.id, EmailLog.action == "pending")
                              .order_by(EmailLog.id.desc()).limit(50))).all()
    texts = (await db.scalars(select(VideoSuggestion).where(VideoSuggestion.user_id == user.id, VideoSuggestion.status.in_(["pending", "failed"]))
                              .order_by(VideoSuggestion.created_at.desc()).limit(30))).all()
    videos = (await db.scalars(select(AutopilotRun.id).where(AutopilotRun.user_id == user.id, AutopilotRun.status == "review"))).all()
    return {"comments": [{"id": r.id, "author": r.author, "text": r.text, "category": r.category, "action": r.action, "reply": r.reply_text,
                          "status": r.status, "error": r.error, "video_id": r.video_id} for r in rows],
            "emails": [{"id": m.id, "from": m.from_addr, "subject": m.subject, "reply": m.reply_text, "received": (m.meta or {}).get("excerpt", "")} for m in mails],
            "videos_waiting": len(videos),
            "video_texts": [{"id": t.id, "video_id": t.video_id, "old": t.old, "new": t.new, "error": t.error} for t in texts]}


class Decide(BaseModel):
    reply: str | None = Field(default=None, max_length=4000)


@router.post("/comments/{item_id}/approve")
async def approve_comment(item_id: str, body: Decide, user: User = Depends(rate_limit), db: AsyncSession = Depends(get_db)):
    try:
        await comments.execute(db, user.id, item_id, body.reply)
    except comments.CommentError as e:
        raise HTTPException(409, str(e))
    return {"ok": True}


@router.post("/comments/{item_id}/reject")
async def reject_comment(item_id: str, user: User = Depends(rate_limit), db: AsyncSession = Depends(get_db)):
    r = await db.execute(update(CommentItem).where(CommentItem.id == item_id, CommentItem.user_id == user.id,
                                                   CommentItem.status.in_(["pending", "failed"])).values(status="rejected"))
    await db.commit()
    if r.rowcount != 1:
        raise HTTPException(409, "This one was already handled.")
    return {"ok": True}


@router.post("/emails/{log_id}/approve")
async def approve_email(log_id: int, body: Decide, user: User = Depends(rate_limit), db: AsyncSession = Depends(get_db)):
    m = await db.get(EmailLog, log_id)
    a = await db.get(EmailAutomation, m.automation_id) if m and m.user_id == user.id else None
    if not a:
        raise HTTPException(404, "Not found")
    text = (body.reply if body.reply is not None else m.reply_text).strip()
    if not text:
        raise HTTPException(400, "Write a reply first.")
    try:
        check_mail_server(a.smtp_host, a.smtp_port)     # DNS may have changed since setup
    except ValueError as e:
        raise HTTPException(400, str(e))
    won = await db.execute(update(EmailLog).where(EmailLog.id == log_id, EmailLog.action == "pending").values(action="sending", reply_text=text))
    await db.commit()
    if won.rowcount != 1:
        raise HTTPException(409, "This one was already handled.")
    out = E.build_reply(m.meta.get("headers", {}), m.from_addr, a.username, "", text, a.signature)
    sent = await email_assistant._deliver(a.smtp_host, a.smtp_port, a.username, decrypt(a.password_enc), out)
    await db.execute(update(EmailLog).where(EmailLog.id == log_id).values(action="replied" if sent else "pending",
                                                                          reason="" if sent else "could not send through your mail server"))
    await db.commit()
    if not sent:
        raise HTTPException(502, "Your mail server did not accept it. It is still waiting here.")
    return {"ok": True}


@router.post("/emails/{log_id}/reject")
async def reject_email(log_id: int, user: User = Depends(rate_limit), db: AsyncSession = Depends(get_db)):
    r = await db.execute(update(EmailLog).where(EmailLog.id == log_id, EmailLog.user_id == user.id, EmailLog.action == "pending")
                         .values(action="skipped", reason="you rejected the draft"))
    await db.commit()
    if r.rowcount != 1:
        raise HTTPException(409, "This one was already handled.")
    return {"ok": True}


class VideoText(BaseModel):
    title: str = Field(min_length=1, max_length=100)
    description: str = Field(max_length=5000)


@router.post("/videos/{item_id}/approve")
async def approve_video(item_id: str, body: VideoText, user: User = Depends(rate_limit), db: AsyncSession = Depends(get_db)):
    item = await db.get(VideoSuggestion, item_id)
    if not item or item.user_id != user.id:
        raise HTTPException(404, "Not found")
    try:
        await manager.apply(db, user.id, item_id, {"title": body.title, "description": body.description, "tags": item.new.get("tags", [])})
    except (manager.ManageError, manager.youtube.YouTubeError) as e:
        raise HTTPException(409, str(e))
    return {"ok": True}


@router.post("/videos/{item_id}/reject")
async def reject_video(item_id: str, user: User = Depends(rate_limit), db: AsyncSession = Depends(get_db)):
    r = await db.execute(update(VideoSuggestion).where(VideoSuggestion.id == item_id, VideoSuggestion.user_id == user.id,
                                                       VideoSuggestion.status.in_(["pending", "failed"])).values(status="rejected"))
    await db.commit()
    if r.rowcount != 1:
        raise HTTPException(409, "This one was already handled.")
    return {"ok": True}
