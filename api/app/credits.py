from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from .models import LedgerEntry, User


class InsufficientCredits(Exception):
    def __init__(self, needed: int, available: int):
        self.needed, self.available = needed, available
        super().__init__(f"need {needed}, have {available}")


async def balance(db: AsyncSession, user_id: str) -> int:
    return int(await db.scalar(select(func.coalesce(func.sum(LedgerEntry.delta), 0)).where(LedgerEntry.user_id == user_id)))


async def apply(db: AsyncSession, user_id: str, delta: int, reason: str, key: str, job_id: str | None = None) -> LedgerEntry:
    """Idempotent. Locks the user row so two parallel jobs cannot overspend. Caller commits."""
    await db.execute(select(User.id).where(User.id == user_id).with_for_update())
    existing = await db.scalar(select(LedgerEntry).where(LedgerEntry.idempotency_key == key))
    if existing:
        return existing
    if delta < 0:
        have = await balance(db, user_id)
        if have + delta < 0:
            raise InsufficientCredits(-delta, have)
    entry = LedgerEntry(user_id=user_id, delta=delta, reason=reason, job_id=job_id, idempotency_key=key)
    db.add(entry)
    await db.flush()
    return entry
