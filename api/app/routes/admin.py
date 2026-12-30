"""The owner's page: users, payments, failed jobs, and adding or removing credits.
Only confirmed accounts listed in ADMIN_EMAILS can reach it; everyone else gets "not found"."""
import logging
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from .. import credits
from ..db import get_db
from ..deps import rate_limit
from ..models import Job, LedgerEntry, User, Video
from ..services import upkeep
from .billing import PACKS

log = logging.getLogger("admin")
router = APIRouter(prefix="/admin", tags=["admin"])
PURCHASES = ("purchase_razorpay", "purchase_paypal")


def is_admin(user: User) -> bool:
    return bool(user.email_verified and user.email and user.email.lower() in upkeep.admins())


async def admin(user: User = Depends(rate_limit)) -> User:
    if not is_admin(user):
        raise HTTPException(404, "Not found")
    return user


@router.get("/overview")
async def overview(_: User = Depends(admin), db: AsyncSession = Depends(get_db)):
    now = datetime.now(timezone.utc)

    async def count(model, *where):
        return await db.scalar(select(func.count()).select_from(model).where(*where))

    return {"users": await count(User), "new_users_7d": await count(User, User.created_at >= now - timedelta(days=7)),
            "videos": await count(Video), "queued": await count(Job, Job.status == "queued"),
            "running": await count(Job, Job.status == "running"),
            "failed_24h": await count(Job, Job.status == "failed", Job.updated_at >= now - timedelta(days=1)),
            "purchases_30d": await count(LedgerEntry, LedgerEntry.reason.in_(PURCHASES), LedgerEntry.created_at >= now - timedelta(days=30)),
            "disk_percent": upkeep.disk_percent(), "problems": list((await upkeep.problems(db)).values())}


@router.get("/users")
async def users(q: str = "", _: User = Depends(admin), db: AsyncSession = Depends(get_db)):
    query = select(User).order_by(User.created_at.desc()).limit(50)
    if q.strip():
        term = q.strip().lower()
        query = query.where(func.lower(User.email).contains(term, autoescape=True) | func.lower(User.name).contains(term, autoescape=True))
    rows = (await db.scalars(query)).all()
    totals = dict((await db.execute(select(LedgerEntry.user_id, func.sum(LedgerEntry.delta))
                                    .where(LedgerEntry.user_id.in_([u.id for u in rows])).group_by(LedgerEntry.user_id))).all())
    return [{"id": u.id, "email": u.email, "name": u.name, "created_at": u.created_at, "credits": int(totals.get(u.id) or 0)} for u in rows]


@router.get("/payments")
async def payments(_: User = Depends(admin), db: AsyncSession = Depends(get_db)):
    rows = (await db.execute(select(LedgerEntry, User.email).join(User, User.id == LedgerEntry.user_id)
                             .where(LedgerEntry.reason.in_(PURCHASES)).order_by(LedgerEntry.id.desc()).limit(50))).all()
    packs = {p["credits"]: p for p in PACKS.values()}

    def price(e):
        p = packs.get(e.delta)
        if not p:
            return ""
        return f"\u20b9{p['inr_paise'] // 100}" if e.reason == "purchase_razorpay" else f"${p['usd']}"

    return [{"when": e.created_at, "email": email, "credits": e.delta, "price": price(e), "reference": e.idempotency_key} for e, email in rows]


@router.get("/failures")
async def failures(_: User = Depends(admin), db: AsyncSession = Depends(get_db)):
    rows = (await db.execute(select(Job, User.email).join(User, User.id == Job.user_id).where(Job.status == "failed")
                             .order_by(Job.updated_at.desc()).limit(50))).all()
    return [{"id": j.id, "when": j.updated_at, "email": email, "kind": j.kind, "error": j.error} for j, email in rows]


class CreditsIn(BaseModel):
    delta: int = Field(ge=-100_000, le=100_000)
    note: str = Field(min_length=3, max_length=30)
    request_id: str = Field(pattern=r"^[A-Za-z0-9-]{8,64}$")     # the same id twice changes the balance once


@router.post("/users/{uid}/credits")
async def adjust(uid: str, body: CreditsIn, me: User = Depends(admin), db: AsyncSession = Depends(get_db)):
    admin_id = me.id
    if not body.delta:
        raise HTTPException(400, "Enter a number of credits other than 0.")
    if not await db.get(User, uid):
        raise HTTPException(404, "User not found")
    try:
        await credits.apply(db, uid, body.delta, f"admin: {body.note}", f"admin:{body.request_id}")
    except credits.InsufficientCredits as e:
        raise HTTPException(400, f"This user only has {e.available} credits.")
    await db.commit()
    log.warning("admin %s changed credits of %s by %s (%s)", admin_id, uid, body.delta, body.note)
    return {"credits": await credits.balance(db, uid)}
