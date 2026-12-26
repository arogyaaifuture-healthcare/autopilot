"""Publishing must never happen twice, to the wrong channel, or against the owner's settings. Needs TEST_DATABASE_URL."""
import asyncio
import os
from datetime import datetime, timedelta, timezone

import pytest

from test_linking_autopilot import _env, _fresh

pytestmark = pytest.mark.skipif(not os.environ.get("TEST_DATABASE_URL"), reason="needs Postgres (TEST_DATABASE_URL)")


def _now():
    return datetime.now(timezone.utc)


async def _setup(db, privacy="public", **plan_kw):
    from app.models import AutopilotPlan
    from app.routes import auth as A
    u = await A._upsert_oauth(db, "google", "g1", "me", "t1", "r1", "youtube.upload", 3600, "me@example.com", channel_id="UC1", channel_title="One")
    plan = AutopilotPlan(user_id=u.id, config={"notify_email": False, "privacy": privacy, "targets": ["youtube"]}, **plan_kw)
    db.add(plan)
    await db.commit()
    return u.id, plan


async def _video(db, uid, **kw):
    from app.models import Script, Topic, Video
    t = Topic(user_id=uid, title="t", data={})
    db.add(t)
    await db.flush()
    sc = Script(user_id=uid, topic_id=t.id, language="en", minutes=1, content={})
    db.add(sc)
    await db.flush()
    v = Video(user_id=uid, script_id=sc.id, title="T", language="en", fmt="landscape", resolution=720, rel_dir="x", meta={"channel_id": "UC1"},
              seo={"titles": [{"text": "T"}], "description": "d", "tags": []}, **kw)
    db.add(v)
    await db.commit()
    return v.id


def _out(vid, due):
    return {"topic": "t", "claims_to_verify": 0, "pieces": [{"kind": "long", "video_id": vid, "thumbnail": None, "claims": 0}],
            "deferred": [{"target": "youtube", "at": due.isoformat(), "piece": 0}]}


def test_a_due_post_is_sent_once_even_with_two_workers():
    _env()

    async def run():
        from sqlalchemy import select
        from app.db import SessionLocal
        from app.models import AutopilotRun, Job
        from app.services import autopilot as AP
        await _fresh()
        sent = []

        async def slow_upload(db, job):
            sent.append(job.payload["video_id"])
            await asyncio.sleep(0.3)
            return {"url": "https://youtu.be/once"}
        AP.upload_video = slow_upload

        async with SessionLocal() as db:
            uid, plan = await _setup(db)
            vid = await _video(db, uid)
            due = _now() - timedelta(seconds=5)
            r = await AP.queue_run(db, plan, due)
            r.status, r.result, r.due_at = "waiting", _out(vid, due), due
            (await db.scalar(select(Job))).status = "done"
            await db.commit()
            rid = r.id

        async def tick():
            async with SessionLocal() as s:
                await AP.tick(s)
        await asyncio.gather(tick(), tick(), tick())

        async with SessionLocal() as db:
            jobs = (await db.scalars(select(Job).where(Job.status == "queued"))).all()
            assert [j.payload for j in jobs] == [{"run_id": rid, "deferred": True}]

        async def work():     # even two copies of the job cannot both upload
            async with SessionLocal() as s:
                await AP._run_deferred(s, rid, uid, {"notify_email": False, "privacy": "public"})
        await asyncio.gather(work(), work())
        async with SessionLocal() as db:
            done = await db.get(AutopilotRun, rid)
            assert sent == [vid] and done.status == "done" and done.result["youtube"] == "https://youtu.be/once"
    asyncio.run(run())


def test_settings_are_frozen_privacy_is_respected_and_nothing_is_reuploaded():
    _env()

    async def run():
        from sqlalchemy import select
        from app.db import SessionLocal
        from app.models import AutopilotRun
        from app.routes import auth as A
        from app.services import autopilot as AP
        await _fresh()
        sent = []

        async def upload(db, job):
            sent.append(job.payload)
            return {"url": "https://youtu.be/new"}
        AP.upload_video = upload

        async with SessionLocal() as db:
            uid, plan = await _setup(db, privacy="private", publish_time="23:59", tz="UTC", start_time="00:00")
            vid = await _video(db, uid)
            r = await AP.queue_run(db, plan, _now())
            # editing the plan or connecting another channel does not touch the queued run
            plan.config = {**plan.config, "privacy": "public"}
            await A._upsert_oauth(db, "google", "g1", "me", "t2", "r2", "youtube.upload", 3600, "me@example.com", uid, channel_id="UC2", channel_title="Two")
            await db.commit()
            assert r.config["privacy"] == "private" and r.config["channel_id"] == "UC1"

            # a private plan is uploaded privately right away: publishAt would have made it public
            out = {**_out(vid, _now()), "deferred": []}
            await AP._publish(db, r.id, uid, "UTC", "00:00", "23:59", _now().replace(hour=0, minute=0), r.config, out)
            assert sent[0]["privacy"] == "private" and sent[0]["publish_at"] is None

            # already uploaded by hand from Studio: reuse the link
            vid2 = await _video(db, uid, youtube={"url": "https://youtu.be/byhand"})
            url = await AP._send(db, r.id, uid, r.config, {"kind": "long", "video_id": vid2, "thumbnail": None}, "youtube")
            assert url == "https://youtu.be/byhand" and len(sent) == 1
    asyncio.run(run())


def test_unreadable_channel_overwrites_nothing_and_orphan_runs_are_closed():
    _env()

    async def run():
        from sqlalchemy import select
        from app.db import SessionLocal
        from app.models import AutopilotRun, Job
        from app.routes import auth as A
        from app.security import decrypt
        from app.services import autopilot as AP, channels
        await _fresh()
        async with SessionLocal() as db:
            uid, plan = await _setup(db)
            with pytest.raises(A.LinkConflict):
                await A._upsert_oauth(db, "google", "g1", "me", "other-token", "r9", "youtube.upload", 3600, "me@example.com", uid)
            await db.rollback()
            assert decrypt((await channels.google_account(db, uid)).access_token_enc) == "t1"

            await db.refresh(plan)
            r = await AP.queue_run(db, plan, _now())
            rid = r.id
            (await db.scalar(select(Job))).status = "failed"     # its job died without closing the run
            await db.commit()
            await AP.tick(db)
            assert (await db.get(AutopilotRun, rid, populate_existing=True)).status == "failed"
    asyncio.run(run())
