"""End-to-end check against REAL Postgres. Run:
  TEST_DATABASE_URL=postgresql+asyncpg://cf:cf@localhost:5432/cf_test pytest api/tests/test_flow.py -s
Redis is optional (rate limits fail open)."""
import asyncio
import hashlib
import hmac
import json
import os
import time

import pytest

URL = os.environ.get("TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not URL, reason="set TEST_DATABASE_URL to run the integration flow")


def test_full_flow():
    from cryptography.fernet import Fernet
    os.environ.update(DATABASE_URL=URL, ALLOW_INSECURE_DEV="true", FERNET_KEY=Fernet.generate_key().decode(),
                      STRIPE_WEBHOOK_SECRET="whsec_t", STRIPE_SECRET_KEY="sk_test_x")

    async def run():
        import httpx
        from app.db import Base, engine
        from app.main import app
        async with engine.begin() as c:
            await c.run_sync(Base.metadata.drop_all)
            await c.run_sync(Base.metadata.create_all)
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as h:
            r = await h.post("/auth/register", json={"email": "a@example.com", "password": "password123", "name": "A"})
            assert r.status_code == 200, r.text
            assert (await h.post("/auth/register", json={"email": "a@example.com", "password": "password123"})).status_code == 409
            assert (await h.post("/auth/login", json={"email": "a@example.com", "password": "wrong-pass"})).status_code == 401
            me = (await h.get("/me")).json()
            assert me["credits"] == 20

            body = {"minutes": 3, "language": "hi", "mode": "balanced"}
            plan = (await h.post("/cost-preview", json=body)).json()
            assert 0 < plan["total_credits"] <= 20

            # concurrency at the ledger: five parallel charges of 12 against 20 credits. Exactly one may succeed.
            from app import credits as cr
            from app.db import SessionLocal

            async def charge(k):
                async with SessionLocal() as s:
                    try:
                        await cr.apply(s, me["id"], -12, "test", f"t{k}")
                        await s.commit()
                        return True
                    except cr.InsufficientCredits:
                        await s.rollback()
                        return False
            assert sum(await asyncio.gather(*[charge(k) for k in range(5)])) == 1
            bal = (await h.get("/me")).json()["credits"]
            assert bal == 8

            # over-limit length rejected
            assert (await h.post("/cost-preview", json={**body, "minutes": 31})).status_code == 422

            # studio: second analyze while one is active reuses it, no double charge
            a1 = (await h.post("/studio/channel/analyze", json={})).json()
            a2 = (await h.post("/studio/channel/analyze", json={})).json()
            assert a2.get("already_running") and a2["id"] == a1["id"]

            # stripe webhook: bad signature rejected; good one grants once even if replayed
            evt = {"id": "evt_1", "type": "checkout.session.completed", "data": {"object": {
                "id": "cs_1", "payment_status": "paid", "amount_total": 900, "currency": "usd",
                "metadata": {"user_id": me["id"], "pack": "starter"}}}}
            raw = json.dumps(evt).encode()
            t = int(time.time())
            sig = f"t={t},v1=" + hmac.new(b"whsec_t", f"{t}.".encode() + raw, hashlib.sha256).hexdigest()
            assert (await h.post("/billing/webhook/stripe", content=raw, headers={"stripe-signature": "t=1,v1=bad"})).status_code == 400
            for _ in range(2):
                assert (await h.post("/billing/webhook/stripe", content=raw, headers={"stripe-signature": sig})).status_code == 200
            assert (await h.get("/me")).json()["credits"] == bal + 100  # granted exactly once
    asyncio.run(run())
