"""Keeps a shared provider allowance from turning into a surprise bill."""
import hashlib
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert

from ..db import SessionLocal
from ..models import Usage


def fingerprint(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()[:32]


def _month() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m")


async def has_room(db, key: str, amount: int, limit: int) -> bool:
    """Whether `amount` more would still fit this month (used to pick a voice before the work starts)."""
    if not limit:
        return True
    used = await db.scalar(select(Usage.amount).where(Usage.key == key, Usage.month == _month()))
    return (used or 0) + amount <= limit


async def first_time(db, key: str) -> bool:
    """True only the first time ever this key is seen. Runs in the caller's transaction."""
    q = insert(Usage).values(key=key, month="once", amount=1).on_conflict_do_nothing().returning(Usage.amount)
    return (await db.execute(q)).first() is not None


async def take(key: str, amount: int, limit: int) -> bool:
    """Count `amount` against this calendar month. False (and nothing counted) if it would pass `limit`. 0 = no limit."""
    if limit and amount > limit:
        return False
    month = _month()
    q = insert(Usage).values(key=key, month=month, amount=amount)
    q = q.on_conflict_do_update(index_elements=["key", "month"], set_={"amount": Usage.amount + amount},
                                where=(Usage.amount + amount <= limit) if limit else None).returning(Usage.amount)
    async with SessionLocal() as db:
        row = (await db.execute(q)).first()
        await db.commit()
    return row is not None
