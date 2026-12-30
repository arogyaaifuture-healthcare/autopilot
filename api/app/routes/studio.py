import math
from datetime import datetime, timedelta, timezone

from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse
from sqlalchemy.exc import IntegrityError
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from .. import credits
from ..config import settings
from ..db import get_db
from ..deps import rate_limit
from ..models import Job, OAuthAccount, Script, Topic, User, Video
from ..providers import registry
from ..services import channels, costing, keys, tts
from ..services.pure_upload import validate_upload
from .core import LANGS

router = APIRouter(prefix="/studio", tags=["studio"])


async def _enqueue(db: AsyncSession, user: User, kind: str, payload: dict, cost: int) -> dict:
    if cost and not user.email_verified:
        raise HTTPException(403, "Please confirm your email first (check your inbox).")
    active = await db.scalar(select(Job).where(Job.user_id == user.id, Job.kind == kind, Job.status.in_(["queued", "running"])))
    if active:  # no double-clicks, no double charges
        return {"id": active.id, "status": active.status, "credits_reserved": 0, "already_running": True}
    payload = {**payload, "channel_id": await channels.current_channel_id(db, user.id),
               "own_keys": sorted(await keys.providers_for(db, user.id))}      # the price assumed these keys   # switching channel later must not affect this job
    job = Job(user_id=user.id, kind=kind, payload=payload, credits_reserved=cost)
    db.add(job)
    try:
        await db.flush()  # the partial unique index rejects a second active job of the same kind
    except IntegrityError:
        await db.rollback()
        active = await db.scalar(select(Job).where(Job.user_id == user.id, Job.kind == kind, Job.status.in_(["queued", "running"])))
        return {"id": active.id if active else None, "status": "running", "credits_reserved": 0, "already_running": True}
    try:
        if cost:
            await credits.apply(db, user.id, -cost, f"{kind}_reserve", f"reserve:{job.id}", job.id)
    except credits.InsufficientCredits as e:
        await db.rollback()
        raise HTTPException(402, f"Not enough credits: need {e.needed}, you have {e.available}")
    await db.commit()
    return {"id": job.id, "status": job.status, "credits_reserved": cost}


@router.post("/channel/analyze")
async def analyze(platform: str | None = None, user: User = Depends(rate_limit), db: AsyncSession = Depends(get_db)):
    if platform not in (None, "youtube", "instagram"):
        raise HTTPException(400, "Platform must be youtube or instagram")
    prof = await channels.load_profile(db, user.id, platform)
    fresh = prof and prof.analyzed_at > datetime.now(timezone.utc) - timedelta(hours=settings.analysis_ttl_hours)
    if fresh:
        return {"cached": True}
    return await _enqueue(db, user, "analyze_channel", {"platform": platform} if platform else {}, 0)


@router.get("/channels")
async def list_channels(user: User = Depends(rate_limit), db: AsyncSession = Depends(get_db)):
    current = await channels.google_account(db, user.id)
    return [{"id": a.id, "channel_id": a.channel_id, "title": a.channel_title or a.display_name, "selected": bool(current and a.id == current.id),
             "can_upload": "youtube.upload" in (a.scopes or "")} for a in await channels.google_accounts(db, user.id)]


@router.post("/channels/{account_id}/select")
async def select_channel(account_id: str, user: User = Depends(rate_limit), db: AsyncSession = Depends(get_db)):
    rows = await channels.google_accounts(db, user.id)
    if not any(a.id == account_id for a in rows):
        raise HTTPException(404, "Channel not found")
    for a in rows:
        a.selected = a.id == account_id
    await db.commit()
    return {"ok": True}


@router.get("/channel")
async def channel(user: User = Depends(rate_limit), db: AsyncSession = Depends(get_db)):
    prof = await channels.load_profile(db, user.id)
    return {"profile": prof.data if prof else None, "analyzed_at": prof.analyzed_at if prof else None}


class TopicsIn(BaseModel):
    count: int = Field(default=8, ge=3, le=12)


@router.post("/topics/generate")
async def gen_topics(body: TopicsIn, user: User = Depends(rate_limit), db: AsyncSession = Depends(get_db)):
    if not await channels.load_profile(db, user.id):
        raise HTTPException(400, "Analyse your channel first")
    return await _enqueue(db, user, "find_topics", {"count": body.count}, settings.topics_credit_cost)


@router.get("/topics")
async def topics(user: User = Depends(rate_limit), db: AsyncSession = Depends(get_db)):
    rows = (await db.scalars(select(Topic).where(Topic.user_id == user.id, Topic.status != "rejected").order_by(Topic.created_at.desc()).limit(50))).all()
    cid = await channels.current_channel_id(db, user.id)
    return [{**t.data, "id": t.id, "title": t.title, "status": t.status} for t in rows
            if (t.data or {}).get("channel_id", "") in ("", cid)]  # our fields win over model output


@router.post("/topics/{tid}/{action}")
async def topic_action(tid: str, action: str, user: User = Depends(rate_limit), db: AsyncSession = Depends(get_db)):
    if action not in ("approve", "reject"):
        raise HTTPException(404)
    t = await db.get(Topic, tid)
    if not t or t.user_id != user.id:
        raise HTTPException(404, "Topic not found")
    t.status = "approved" if action == "approve" else "rejected"
    await db.commit()
    return {"id": t.id, "status": t.status}


class ScriptIn(BaseModel):
    topic_id: str
    minutes: int = Field(ge=1, le=settings.max_video_minutes)
    language: str = "en"


@router.post("/scripts")
async def make_script(body: ScriptIn, user: User = Depends(rate_limit), db: AsyncSession = Depends(get_db)):
    if body.language not in LANGS:
        raise HTTPException(400, "Unsupported language")
    t = await db.get(Topic, body.topic_id)
    if not t or t.user_id != user.id:
        raise HTTPException(404, "Topic not found")
    if t.status != "approved":
        raise HTTPException(409, "Approve the topic first")
    cost = math.ceil(body.minutes * 1.0)  # matches llm_premium in the provider registry
    return await _enqueue(db, user, "write_script", body.model_dump(), cost)


@router.get("/scripts")
async def list_scripts(user: User = Depends(rate_limit), db: AsyncSession = Depends(get_db)):
    rows = (await db.scalars(select(Script).where(Script.user_id == user.id).order_by(Script.created_at.desc()).limit(30))).all()
    return [{"id": s.id, "title": s.content.get("title"), "language": s.language, "minutes": s.minutes, "status": s.status} for s in rows]


@router.get("/scripts/{sid}")
async def get_script(sid: str, user: User = Depends(rate_limit), db: AsyncSession = Depends(get_db)):
    s = await db.get(Script, sid)
    if not s or s.user_id != user.id:
        raise HTTPException(404, "Script not found")
    return {"id": s.id, "topic_id": s.topic_id, "language": s.language, "minutes": s.minutes, "status": s.status, **s.content}


class SceneEdit(BaseModel):
    n: int
    narration: str = Field(max_length=2000)
    visual_hint: str = Field(default="", max_length=500)


@router.put("/scripts/{sid}")
async def edit_script(sid: str, scenes: list[SceneEdit], user: User = Depends(rate_limit), db: AsyncSession = Depends(get_db)):
    s = await db.get(Script, sid)
    if not s or s.user_id != user.id:
        raise HTTPException(404, "Script not found")
    if s.status == "approved":
        raise HTTPException(409, "Script already approved")
    by_n = {e.n: e for e in scenes}
    c = dict(s.content)
    c["scenes"] = [{**sc, "narration": by_n[sc["n"]].narration, "visual_hint": by_n[sc["n"]].visual_hint} if sc["n"] in by_n else sc for sc in c["scenes"]]
    s.content = c  # reassign so SQLAlchemy sees the JSON change
    await db.commit()
    return {"ok": True}


@router.post("/scripts/{sid}/approve")
async def approve_script(sid: str, user: User = Depends(rate_limit), db: AsyncSession = Depends(get_db)):
    s = await db.get(Script, sid)
    if not s or s.user_id != user.id:
        raise HTTPException(404, "Script not found")
    s.status = "approved"
    await db.commit()
    return {"id": s.id, "status": s.status}


# ---------------- Phase 3: voice, video ----------------
@router.get("/voices")
async def voices(provider: str = "elevenlabs", lang: str = "hi", user: User = Depends(rate_limit), db: AsyncSession = Depends(get_db)):
    if provider not in ("elevenlabs", "sarvam", "google"):
        raise HTTPException(400, "Unknown provider")
    keys.use(await keys.load(db, user.id))      # list the user's own ElevenLabs voices when they brought their own key
    return await tts.list_voices(provider, lang)


class VideoIn(BaseModel):
    script_id: str
    format: str = "landscape"        # landscape (16:9) | portrait (9:16 Shorts/Reels)
    resolution: int = 1080           # 720 | 1080
    voice_provider: str = "auto"     # auto | elevenlabs | sarvam | google
    voice_id: str = Field(default="", max_length=64)
    music_mood: str = "off"          # off | calm | uplift | dark | library
    style: str = "cinematic"         # cinematic | clean
    ai_fallback: bool = False        # allow paid AI images when no free footage is found
    ai_clips: int = Field(default=0, ge=0, le=40)   # how many scenes may become AI video clips (paid)
    mode: str = "balanced"


async def _video_plan(body: VideoIn, user: User, db: AsyncSession):
    if body.format not in ("landscape", "portrait") or body.resolution not in (720, 1080):
        raise HTTPException(400, "Choose landscape or portrait, and 720 or 1080")
    if body.music_mood not in costing.MUSIC_MOODS or body.style not in costing.STYLES:
        raise HTTPException(400, "Unknown music or style option")
    s = await db.get(Script, body.script_id)
    if not s or s.user_id != user.id:
        raise HTTPException(404, "Script not found")
    if s.status != "approved":
        raise HTTPException(409, "Approve the script first")
    try:
        plan = costing.video_plan(s, mode=body.mode, voice_provider=body.voice_provider, ai_fallback=body.ai_fallback,
                                  ai_clips=body.ai_clips, user_providers=await keys.providers_for(db, user.id),
                                  google_full=await costing.google_full(db, s))
    except ValueError as e:
        raise HTTPException(400, str(e))
    return s, plan


@router.post("/videos/cost")
async def video_cost(body: VideoIn, user: User = Depends(rate_limit), db: AsyncSession = Depends(get_db)):
    _, plan = await _video_plan(body, user, db)
    return plan


@router.post("/videos")
async def make_video(body: VideoIn, user: User = Depends(rate_limit), db: AsyncSession = Depends(get_db)):
    s, plan = await _video_plan(body, user, db)
    return await _enqueue(db, user, "produce_video", {
        "script_id": s.id, "format": body.format, "resolution": body.resolution, "voice_provider": plan["voice_provider"],
        "voice_id": body.voice_id, "music_mood": body.music_mood, "style": body.style, "ai_fallback": body.ai_fallback,
        "ai_clips": plan["ai"]["clips"], "ai_reserved": plan["ai_reserved"]}, plan["total_credits"])


def _vdict(v: Video) -> dict:
    return {"id": v.id, "title": v.title, "language": v.language, "format": v.fmt, "resolution": v.resolution,
            "duration": v.duration, "size_bytes": v.size_bytes, "attributions": v.attributions, "created_at": v.created_at,
            "by_source": (v.meta or {}).get("by_source", {}), "ai_images": (v.meta or {}).get("ai_images", 0),
            "ai_clips": (v.meta or {}).get("ai_clips", 0), "style": (v.meta or {}).get("style"), "instagram": v.ig,
            "seo": v.seo, "thumbnails": v.thumbnails or [], "youtube": v.youtube,
            "files_removed": bool((v.meta or {}).get("files_removed")),
            "expires_at": v.created_at + timedelta(days=settings.video_keep_days) if settings.video_keep_days > 0 else None}


@router.get("/videos")
async def list_videos(user: User = Depends(rate_limit), db: AsyncSession = Depends(get_db)):
    rows = (await db.scalars(select(Video).where(Video.user_id == user.id).order_by(Video.created_at.desc()).limit(50))).all()
    return [_vdict(v) for v in rows]


async def _own_file(vid: str, name: str, user: User, db: AsyncSession) -> tuple[Video, Path]:
    v = await db.get(Video, vid)
    if not v or v.user_id != user.id:
        raise HTTPException(404, "Video not found")
    root = Path(settings.media_dir).resolve()
    p = (root / v.rel_dir / name).resolve()
    if root not in p.parents or not p.is_file():  # path traversal guard + missing file
        raise HTTPException(404, "File not found")
    return v, p


@router.get("/videos/{vid}/file")
async def video_file(vid: str, user: User = Depends(rate_limit), db: AsyncSession = Depends(get_db)):
    _, p = await _own_file(vid, "final.mp4", user, db)
    return FileResponse(p, media_type="video/mp4")  # supports Range requests, so seeking works


@router.get("/videos/{vid}/poster")
async def video_poster(vid: str, user: User = Depends(rate_limit), db: AsyncSession = Depends(get_db)):
    _, p = await _own_file(vid, "poster.jpg", user, db)
    return FileResponse(p, media_type="image/jpeg")


@router.get("/videos/{vid}/captions")
async def video_captions(vid: str, user: User = Depends(rate_limit), db: AsyncSession = Depends(get_db)):
    _, p = await _own_file(vid, "captions.srt", user, db)
    return FileResponse(p, media_type="application/x-subrip", filename="captions.srt")


@router.delete("/videos/{vid}")
async def delete_video(vid: str, user: User = Depends(rate_limit), db: AsyncSession = Depends(get_db)):
    v = await db.get(Video, vid)
    if not v or v.user_id != user.id:
        raise HTTPException(404, "Video not found")
    import shutil
    root = Path(settings.media_dir).resolve()
    d = (root / v.rel_dir).resolve()
    if root in d.parents:
        shutil.rmtree(d, ignore_errors=True)
    await db.delete(v)
    await db.commit()
    return {"ok": True}


# ---------------- Phase 4: SEO, thumbnails, publish ----------------
def _need_file(v: Video) -> None:
    if (v.meta or {}).get("files_removed"):
        raise HTTPException(410, "This video's file was deleted to free space. Make the video again.")


async def _owned_video(vid: str, user: User, db: AsyncSession) -> Video:
    v = await db.get(Video, vid)
    if not v or v.user_id != user.id:
        raise HTTPException(404, "Video not found")
    return v


@router.post("/videos/{vid}/seo")
async def make_seo(vid: str, user: User = Depends(rate_limit), db: AsyncSession = Depends(get_db)):
    await _owned_video(vid, user, db)
    return await _enqueue(db, user, "seo_pack", {"video_id": vid}, settings.seo_credit_cost)


class ThumbIn(BaseModel):
    hooks: list[str] = Field(default_factory=list, max_length=3)
    ai: bool = False


@router.post("/videos/{vid}/thumbnails")
async def make_thumbs(vid: str, body: ThumbIn, user: User = Depends(rate_limit), db: AsyncSession = Depends(get_db)):
    v = await _owned_video(vid, user, db)
    _need_file(v)
    if v.fmt != "landscape":
        raise HTTPException(400, "Custom thumbnails are for 16:9 videos. Shorts and Reels use a frame from the video.")
    if body.ai and not settings.openai_api_key:
        raise HTTPException(400, "AI images aren't set up on this server yet")
    return await _enqueue(db, user, "make_thumbnails", {"video_id": vid, "hooks": body.hooks[:3], "ai": body.ai}, settings.ai_image_credits if body.ai else 0)


@router.get("/videos/{vid}/thumb/{idx}")
async def thumb_file(vid: str, idx: int, user: User = Depends(rate_limit), db: AsyncSession = Depends(get_db)):
    v = await _owned_video(vid, user, db)
    if idx < 0 or idx >= len(v.thumbnails or []):
        raise HTTPException(404, "Thumbnail not found")
    _, p = await _own_file(vid, v.thumbnails[idx], user, db)
    return FileResponse(p, media_type="image/jpeg")


async def _yt_account(user: User, db: AsyncSession, channel_id: str | None = None):
    return await channels.google_account(db, user.id, channel_id)


@router.get("/youtube/status")
async def youtube_status(user: User = Depends(rate_limit), db: AsyncSession = Depends(get_db)):
    a = await _yt_account(user, db)
    return {"connected": bool(a), "can_upload": bool(a and "youtube.upload" in (a.scopes or ""))}


class UploadIn(BaseModel):
    title: str
    description: str = ""
    tags: list[str] = Field(default_factory=list, max_length=40)
    privacy: str = "private"
    publish_at: str | None = None
    category_id: str = "22"
    synthetic: bool = True
    made_for_kids: bool = False
    thumbnail: str | None = None
    again: bool = False


@router.post("/videos/{vid}/upload")
async def upload(vid: str, body: UploadIn, user: User = Depends(rate_limit), db: AsyncSession = Depends(get_db)):
    v = await _owned_video(vid, user, db)
    _need_file(v)
    a = await _yt_account(user, db, (v.meta or {}).get("channel_id"))
    if not a or "youtube.upload" not in (a.scopes or ""):
        raise HTTPException(409, "Allow uploads first")
    if v.youtube and not body.again:
        raise HTTPException(409, f"Already uploaded: {v.youtube.get('url')}")
    payload = body.model_dump(exclude={"again"})
    try:
        validate_upload(payload)
    except ValueError as e:
        raise HTTPException(400, str(e))
    return await _enqueue(db, user, "upload_video", {"video_id": vid, **payload}, 0)


class IGIn(BaseModel):
    caption: str = Field(default="", max_length=4000)
    share_to_feed: bool = True
    again: bool = False


@router.get("/instagram/status")
async def instagram_status(user: User = Depends(rate_limit), db: AsyncSession = Depends(get_db)):
    a = await db.scalar(select(OAuthAccount).where(OAuthAccount.user_id == user.id, OAuthAccount.provider == "instagram"))
    return {"connected": bool(a), "can_publish": bool(a and "content_publish" in (a.scopes or "")), "username": a.display_name if a else None}


@router.post("/videos/{vid}/instagram")
async def publish_instagram_reel(vid: str, body: IGIn, user: User = Depends(rate_limit), db: AsyncSession = Depends(get_db)):
    v = await _owned_video(vid, user, db)
    _need_file(v)
    if v.fmt != "portrait":
        raise HTTPException(400, "Instagram Reels need a vertical 9:16 video. Make this video in the Shorts / Reels format.")
    a = await db.scalar(select(OAuthAccount).where(OAuthAccount.user_id == user.id, OAuthAccount.provider == "instagram"))
    if not a or "content_publish" not in (a.scopes or ""):
        raise HTTPException(409, "Connect Instagram first")
    if v.ig and not body.again:
        raise HTTPException(409, f"Already published: {v.ig.get('permalink')}")
    return await _enqueue(db, user, "publish_instagram", {"video_id": vid, "caption": body.caption, "share_to_feed": body.share_to_feed}, 0)
