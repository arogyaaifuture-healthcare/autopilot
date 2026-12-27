from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..db import get_db
from ..deps import rate_limit
from ..models import User, UserKey
from ..security import decrypt, encrypt
from ..services.keys import PROVIDERS

router = APIRouter(prefix="/account", tags=["account"])
LABEL = {"anthropic": "Claude (script writing)", "elevenlabs": "ElevenLabs (voice)", "sarvam": "Sarvam (voice)", "google_tts": "Google Cloud (voice)", "openai": "OpenAI (AI images)",
         "runway": "Runway (AI video clips)", "pexels": "Pexels (stock footage)", "pixabay": "Pixabay (stock footage)"}


@router.get("/keys")
async def list_keys(user: User = Depends(rate_limit), db: AsyncSession = Depends(get_db)):
    rows = {r.provider: r for r in (await db.scalars(select(UserKey).where(UserKey.user_id == user.id))).all()}
    out = []
    for p in PROVIDERS:
        r = rows.get(p)
        tail = ""
        if r:
            try:
                tail = decrypt(r.key_enc)[-4:]
            except Exception:
                tail = ""
        out.append({"provider": p, "label": LABEL[p], "connected": bool(r), "masked": f"••••{tail}" if r else None})
    return out


class KeyIn(BaseModel):
    key: str = Field(min_length=8, max_length=500)


@router.put("/keys/{provider}")
async def set_key(provider: str, body: KeyIn, user: User = Depends(rate_limit), db: AsyncSession = Depends(get_db)):
    if provider not in PROVIDERS:
        raise HTTPException(404, "Unknown provider")
    row = await db.scalar(select(UserKey).where(UserKey.user_id == user.id, UserKey.provider == provider))
    enc = encrypt(body.key.strip())
    if row:
        row.key_enc = enc
    else:
        db.add(UserKey(user_id=user.id, provider=provider, key_enc=enc))
    await db.commit()
    return {"ok": True}


@router.delete("/keys/{provider}")
async def delete_key(provider: str, user: User = Depends(rate_limit), db: AsyncSession = Depends(get_db)):
    await db.execute(delete(UserKey).where(UserKey.user_id == user.id, UserKey.provider == provider))
    await db.commit()
    return {"ok": True}
