"""DB-backed checks (need Postgres):  TEST_DATABASE_URL=postgresql+asyncpg://cf:cf@localhost:5432/cf_test pytest api/tests/test_linking_autopilot.py -s
Covers: an Instagram with a different email links to your account; conflicts are explicit; merge moves everything; Autopilot end to end
(with the heavy steps replaced by fakes), per-step refunds, budget cap and duplicate-run protection."""
import asyncio
import os
from datetime import datetime, timedelta, timezone

import pytest

URL = os.environ.get("TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not URL, reason="set TEST_DATABASE_URL to run DB-backed tests")


def _env():
    from cryptography.fernet import Fernet
    os.environ.update(DATABASE_URL=URL, ALLOW_INSECURE_DEV="true", FERNET_KEY=Fernet.generate_key().decode())


async def _fresh():
    from app.db import Base, engine
    await engine.dispose(close=False)   # each test has its own event loop: drop connections from the previous one
    async with engine.begin() as c:
        await c.run_sync(Base.metadata.drop_all)
        await c.run_sync(Base.metadata.create_all)


def test_instagram_with_a_different_email_links_and_merges():
    _env()

    async def run():
        from sqlalchemy import select
        from app import credits
        from app.db import SessionLocal
        from app.models import LedgerEntry, OAuthAccount
        from app.routes import auth as A
        await _fresh()
        async with SessionLocal() as db:
            ua = await A._new_user(db, "creator@gmail.example", "A", A.hash_password("password123"), verified=True)
            await db.commit()
            # someone earlier signed in with Instagram alone: a separate account with no email
            ub = await A._upsert_oauth(db, "instagram", "ig1", "creator_ig", "tok", "", "instagram_business_content_publish", 3600, None, None)
            await credits.apply(db, ub.id, 30, "gift", "gift:b")
            await db.commit()
            ub_id, ua_id = ub.id, ua.id
            # signed in as A and connecting that SAME Instagram: explicit conflict, with the other account named for the merge offer
            with pytest.raises(A.LinkConflict) as c:
                await A._upsert_oauth(db, "instagram", "ig1", "x", "t", "", "s", 3600, None, ua_id)
            assert c.value.code == "already_linked" and c.value.other_user_id == ub_id
            await db.rollback()
            # connecting a NEW Instagram (any email) while signed in attaches it to A, it does not create a new account
            u = await A._upsert_oauth(db, "instagram", "ig2", "second", "t", "", "s", 3600, None, ua_id)
            await db.commit()
            assert u.id == ua_id
            # a different one while one is already connected: refused, no silent replace
            with pytest.raises(A.LinkConflict) as c2:
                await A._upsert_oauth(db, "instagram", "ig3", "third", "t", "", "s", 3600, None, ua_id)
            assert c2.value.code == "different_account"
            await db.rollback()
            # merge B into A: A keeps its own Instagram (ig2), B's credits move, B disappears
            from app.models import User
            ua, ub = await db.get(User, ua_id), await db.get(User, ub_id)
            await A._merge(db, ua, ub)
            await db.commit()
            assert await db.get(User, ub_id) is None
            accts = (await db.scalars(select(OAuthAccount).where(OAuthAccount.user_id == ua_id))).all()
            assert [x.provider_user_id for x in accts] == ["ig2"]
            assert await credits.balance(db, ua_id) == 70    # both sign-up bonuses (20 + 20) and the gift move across
    asyncio.run(run())


def test_channels_approval_crash_refund_and_login_case():
    _env()

    async def run():
        import httpx
        from sqlalchemy import select
        from app import credits
        from app.db import SessionLocal
        from app.main import app
        from app.models import AutopilotPlan, AutopilotRun, Job
        from app.routes import auth as A
        from app.services import autopilot as AP, channels
        await _fresh()
        async with SessionLocal() as db:
            u = await A._upsert_oauth(db, "google", "g1", "me", "t1", "r1", "youtube.readonly", 3600, "me@example.com", channel_id="UC1", channel_title="One")
            await db.commit()
            uid = u.id
            again = await A._upsert_oauth(db, "google", "g1", "me", "t2", "r2", "youtube.readonly youtube.upload", 3600, "me@example.com", uid, channel_id="UC2", channel_title="Two")
            await db.commit()
            assert again.id == uid
            assert [a.channel_id for a in await channels.google_accounts(db, uid)] == ["UC1", "UC2"]
            assert (await channels.google_account(db, uid)).channel_id == "UC2"            # the newest connection is selected
            assert (await channels.google_account(db, uid, "UC1")).channel_id == "UC1"
            assert await channels.google_account(db, uid, "UC-gone") is None               # never silently another channel

            plan = AutopilotPlan(user_id=uid, config={"notify_email": False})
            db.add(plan); await db.flush()
            start = datetime.now(timezone.utc)
            # worker dies mid-step: the reserved credits come back exactly once
            r = await AP.queue_run(db, plan, start)
            r.status = "running"
            before = await credits.balance(db, uid)
            await AP._reserve(db, r.id, uid, {"max_credits_per_run": 100}, "video", 5)
            assert await credits.balance(db, uid) == before - 5
            await AP.abandon(db, r.id, "stopped"); await AP.abandon(db, r.id, "stopped"); await db.commit()
            assert r.status == "failed" and r.credits_spent == 0 and await credits.balance(db, uid) == before

            # a run waiting for approval publishes only after approve
            r2 = await AP.queue_run(db, plan, start + timedelta(seconds=1))
            r2.status = "review"; await db.commit()
            await AP.approve_run(db, r2); await db.commit()
            jobs = (await db.scalars(select(Job).where(Job.kind == "autopilot_run"))).all()
            assert any(j.payload == {"run_id": r2.id, "publish": True} for j in jobs)
            assert (await db.get(AutopilotRun, r2.id)).status == "queued"

        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as h:
            assert (await h.post("/auth/register", json={"email": "John@Example.com", "password": "password123"})).status_code == 200
            assert (await h.post("/auth/login", json={"email": "John@Example.com", "password": "password123"})).status_code == 200
    asyncio.run(run())


def test_autopilot_run_charges_per_step_refunds_failures_and_respects_budget():
    _env()

    async def run():
        from sqlalchemy import select
        from app import credits
        from app.db import SessionLocal
        from app.models import AutopilotPlan, AutopilotRun, ChannelProfile, Job, OAuthAccount, Script, Topic, Video
        from app.services import autopilot as AP
        await _fresh()
        calls = []

        async def fake_script(db, job):
            sc = Script(user_id=job.user_id, topic_id=job.payload["topic_id"], language="hi", minutes=job.payload["minutes"],
                        content={"title": "T", "scenes": [{"n": 1, "section": "A", "narration": "x", "visual_hint": "y"}] * 4, "est_total_seconds": 240, "claims_to_verify": []})
            db.add(sc); await db.flush(); sid = sc.id; await db.commit()
            calls.append("script"); return {"script_id": sid}

        async def fake_video(db, job):
            v = Video(user_id=job.user_id, script_id=job.payload["script_id"], job_id=job.id, title="T", language="hi", fmt="landscape", resolution=1080,
                      duration=240, size_bytes=1, rel_dir="x/y", attributions=[], meta={})
            db.add(v); await db.flush(); vid = v.id; await db.commit()
            calls.append("video"); return {"video_id": vid, "duration": 240}

        async def fake_seo(db, job):
            v = await db.get(Video, job.payload["video_id"])
            v.seo = {"titles": [{"text": "Great title", "angle": ""}], "description": "d", "tags": ["a"], "hashtags": ["#a"], "thumbnail_hooks": ["h1", "h2", "h3"], "chapters": []}
            await db.commit(); calls.append("seo"); return {}

        async def fake_thumbs(db, job):
            v = await db.get(Video, job.payload["video_id"]); v.thumbnails = ["thumbs/t0.jpg"]; await db.commit(); return {}

        async def fake_upload(db, job):
            calls.append("upload"); return {"url": "https://youtu.be/abc"}

        async def fake_analyze(db, job): raise AssertionError("fresh analysis must be reused, not redone")
        async def fake_topics(db, job): raise AssertionError("an unused topic exists, no research needed")

        AP.write_script, AP.produce_video, AP.build_seo, AP.make_thumbnails_job, AP.upload_video = fake_script, fake_video, fake_seo, fake_thumbs, fake_upload
        AP.analyze_channel, AP.find_topics = fake_analyze, fake_topics

        async with SessionLocal() as db:
            from app.routes import auth as A
            u = await A._new_user(db, "u@example.com", "U", A.hash_password("password123"), verified=True)
            uid = u.id
            await credits.apply(db, uid, 500, "gift", "gift")
            db.add(ChannelProfile(user_id=uid, data={"platform": "youtube", "channel": {}, "metrics": {}, "insight": {}}))
            db.add(Topic(user_id=uid, title="Best phones", data={"virality_score": 80}))
            db.add(OAuthAccount(user_id=uid, provider="google", provider_user_id="g1", scopes="x youtube.upload"))
            plan = AutopilotPlan(user_id=uid, enabled=True, config={"language": "hi", "minutes": 4, "format": "landscape", "resolution": 1080, "targets": ["youtube"], "privacy": "public",
                                 "max_credits_per_run": 200, "music_mood": "off", "style": "clean", "voice_provider": "sarvam", "voice_id": "", "mode": "balanced",
                                 "ai_fallback": False, "ai_clips": 0, "topic_strategy": "top_score", "notify_email": False, "platform": None})
            db.add(plan); await db.commit()
            before = await credits.balance(db, uid)
            run = await AP.queue_run(db, plan, datetime.now(timezone.utc)); await db.commit()
            job = await db.scalar(select(Job).where(Job.kind == "autopilot_run")); rid = run.id
            # a second run while one is queued is refused instead of piling up
            again = await AP.queue_run(db, plan, datetime.now(timezone.utc) + timedelta(seconds=1)); await db.commit()
            assert again.status == "failed" and "previous" in again.error
            res = await AP.run_autopilot(db, job)
            run = await db.get(AutopilotRun, rid)
            assert res["status"] == "done" and run.status == "done", run.error
            assert [s["step"] for s in run.steps if s["status"] == "done"][-1] == "youtube" and run.result["youtube"] == "https://youtu.be/abc"
            spent = before - await credits.balance(db, uid)
            assert spent == run.credits_spent > 0 and calls == ["script", "video", "seo", "upload"]
            assert run.pending is None
            assert (await db.scalar(select(Topic))).status == "used"      # the topic can never be reused tomorrow

            # a script with unresolved claims is held for review: nothing is uploaded
            held_calls = len(calls)
            db.add(Topic(user_id=uid, title="Claimy", data={"virality_score": 99}))
            clean_script = AP.write_script

            async def claimy_script(db, job):
                out = await clean_script(db, job)
                sc = await db.get(Script, out["script_id"]); sc.content = {**sc.content, "claims_to_verify": ["unverified"]}; await db.commit()
                return out
            AP.write_script = claimy_script
            job.status = "done"; await db.commit()
            held = await AP.queue_run(db, plan, datetime.now(timezone.utc) + timedelta(minutes=2)); await db.commit()
            hj = await db.scalar(select(Job).where(Job.kind == "autopilot_run", Job.status == "queued"))
            assert (await AP.run_autopilot(db, hj))["status"] == "review" and "upload" not in calls[held_calls:]
            # approving publishes the video that was already made, without making or charging anything again
            hj.status = "done"; await db.commit()
            bal_before, made = await credits.balance(db, uid), len(calls)
            held = await db.get(AutopilotRun, held.id)
            await AP.approve_run(db, held); await db.commit()
            pj = await db.scalar(select(Job).where(Job.kind == "autopilot_run", Job.status == "queued"))
            assert (await AP.run_autopilot(db, pj))["status"] == "done"
            assert calls[made:] == ["upload"] and await credits.balance(db, uid) == bal_before
            pj.status = "done"; AP.write_script = clean_script; await db.commit()

            # budget cap: a run that would exceed its budget stops BEFORE spending
            plan = await db.get(AutopilotPlan, plan.id); plan.config = {**plan.config, "max_credits_per_run": 1}
            db.add(Topic(user_id=uid, title="Another", data={"virality_score": 50})); await db.commit()
            bal = await credits.balance(db, uid)
            r2 = await AP.queue_run(db, plan, datetime.now(timezone.utc) + timedelta(minutes=5))
            await db.commit()
            job2 = await db.scalar(select(Job).where(Job.kind == "autopilot_run", Job.status == "queued").order_by(Job.created_at.desc()))
            if job2 is None:      # the first job is still marked queued in this test: mark it done and enqueue again
                job2 = Job(user_id=uid, kind="autopilot_run", payload={"run_id": r2.id}); db.add(job2); await db.commit()
            job2.payload = {"run_id": r2.id}
            res2 = await AP.run_autopilot(db, job2)
            assert res2["status"] == "failed" and "budget" in res2["error"] and await credits.balance(db, uid) == bal
    asyncio.run(run())
