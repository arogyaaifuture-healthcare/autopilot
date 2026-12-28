"""Ways to take over an account or get paid work for free. Each was reproduced before it was fixed."""
import asyncio
import os

import httpx
import pytest

from test_linking_autopilot import _env, _fresh

needs_db = pytest.mark.skipif(not os.environ.get("TEST_DATABASE_URL"), reason="needs Postgres (TEST_DATABASE_URL)")


def _client():
    from app.main import app
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t")


async def _register(h, email, name="x"):
    r = await h.post("/auth/register", json={"email": email, "password": "password123", "name": name})
    assert r.status_code == 200, r.text
    return (await h.get("/me")).json()["id"]


def test_voice_ids_cannot_change_the_provider_url_and_mail_hosts_must_be_public():
    from app.services import netguard, tts

    async def run():
        with pytest.raises(tts.TTSError):
            await tts.synthesize("hi", "../sound-generation?", "en")
    asyncio.run(run())
    for host, port in (("127.0.0.1", 993), ("169.254.169.254", 993), ("localhost", 587), ("8.8.8.8", 6379)):
        with pytest.raises(ValueError):
            netguard.check_mail_server(host, port)
    netguard.check_mail_server("8.8.8.8", 993)


def test_long_script_is_priced_by_its_text():
    from app.services import costing

    class Script:
        language, minutes = "hi", 1
        content = {"scenes": [{"narration": "क" * 2000}] * 6, "est_total_seconds": 60}
    assert costing.video_plan(Script())["minutes"] == 10


@needs_db
def test_accounts_and_sessions():
    _env()

    async def run():
        from app.db import SessionLocal
        from app.routes import auth as A
        from app.security import fingerprint, make_purpose_token
        from app.models import User
        await _fresh()
        async with _client() as attacker:
            uid = await _register(attacker, "victim@example.com")
            async with SessionLocal() as s:      # the real owner arrives with Google
                await A._upsert_oauth(s, "google", "v", "V", "a", "r", "youtube.readonly", 3600, "victim@example.com", channel_id="UC1")
                await s.commit()
            assert (await attacker.get("/me")).status_code == 401

        async with _client() as a, _client() as thief:
            uid = await _register(a, "s@example.com")
            thief.headers["authorization"] = "Bearer " + a.cookies.get("session")
            async with SessionLocal() as s:
                h = (await s.get(User, uid)).password_hash
            r = await a.post("/auth/reset", json={"token": make_purpose_token(uid, "reset", 30, h=fingerprint(h)), "password": "newpassword99"})
            assert r.status_code == 200 and (await thief.get("/me")).status_code == 401 and (await a.get("/me")).status_code == 200

        async with _client() as h:               # another site cannot use the visitor's cookie
            await _register(h, "c@example.com")
            r = await h.post("/auth/delete-account", json={"confirm": "DELETE"}, headers={"Origin": "https://evil.example"})
            assert r.status_code == 403

        for round_, expected in enumerate((20, 0)):    # welcome credits once per address
            async with _client() as h:
                await _register(h, "again@example.com")
                assert (await h.get("/me")).json()["credits"] == expected, round_
                await h.post("/auth/delete-account", json={"confirm": "DELETE"})
    asyncio.run(run())
