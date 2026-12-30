"""Old video cleanup, alerts, and the owner's admin page. Needs TEST_DATABASE_URL."""
import asyncio
import os
from datetime import datetime, timedelta, timezone

import pytest

from test_linking_autopilot import _env, _fresh
from test_run_safety import _video

pytestmark = pytest.mark.skipif(not os.environ.get("TEST_DATABASE_URL"), reason="needs Postgres (TEST_DATABASE_URL)")


def _now():
    return datetime.now(timezone.utc)


async def _user(db, email="a@example.com", verified=True):
    from app.models import User
    u = User(email=email, email_verified=verified)
    db.add(u)
    await db.commit()
    return u


def test_old_video_files_are_removed_but_not_ones_still_needed(tmp_path, monkeypatch):
    _env()

    async def run():
        from app.config import settings
        from app.db import SessionLocal
        from app.models import Job, Video
        from app.services import upkeep
        await _fresh()
        monkeypatch.setattr(settings, "media_dir", str(tmp_path))
        monkeypatch.setattr(settings, "video_keep_days", 30)

        async with SessionLocal() as db:
            u = await _user(db)
            ids = {}
            for name, age in (("old", 40), ("queued", 40), ("new", 1)):
                vid = await _video(db, u.id, created_at=_now() - timedelta(days=age))
                v = await db.get(Video, vid)
                v.rel_dir, v.youtube = f"{u.id}/{name}", {"url": "https://youtu.be/x"}
                (tmp_path / v.rel_dir).mkdir(parents=True)
                (tmp_path / v.rel_dir / "final.mp4").write_bytes(b"x")
                ids[name] = vid
            db.add(Job(user_id=u.id, kind="upload_video", payload={"video_id": ids["queued"]}))
            await db.commit()

            assert await upkeep.remove_old_videos(db) == 1
            assert await upkeep.remove_old_videos(db) == 0
            assert not (tmp_path / u.id / "old").exists()
            assert (tmp_path / u.id / "queued" / "final.mp4").exists() and (tmp_path / u.id / "new" / "final.mp4").exists()
            old = await db.get(Video, ids["old"])
            assert old.meta["files_removed"] and old.youtube["url"]           # the record and its link stay

    asyncio.run(run())


def test_alerts_are_sent_once(monkeypatch):
    _env()

    async def run():
        from app.db import SessionLocal
        from app.models import Job
        from app.config import settings
        from app.services import mailer, upkeep
        await _fresh()
        sent, seen = [], set()

        async def fake_send(to, subject, body):
            sent.append((to, subject, body))

        async def first(name):
            new = name not in seen
            seen.add(name)
            return new
        monkeypatch.setattr(mailer, "send", fake_send)
        monkeypatch.setattr(upkeep, "_first_time", first)
        monkeypatch.setattr(upkeep, "disk_percent", lambda: 50)
        monkeypatch.setattr(settings, "admin_emails", "Owner@example.com")
        monkeypatch.setattr(settings, "alert_email", "")

        async with SessionLocal() as db:
            u = await _user(db)
            assert await upkeep.send_alerts(db) == []
            for _ in range(3):
                db.add(Job(user_id=u.id, kind="produce_video", status="failed", error="render broke"))
            await db.commit()
            assert await upkeep.send_alerts(db) == ["failures"]
            assert await upkeep.send_alerts(db) == []
            assert sent[0][0] == "owner@example.com" and "render broke" in sent[0][2]

    asyncio.run(run())


def test_only_the_owner_reaches_admin_and_credits_change_once(monkeypatch):
    _env()

    async def run():
        import httpx
        from app.config import settings
        from app.db import SessionLocal
        from app.main import app
        from app.security import make_token
        await _fresh()
        monkeypatch.setattr(settings, "admin_emails", "owner@example.com")

        async with SessionLocal() as db:
            owner = await _user(db, "owner@example.com")
            other = await _user(db, "someone@example.com")

        def auth(u):
            return {"authorization": f"Bearer {make_token(u.id, 0)}"}
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as c:
            assert (await c.get("/admin/users", headers=auth(other))).status_code == 404
            assert (await c.get("/admin/overview")).status_code == 401
            assert (await c.get("/me", headers=auth(owner))).json()["is_admin"] is True
            assert (await c.get("/admin/overview", headers=auth(owner))).json()["users"] == 2
            assert len((await c.get("/admin/users?q=SOMEONE", headers=auth(owner))).json()) == 1
            url, body = f"/admin/users/{other.id}/credits", {"delta": 25, "note": "goodwill", "request_id": "req-00000001"}
            assert (await c.post(url, json=body, headers=auth(owner))).json() == {"credits": 25}
            assert (await c.post(url, json=body, headers=auth(owner))).json() == {"credits": 25}
            bad = await c.post(url, json={**body, "delta": -100, "request_id": "req-00000002"}, headers=auth(owner))
            assert bad.status_code == 400
            assert (await c.post(url, json=body, headers=auth(other))).status_code == 404
            assert (await c.get("/admin/payments", headers=auth(owner))).json() == []

    asyncio.run(run())
