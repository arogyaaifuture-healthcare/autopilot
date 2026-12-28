"""Channel manager: only what the owner switched on happens, and "ask" means nothing leaves without them."""
import asyncio
import types
from datetime import datetime, timezone

import pytest

from app.services import pure_comments as P
from test_linking_autopilot import _env, _fresh
from test_security import _client, _register, needs_db


def test_what_is_done_without_asking():
    modes = P.clean_modes({"question": "auto", "spam": "auto", "correction": "auto", "praise": "off"})
    assert modes["correction"] == "ask"
    assert P.decide("question", "It is on Friday.", modes) == ("reply", "queued")
    assert P.decide("question", "Call 98765 43210", modes) == ("reply", "pending")
    assert P.decide("question", "See example.com", modes) == ("reply", "pending")
    assert P.decide("spam", "", modes) == ("hold", "queued")
    assert P.decide("correction", "Thanks, checking.", modes) == ("reply", "pending")
    assert P.decide("praise", "Thank you!", modes) == ("reply", "skipped")
    assert P.decide("bait", "Oh really?", modes) == ("none", "skipped")
    with pytest.raises(ValueError):
        P.clean_modes({"spam": "delete"})
    assert P.parse_triage({"items": [{"i": 0, "category": "nonsense"}, {"i": 9}, "x", {"i": "1"}]}, 2) == {0: ("other", "")}


@needs_db
def test_comments_and_email_wait_for_the_owner(monkeypatch):
    _env()
    posted, mails = [], []

    class Reply:
        status_code = 200

    class Http:
        def __init__(self, *a, **k): pass
        async def __aenter__(self): return self
        async def __aexit__(self, *a): return False
        async def post(self, url, **k):
            posted.append((url.rsplit("/", 1)[-1], k.get("json") or k.get("params")))
            return Reply()

    async def run():
        from sqlalchemy import select
        from app import credits
        from app.db import SessionLocal
        from app.models import ChannelAssistant, CommentItem, EmailAutomation, EmailLog, OAuthAccount
        from app.security import encrypt
        from app.services import comments, email_assistant, llm, netguard, youtube

        async def token(db, acct): return "t"
        async def found(tok, cid, since):
            return [{"id": "c1", "video_id": "v", "author": "a", "text": "When?"}, {"id": "c2", "video_id": "v", "author": "b", "text": "Buy followers"},
                    {"id": "c3", "video_id": "v", "author": "c", "text": "Nice"}]
        async def ask_json(*a, **k):
            return {"items": [{"i": 0, "category": "question", "reply": "Friday."}, {"i": 1, "category": "spam", "reply": ""}, {"i": 2, "category": "praise", "reply": "Thanks!"}]}
        async def ask(*a, **k): return "Happy to help."
        async def deliver(*a):
            mails.append(a[-1])
            return True
        monkeypatch.setattr(youtube, "access_token", token)
        monkeypatch.setattr(comments, "fetch_new", found)
        monkeypatch.setattr(comments, "httpx", types.SimpleNamespace(AsyncClient=Http, HTTPError=Exception))
        monkeypatch.setattr(llm, "ask_json", ask_json)
        monkeypatch.setattr(llm, "ask", ask)
        monkeypatch.setattr(email_assistant, "_deliver", deliver)
        monkeypatch.setattr(netguard, "check_mail_server", lambda *a: None)
        from app.routes import manage
        monkeypatch.setattr(manage, "check_mail_server", lambda *a: None)

        await _fresh()
        owner, other = _client(), _client()
        uid = await _register(owner, "o@example.com")
        await _register(other, "p@example.com")
        async with SessionLocal() as db:
            db.add(OAuthAccount(user_id=uid, provider="google", provider_user_id="g", channel_id="UC1", channel_title="Ch", scopes="youtube.readonly"))
            await db.commit()
        assert (await owner.post("/manage/channels/UC1", json={"enabled": True})).status_code == 403     # email not confirmed
        async with SessionLocal() as db:
            from app.models import User
            (await db.get(User, uid)).email_verified = True
            await db.commit()
        assert (await owner.post("/manage/channels/UC1", json={"enabled": True})).status_code == 400     # permission missing
        async with SessionLocal() as db:
            (await db.scalar(select(OAuthAccount))).scopes = comments.SCOPE
            await db.commit()
        r = await owner.post("/manage/channels/UC1", json={"enabled": True, "modes": {"spam": "auto"}})
        assert r.status_code == 200, r.text

        async with SessionLocal() as db:
            start = await credits.balance(db, uid)
            assert await comments.scan(db, uid, "UC1") == 3
            assert await comments.scan(db, uid, "UC1") == 0          # never twice
            assert start - await credits.balance(db, uid) == 1
        assert [p[0] for p in posted] == ["setModerationStatus"]     # only the thing set to automatic

        box = (await owner.get("/manage/inbox")).json()
        waiting = {c["text"]: c["id"] for c in box["comments"] if c["status"] == "pending"}
        assert set(waiting) == {"When?", "Nice"}
        assert (await other.post(f"/manage/comments/{waiting['When?']}/approve", json={})).status_code == 409
        assert (await owner.post(f"/manage/comments/{waiting['When?']}/approve", json={"reply": "Friday 6pm."})).status_code == 200
        assert (await owner.post(f"/manage/comments/{waiting['When?']}/approve", json={})).status_code == 409
        assert posted[-1][1]["snippet"] == {"parentId": "c1", "textOriginal": "Friday 6pm."} and len(posted) == 2
        assert (await owner.post(f"/manage/comments/{waiting['Nice']}/reject", json={})).status_code == 200

        async with SessionLocal() as db:
            auto = EmailAutomation(user_id=uid, imap_host="i", smtp_host="s", username="me@example.com", password_enc=encrypt("x"), mode="approve", enabled=True)
            db.add(auto)
            await db.commit()
            raw = b"From: fan@example.org\r\nSubject: Hi\r\nMessage-ID: <1@x>\r\n\r\nCan we collaborate?"
            await email_assistant._handle(db, auto.id, raw, ("h", 993, "me@example.com", "x"))
        assert not mails
        item = (await owner.get("/manage/inbox")).json()["emails"][0]
        assert item["reply"] == "Happy to help." and "collaborate" in item["received"]
        assert (await other.post(f"/manage/emails/{item['id']}/approve", json={})).status_code == 404
        assert (await owner.post(f"/manage/emails/{item['id']}/approve", json={})).status_code == 200
        assert (await owner.post(f"/manage/emails/{item['id']}/approve", json={})).status_code == 409
        assert len(mails) == 1 and mails[0]["To"] == "fan@example.org"
        await owner.aclose()
        await other.aclose()
    asyncio.run(run())
