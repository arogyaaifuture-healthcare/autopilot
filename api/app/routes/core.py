from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from .. import credits
from ..config import settings
from ..db import get_db
from ..deps import current_user, rate_limit
from ..models import Job, OAuthAccount, User
from ..providers import registry
from .admin import is_admin

router = APIRouter(tags=["core"])
LANGS = {"en", "hi", "bn", "pa", "ta", "te", "mr", "gu", "kn", "ml"}


class PreviewIn(BaseModel):
    minutes: int = Field(ge=1, le=settings.max_video_minutes)
    language: str = "en"
    mode: str = "balanced"
    overrides: dict[str, str] = {}


def _preview(b: PreviewIn):
    if b.language not in LANGS:
        raise HTTPException(400, "Unsupported language")
    if b.mode not in registry.MODES:
        raise HTTPException(400, "Mode must be free, balanced or best")
    try:
        return registry.preview(b.minutes, b.language, b.mode, b.overrides, off=set() if settings.google_tts_api_key else {"google_tts"})
    except ValueError as e:
        raise HTTPException(400, str(e))


@router.get("/me")
async def me(user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    accts = (await db.scalars(select(OAuthAccount).where(OAuthAccount.user_id == user.id))).all()
    return {"id": user.id, "name": user.name, "email": user.email, "email_verified": user.email_verified,
            "connected": [{"id": a.id, "provider": a.provider, "name": a.channel_title or a.display_name} for a in accts],
            "credits": await credits.balance(db, user.id), "is_admin": is_admin(user),
            "uploads_locked_private": not settings.youtube_audit_passed, "video_keep_days": settings.video_keep_days}


@router.post("/cost-preview")
async def cost_preview(body: PreviewIn, user: User = Depends(rate_limit)):
    return _preview(body)


@router.get("/jobs/{job_id}")
async def get_job(job_id: str, user: User = Depends(rate_limit), db: AsyncSession = Depends(get_db)):
    job = await db.get(Job, job_id)
    if not job or job.user_id != user.id:
        raise HTTPException(404, "Job not found")
    return {"id": job.id, "status": job.status, "progress": job.progress, "error": job.error, "result": job.result}
