"""PayPal for buyers outside India, and the Google voice. Provider servers are faked."""
import asyncio
import base64
import json
import os

import httpx
import pytest

from test_linking_autopilot import _env, _fresh

needs_db = pytest.mark.skipif(not os.environ.get("TEST_DATABASE_URL"), reason="needs Postgres (TEST_DATABASE_URL)")


def test_google_text_is_split_within_the_byte_limit():
    from app.services.tts import split_bytes
    text = "यह एक वाक्य है। " * 400 + "ब" * 4000
    parts = split_bytes(text, 4500)
    assert len(parts) > 1 and all(len(p.encode()) <= 4500 for p in parts)
    assert "".join(parts).replace(" ", "") == text.replace(" ", "")


def test_google_voice_is_used_only_when_configured():
    from app.services import costing
    settings = costing.settings      # test_costing may have bound the module to its stand-in settings

    class Script:
        language, minutes = "kn", 2
        content = {"scenes": [{}] * 4, "est_total_seconds": 120}

    old = getattr(settings, "google_tts_api_key", "")
    try:
        settings.google_tts_api_key = ""
        assert costing.video_plan(Script())["voice_provider"] == "sarvam"
        with pytest.raises(ValueError):
            costing.video_plan(Script(), voice_provider="google")
        settings.google_tts_api_key = "k"
        assert costing.video_plan(Script())["voice_provider"] == "google"
    finally:
        settings.google_tts_api_key = old


@needs_db
def test_google_voice_call_and_monthly_allowance(monkeypatch):
    _env()

    async def run():
        from app.config import settings
        from app.services import tts
        await _fresh()
        monkeypatch.setattr(settings, "google_tts_api_key", "k")
        monkeypatch.setattr(settings, "google_tts_monthly_chars", 10)
        seen = []

        def handler(req: httpx.Request):
            if req.url.path.endswith("/voices"):
                return httpx.Response(200, json={"voices": [{"name": "hi-IN-Standard-A", "languageCodes": ["hi-IN"]},
                                                            {"name": "hi-IN-Wavenet-B", "languageCodes": ["hi-IN"]}]})
            seen.append(json.loads(req.content))
            return httpx.Response(200, json={"audioContent": base64.b64encode(b"mp3").decode()})
        real = httpx.AsyncClient
        monkeypatch.setattr(tts.httpx, "AsyncClient", lambda **kw: real(transport=httpx.MockTransport(handler), **kw))
        audio, timings = await tts.synthesize("नमस्ते", "", "hi", provider="google")
        assert audio == b"mp3" and timings is None and seen[0]["voice"]["name"] == "hi-IN-Wavenet-B"
        with pytest.raises(tts.TTSError):               # would pass the monthly stop
            await tts.synthesize("नमस्ते", "", "hi", provider="google")
        assert len(seen) == 1

        from app.db import SessionLocal
        from app.services import costing

        class Script:
            content = {"scenes": [{"narration": "नमस्ते"}]}
        monkeypatch.setattr(costing, "settings", settings)
        async with SessionLocal() as db:
            assert await costing.google_full(db, Script())        # so "Auto" moves to another voice
    asyncio.run(run())


@needs_db
def test_paypal_grants_once_and_never_charges_buyers_in_india(monkeypatch):
    _env()

    async def run():
        from app import credits
        from app.config import settings
        from app.db import SessionLocal
        from app.main import app
        from app.services import paypal
        await _fresh()
        for k, v in (("paypal_client_id", "a"), ("paypal_client_secret", "b"), ("paypal_webhook_id", "w")):
            monkeypatch.setattr(settings, k, v)
        orders, captured = {}, []

        async def get_order(oid):
            return orders[oid]

        async def capture_order(oid):
            captured.append(oid)
            unit = orders[oid]["purchase_units"][0]
            return {"status": "COMPLETED", "purchase_units": [{"payments": {"captures": [{"id": "CAP1", "status": "COMPLETED", "amount": unit["amount"]}]}}]}

        async def verify(raw, headers):
            return headers.get("paypal-transmission-sig") == "good"
        monkeypatch.setattr(paypal, "get_order", get_order)
        monkeypatch.setattr(paypal, "capture_order", capture_order)
        monkeypatch.setattr(paypal, "verify_webhook", verify)

        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as h:
            r = await h.post("/auth/register", json={"email": "buyer@example.com", "password": "password123"})
            uid = r.json()["id"] if "id" in r.json() else (await h.get("/me")).json()["id"]

            def order(country):
                return {"status": "APPROVED", "payer": {"address": {"country_code": country}},
                        "purchase_units": [{"custom_id": f"{uid}:starter", "amount": {"currency_code": "USD", "value": "6.99"}}]}
            orders.update(IND=order("IN"), USA=order("US"))
            async with SessionLocal() as db:
                before = await credits.balance(db, uid)
            r = await h.post("/billing/paypal/capture", json={"order_id": "IND"})
            assert r.status_code == 400 and "UPI" in r.json()["detail"] and captured == []
            assert (await h.post("/billing/paypal/capture", json={"order_id": "USA"})).json() == {"ok": True}

            event = {"event_type": "PAYMENT.CAPTURE.COMPLETED",       # the webhook for the same payment adds nothing
                     "resource": {"id": "CAP1", "custom_id": f"{uid}:starter", "amount": {"currency_code": "USD", "value": "6.99"}}}
            assert (await h.post("/billing/webhook/paypal", json=event, headers={"paypal-transmission-sig": "good"})).status_code == 200
            assert (await h.post("/billing/webhook/paypal", json=event, headers={"paypal-transmission-sig": "bad"})).status_code == 400
            async with SessionLocal() as db:
                assert await credits.balance(db, uid) == before + 100

            # a buyer who approves and never returns is still captured and credited, from the webhook
            orders["GONE"] = order("US")
            approved = {"event_type": "CHECKOUT.ORDER.APPROVED", "resource": {"id": "GONE"}}

            async def capture_gone(oid):
                unit = orders[oid]["purchase_units"][0]
                return {"purchase_units": [{"payments": {"captures": [{"id": "CAP2", "status": "COMPLETED", "amount": unit["amount"]}]}}]}
            monkeypatch.setattr(paypal, "capture_order", capture_gone)
            assert (await h.post("/billing/webhook/paypal", json=approved, headers={"paypal-transmission-sig": "good"})).json() == {"ok": True}
            async with SessionLocal() as db:
                assert await credits.balance(db, uid) == before + 200

            async def declined(oid):
                raise paypal.PayPalDeclined(oid)
            orders["BAD"] = order("US")
            monkeypatch.setattr(paypal, "capture_order", declined)
            assert (await h.post("/billing/paypal/capture", json={"order_id": "BAD"})).status_code == 402

            await h.post("/auth/register", json={"email": "other@example.com", "password": "password123"})
            assert (await h.post("/billing/paypal/capture", json={"order_id": "USA"})).status_code == 404   # not their payment
    asyncio.run(run())
