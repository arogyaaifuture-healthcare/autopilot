"""Credit purchases. Credits are ONLY granted from signature-verified webhooks, never from the browser.
India: UPI only (Razorpay). Outside India: PayPal, in US dollars; credits are granted from PayPal's own server answer or signed webhook.
How the pack prices were worked out, and what to re-check, is in PRICING.md."""
import json
import logging

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from .. import credits
from ..config import settings
from ..db import get_db
from ..deps import rate_limit
from ..models import User
from ..services import paypal
from ..services.webhooks import verify_razorpay

log = logging.getLogger("billing")
router = APIRouter(prefix="/billing", tags=["billing"])

PACKS = {
    "trial": {"label": "Trial", "credits": 35, "inr_paise": 19900, "usd": "2.99"},
    "starter": {"label": "Starter", "credits": 100, "inr_paise": 49900, "usd": "6.99"},
    "creator": {"label": "Creator", "credits": 500, "inr_paise": 199900, "usd": "24.99"},
    "studio": {"label": "Studio", "credits": 2000, "inr_paise": 699900, "usd": "84.99"},
}


@router.get("/packs")
async def packs(user: User = Depends(rate_limit)):
    return {"packs": [{"id": k, **v} for k, v in PACKS.items()],
            "razorpay": bool(settings.razorpay_key_id and settings.razorpay_key_secret), "paypal": paypal.configured()}


class CheckoutIn(BaseModel):
    pack: str
    provider: str = "razorpay"


@router.post("/checkout")
async def checkout(body: CheckoutIn, user: User = Depends(rate_limit)):
    pack = PACKS.get(body.pack)
    if not pack:
        raise HTTPException(400, "Unknown pack")
    if body.provider == "paypal":
        if not paypal.configured():
            raise HTTPException(503, "PayPal is not set up yet")
        try:
            return {"paypal": {"url": await paypal.create_order(pack["usd"], f"{user.id}:{body.pack}", f"{pack['credits']} credits")}}
        except paypal.PayPalError as e:
            log.error("paypal order failed: %s", e)
            raise HTTPException(502, "Payment provider error. Please try again.")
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


def _usd_ok(amount: dict | None, pack: dict) -> bool:
    return bool(amount) and amount.get("currency_code") == "USD" and amount.get("value") == pack["usd"]


class CaptureIn(BaseModel):
    order_id: str = Field(pattern=r"^[A-Z0-9]{1,36}$")


async def _settle(db: AsyncSession, order_id: str, user_id: str | None = None) -> dict:
    """Capture an approved order (if not captured yet) and grant its credits. Safe to call any number of times.
    `user_id` is the signed-in buyer; the webhook has none and takes the owner from the order itself."""
    try:
        order = await paypal.get_order(order_id)
        unit = (order.get("purchase_units") or [{}])[0]
        captures = (unit.get("payments") or {}).get("captures") or []
        owner, _, pack_id = (unit.get("custom_id") or (captures[0].get("custom_id") if captures else "") or "").partition(":")
        pack = PACKS.get(pack_id)
        if not pack or (user_id is not None and owner != user_id):
            raise HTTPException(404, "Payment not found")
        if order.get("status") != "COMPLETED":
            if order.get("status") != "APPROVED" or not _usd_ok(unit.get("amount"), pack):
                raise HTTPException(409, "This payment was not completed. You have not been charged.")
            if paypal.payer_country(order) == "IN":     # stop before any money moves
                raise HTTPException(400, "Buyers in India pay by UPI. You have not been charged.")
            order = await paypal.capture_order(order_id)
            captures = (((order.get("purchase_units") or [{}])[0].get("payments") or {}).get("captures")) or []
    except paypal.PayPalDeclined:
        raise HTTPException(402, "PayPal declined that card or balance. You have not been charged. Please try again with another one.")
    except paypal.PayPalError as e:
        log.error("paypal capture failed: %s", e)
        raise HTTPException(502, "We couldn't confirm the payment with PayPal. Please reload this page in a minute.")
    done = next((c for c in captures if c.get("status") == "COMPLETED"), None)
    if not done:
        if captures and captures[0].get("status") in ("DECLINED", "FAILED"):
            raise HTTPException(402, "PayPal declined this payment. You have not been charged.")
        return {"pending": True}
    if not _usd_ok(done.get("amount"), pack):
        log.error("paypal amount mismatch for capture %s", done.get("id"))
        return {"pending": True}
    await _grant(db, owner, pack_id, f"paypal:{done['id']}", "purchase_paypal")
    return {"ok": True}


@router.post("/paypal/capture")
async def paypal_capture(body: CaptureIn, user: User = Depends(rate_limit), db: AsyncSession = Depends(get_db)):
    """Called when the buyer comes back from PayPal. Nothing from the browser is trusted except which order to ask PayPal about."""
    if not paypal.configured():
        raise HTTPException(503, "PayPal is not set up yet")
    return await _settle(db, body.order_id, user.id)


@router.post("/webhook/paypal")
async def paypal_webhook(request: Request, db: AsyncSession = Depends(get_db)):
    raw = await request.body()
    try:
        if not await paypal.verify_webhook(raw, request.headers):
            raise HTTPException(400, "Bad signature")
    except paypal.PayPalError as e:
        log.error("paypal webhook check failed: %s", e)
        raise HTTPException(503, "Try again later")        # PayPal retries
    evt = json.loads(raw)
    kind, res = evt.get("event_type"), evt.get("resource") or {}
    if kind == "CHECKOUT.ORDER.APPROVED":      # the buyer approved but may never come back to the site
        try:
            return await _settle(db, str(res.get("id") or ""))
        except HTTPException as e:
            if e.status_code >= 500:
                raise                           # PayPal retries
            return {"ignored": True}
    if kind in ("PAYMENT.CAPTURE.REFUNDED", "PAYMENT.CAPTURE.REVERSED"):
        log.error("PayPal %s for %s: remove the credits by hand (DEPLOY.md, Refunds)", kind, res.get("id"))
        return {"ignored": True}
    if kind != "PAYMENT.CAPTURE.COMPLETED":
        return {"ignored": True}
    user_id, _, pack_id = (res.get("custom_id") or "").partition(":")
    pack = PACKS.get(pack_id)
    if not pack or not _usd_ok(res.get("amount"), pack):
        log.error("paypal amount mismatch for capture %s", res.get("id"))
        return {"ignored": True}
    return await _grant(db, user_id, pack_id, f"paypal:{res['id']}", "purchase_paypal")
