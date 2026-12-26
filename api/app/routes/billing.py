"""Credit purchases. Credits are ONLY granted from signature-verified webhooks, never from the browser.
UPI only (Razorpay).
PACK PRICES ARE PLACEHOLDERS: set them after you measure real cost per finished minute (see README)."""
import json
import logging

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from .. import credits
from ..config import settings
from ..db import get_db
from ..deps import rate_limit
from ..models import User
from ..services.webhooks import verify_razorpay

log = logging.getLogger("billing")
router = APIRouter(prefix="/billing", tags=["billing"])

PACKS = {
    "starter": {"label": "Starter", "credits": 100, "inr_paise": 49900},
    "creator": {"label": "Creator", "credits": 500, "inr_paise": 199900},
    "studio": {"label": "Studio", "credits": 2000, "inr_paise": 699900},
}


@router.get("/packs")
async def packs(user: User = Depends(rate_limit)):
    return {"packs": [{"id": k, **v} for k, v in PACKS.items()],
            "razorpay": bool(settings.razorpay_key_id and settings.razorpay_key_secret)}


class CheckoutIn(BaseModel):
    pack: str
    provider: str = "razorpay"


@router.post("/checkout")
async def checkout(body: CheckoutIn, user: User = Depends(rate_limit)):
    pack = PACKS.get(body.pack)
    if not pack:
        raise HTTPException(400, "Unknown pack")
    async with httpx.AsyncClient(timeout=20) as c:
        if body.provider == "razorpay":
            if not (settings.razorpay_key_id and settings.razorpay_key_secret):
                raise HTTPException(503, "UPI payments are not set up yet")
            r = await c.post("https://api.razorpay.com/v1/orders", auth=(settings.razorpay_key_id, settings.razorpay_key_secret), json={
                "amount": pack["inr_paise"], "currency": "INR", "receipt": f"{user.id[:20]}-{body.pack}",
                "notes": {"user_id": user.id, "pack": body.pack}})
            if r.status_code != 200:
                log.error("razorpay order failed %s %s", r.status_code, r.text[:200])
                raise HTTPException(502, "Payment provider error. Please try again.")
            o = r.json()
            return {"razorpay": {"key": settings.razorpay_key_id, "order_id": o["id"], "amount": o["amount"], "currency": o["currency"]}}
    raise HTTPException(400, "Unknown provider")


async def _grant(db: AsyncSession, user_id: str | None, pack_id: str | None, key: str, reason: str):
    pack = PACKS.get(pack_id or "")
    if not pack or not user_id or not await db.get(User, user_id):
        log.error("payment with unknown user/pack: %s %s %s", user_id, pack_id, key)
        return {"ignored": True}
    await credits.apply(db, user_id, pack["credits"], reason, key)  # idempotent: webhook retries cannot double-grant
    await db.commit()
    return {"ok": True}


@router.post("/webhook/razorpay")
async def razorpay_webhook(request: Request, db: AsyncSession = Depends(get_db)):
    raw = await request.body()
    if not verify_razorpay(raw, request.headers.get("x-razorpay-signature", ""), settings.razorpay_webhook_secret):
        raise HTTPException(400, "Bad signature")
    evt = json.loads(raw)
    if evt.get("event") != "order.paid":  # enable the "order.paid" event on the Razorpay webhook
        return {"ignored": True}
    o = evt["payload"]["order"]["entity"]
    notes = o.get("notes") or {}
    pack = PACKS.get(notes.get("pack", ""))
    if not pack or o.get("amount_paid") != pack["inr_paise"]:
        log.error("razorpay amount mismatch for order %s", o.get("id"))
        return {"ignored": True}
    return await _grant(db, notes.get("user_id"), notes.get("pack"), f"razorpay:{o['id']}", "purchase_razorpay")
