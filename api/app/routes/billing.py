"""Credit purchases. Credits are ONLY granted from signature-verified webhooks, never from the browser.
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
from ..services.webhooks import verify_razorpay, verify_stripe

log = logging.getLogger("billing")
router = APIRouter(prefix="/billing", tags=["billing"])

PACKS = {
    "starter": {"label": "Starter", "credits": 100, "usd_cents": 900, "inr_paise": 49900},
    "creator": {"label": "Creator", "credits": 500, "usd_cents": 3900, "inr_paise": 199900},
    "studio": {"label": "Studio", "credits": 2000, "usd_cents": 12900, "inr_paise": 699900},
}


@router.get("/packs")
async def packs(user: User = Depends(rate_limit)):
    return {"packs": [{"id": k, **v} for k, v in PACKS.items()],
            "stripe": bool(settings.stripe_secret_key), "razorpay": bool(settings.razorpay_key_id and settings.razorpay_key_secret)}


class CheckoutIn(BaseModel):
    pack: str
    provider: str  # stripe | razorpay


@router.post("/checkout")
async def checkout(body: CheckoutIn, user: User = Depends(rate_limit)):
    pack = PACKS.get(body.pack)
    if not pack:
        raise HTTPException(400, "Unknown pack")
    async with httpx.AsyncClient(timeout=20) as c:
        if body.provider == "stripe":
            if not settings.stripe_secret_key:
                raise HTTPException(503, "Card payments are not set up yet")
            r = await c.post("https://api.stripe.com/v1/checkout/sessions", auth=(settings.stripe_secret_key, ""), data={
                "mode": "payment", "success_url": f"{settings.web_url}/dashboard?paid=1", "cancel_url": f"{settings.web_url}/dashboard",
                "client_reference_id": user.id, "metadata[user_id]": user.id, "metadata[pack]": body.pack,
                "line_items[0][quantity]": 1, "line_items[0][price_data][currency]": "usd",
                "line_items[0][price_data][unit_amount]": pack["usd_cents"],
                "line_items[0][price_data][product_data][name]": f"CreatorFlow {pack['label']} · {pack['credits']} credits"})
            if r.status_code != 200:
                log.error("stripe checkout failed %s %s", r.status_code, r.text[:200])
                raise HTTPException(502, "Payment provider error. Please try again.")
            return {"url": r.json()["url"]}
        if body.provider == "razorpay":
            if not (settings.razorpay_key_id and settings.razorpay_key_secret):
                raise HTTPException(503, "UPI/card payments are not set up yet")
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


@router.post("/webhook/stripe")
async def stripe_webhook(request: Request, db: AsyncSession = Depends(get_db)):
    raw = await request.body()  # raw bytes: signature is over the exact body
    if not verify_stripe(raw, request.headers.get("stripe-signature", ""), settings.stripe_webhook_secret):
        raise HTTPException(400, "Bad signature")
    evt = json.loads(raw)
    if evt.get("type") not in ("checkout.session.completed", "checkout.session.async_payment_succeeded"):
        return {"ignored": True}
    s = evt["data"]["object"]
    if s.get("payment_status") != "paid":
        return {"ignored": True}
    meta = s.get("metadata") or {}
    pack = PACKS.get(meta.get("pack", ""))
    if not pack or s.get("amount_total") != pack["usd_cents"] or s.get("currency") != "usd":
        log.error("stripe amount mismatch for session %s", s.get("id"))
        return {"ignored": True}
    return await _grant(db, meta.get("user_id"), meta.get("pack"), f"stripe:{s['id']}", "purchase_stripe")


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
