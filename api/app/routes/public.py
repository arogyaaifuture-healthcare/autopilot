from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse
from sqlalchemy.ext.asyncio import AsyncSession

from ..config import settings
from ..db import get_db
from ..models import Video
from ..security import read_purpose_token

router = APIRouter(tags=["public"])


@router.api_route("/public/m/{token}/video.mp4", methods=["GET", "HEAD"])
async def public_video(token: str, db: AsyncSession = Depends(get_db)):
    """Time-limited link (3 hours) so Instagram's servers can fetch the file. The token is the only credential."""
    d = read_purpose_token(token, "media")
    v = await db.get(Video, d["sub"]) if d else None
    if not v:
        raise HTTPException(404)
    root = Path(settings.media_dir).resolve()
    p = (root / v.rel_dir / "final.mp4").resolve()
    if root not in p.parents or not p.is_file():
        raise HTTPException(404)
    return FileResponse(p, media_type="video/mp4")
