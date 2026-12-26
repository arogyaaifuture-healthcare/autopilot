"""Which YouTube channel a request or job is about. One CreatorFlow account can connect several channels."""
from contextvars import ContextVar

from sqlalchemy import select

from ..models import ChannelProfile, OAuthAccount

_cur: ContextVar[str] = ContextVar("channel_id", default="")


def use(channel_id: str | None) -> None:
    """Set by the worker for each job, so every step of that job talks to the same channel."""
    _cur.set(channel_id or "")


async def google_accounts(db, user_id: str) -> list[OAuthAccount]:
    return list((await db.scalars(select(OAuthAccount).where(OAuthAccount.user_id == user_id, OAuthAccount.provider == "google")
                                  .order_by(OAuthAccount.channel_title, OAuthAccount.id))).all())


async def google_account(db, user_id: str, channel_id: str | None = None) -> OAuthAccount | None:
    """The asked-for channel, else the job's channel, else the one selected in Studio.
    An explicit channel that is no longer connected returns None: never fall back to a different channel."""
    rows = await google_accounts(db, user_id)
    wanted = channel_id or _cur.get()
    if wanted:
        return next((a for a in rows if a.channel_id == wanted), None)
    return next((a for a in rows if a.selected), rows[0] if rows else None)


async def current_channel_id(db, user_id: str) -> str:
    a = await google_account(db, user_id)
    return a.channel_id if a else ""


async def load_profile(db, user_id: str, platform: str | None = None) -> ChannelProfile | None:
    """Latest analysis for the current channel (or the Instagram account)."""
    cid = await current_channel_id(db, user_id)
    keys = ["instagram"] if platform == "instagram" else [cid] if platform == "youtube" else [cid, "instagram"]
    return await db.scalar(select(ChannelProfile).where(ChannelProfile.user_id == user_id, ChannelProfile.channel_id.in_(keys))
                           .order_by(ChannelProfile.analyzed_at.desc()).limit(1))
