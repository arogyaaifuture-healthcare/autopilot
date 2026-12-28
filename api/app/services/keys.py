"""Bring-your-own-key. The worker loads the job owner's keys into a context variable; provider code asks keys.pick(...)
so a user's own key is used when they have one (and the step costs them 0 credits)."""
from contextvars import ContextVar

from sqlalchemy import select

from ..models import UserKey
from ..security import decrypt

PROVIDERS = ("anthropic", "elevenlabs", "sarvam", "google_tts", "openai", "runway", "pexels", "pixabay")
_cur: ContextVar[dict] = ContextVar("user_keys", default={})


async def load(db, user_id: str) -> dict:
    rows = (await db.scalars(select(UserKey).where(UserKey.user_id == user_id))).all()
    out = {}
    for r in rows:
        try:
            out[r.provider] = decrypt(r.key_enc)
        except Exception:
            continue
    return out


async def providers_for(db, user_id: str) -> set[str]:
    return set((await db.scalars(select(UserKey.provider).where(UserKey.user_id == user_id))).all())


def loaded() -> set[str]:
    return set(_cur.get())


def use(keys: dict) -> None:
    _cur.set(dict(keys))


def pick(provider: str, platform_value: str) -> str:
    return _cur.get().get(provider) or platform_value


def mine(provider: str) -> bool:
    return bool(_cur.get().get(provider))
