"""One-off creator tools: transcript cut list and chapters, retention file, title check, outlier videos, Shorts finder."""
import re

import httpx
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from ..config import settings
from ..db import get_db
from ..deps import rate_limit
from ..models import User
from ..services import channels, keys, usage, youtube
from ..services import pure_quality as Q
from ..services import pure_tools as T
from .studio import _enqueue

router = APIRouter(prefix="/tools", tags=["tools"])
MAX_TEXT = 300_000


class TranscriptIn(BaseModel):
    transcript: str = Field(max_length=MAX_TEXT)
    floor: float = Field(default=0.45, ge=0.1, le=5)
    target: int = Field(default=7, ge=3, le=20)


def _cues(text: str):
    try:
        return T.parse_transcript(text)
    except ValueError as e:
        raise HTTPException(400, str(e))


@router.post("/transcript")
def transcript(body: TranscriptIn, user: User = Depends(rate_limit)):
    cues = _cues(body.transcript)
    return {"edit": T.dead_air(cues, body.floor), "chapters": T.chapters(cues, body.target)}


class RetentionIn(BaseModel):
    csv: str = Field(max_length=MAX_TEXT)
    duration: float | None = Field(default=None, gt=0, le=86400)
    transcript: str = Field(default="", max_length=MAX_TEXT)


@router.post("/retention")
def retention(body: RetentionIn, user: User = Depends(rate_limit)):
    cues = _cues(body.transcript) if body.transcript.strip() else None
    try:
        return T.retention(T.parse_retention(body.csv), body.duration, cues)
    except ValueError as e:
        raise HTTPException(400, str(e))


class TitleIn(BaseModel):
    titles: list[str] = Field(min_length=1, max_length=20)
    thumbnail: str = Field(default="", max_length=100)


@router.post("/titles")
def titles(body: TitleIn, user: User = Depends(rate_limit)):
    out = []
    for t in (x.strip()[:200] for x in body.titles if x.strip()):
        notes = []
        if len(t) > 60:
            notes.append("Cut off on desktop search after 60 characters")
        elif len(t) > 40:
            notes.append("Cut off on the phone home screen after 40 characters")
        if len(body.thumbnail.split()) > 3:
            notes.append("Keep the thumbnail to 3 words")
        if {w for w in t.lower().split() if len(w) > 3} & set(body.thumbnail.lower().split()):
            notes.append("The thumbnail repeats the title")
        out.append({"title": t, "score": Q.title_score(t, body.thumbnail), "notes": notes, "formula": T.formula(t)})
    return {"titles": sorted(out, key=lambda x: -x["score"])}


class CompetitorsIn(BaseModel):
    handles: list[str] = Field(min_length=1, max_length=5)


@router.post("/competitors")
async def competitors(body: CompetitorsIn, user: User = Depends(rate_limit), db: AsyncSession = Depends(get_db)):
    """Public listings of the channels named, read through the YouTube API."""
    handles = []
    for h in body.handles:
        m = re.search(r"@[\w.\-]{3,30}", h if "@" in h else "@" + h.strip())
        if not m:
            raise HTTPException(400, f"'{h[:40]}' is not a channel handle like @name")
        handles.append(m.group(0))
    acct = await channels.google_account(db, user.id)
    if not acct:
        raise HTTPException(400, "Connect YouTube first")
    if not await usage.take(f"ytread:{youtube.quota_day()}", 3 * len(handles), 1500):
        raise HTTPException(429, "Today's YouTube limit for this service is used up. Try again tomorrow.")
    try:
        videos, missing = await youtube.public_uploads(await youtube.access_token(db, acct), handles)
    except (youtube.YouTubeError, httpx.HTTPError) as e:
        raise HTTPException(502, str(e) or "No answer from YouTube")
    return {**T.outliers(videos), "not_found": missing}


class ShortsIn(BaseModel):
    transcript: str = Field(max_length=60_000)


@router.post("/shorts")
async def shorts(body: ShortsIn, user: User = Depends(rate_limit), db: AsyncSession = Depends(get_db)):
    cues = _cues(body.transcript)
    cost = 0 if "anthropic" in await keys.providers_for(db, user.id) else settings.shorts_find_credits
    return await _enqueue(db, user, "find_shorts", {"cues": cues}, cost)
