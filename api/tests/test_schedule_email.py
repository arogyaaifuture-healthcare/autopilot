import email
from datetime import datetime, timedelta, timezone
from email import policy

import pytest

from app.services import pure_email as E
from app.services import pure_schedule as S

IST = timezone(timedelta(hours=5, minutes=30))


def test_next_run_in_the_users_timezone():
    now = datetime(2026, 12, 17, 6, 0, tzinfo=IST).astimezone(timezone.utc)
    r = S.next_run("Asia/Kolkata", "07:00", list(range(7)), now)
    assert r == datetime(2026, 12, 17, 7, 0, tzinfo=IST).astimezone(timezone.utc)
    after = datetime(2026, 12, 17, 7, 0, tzinfo=IST).astimezone(timezone.utc)                    # exactly at start: next one is tomorrow
    assert S.next_run("Asia/Kolkata", "07:00", list(range(7)), after) == datetime(2026, 12, 18, 7, 0, tzinfo=IST).astimezone(timezone.utc)
    mon = S.next_run("Asia/Kolkata", "07:00", [0], now)                                           # Thursday 17 Dec 2026 -> Monday 21 Dec
    assert mon.astimezone(IST).weekday() == 0 and mon.astimezone(IST).day == 21
    with pytest.raises(ValueError):
        S.next_run("Mars/Base", "07:00", [0], now)


def test_publish_moment_and_missed_runs():
    start = datetime(2026, 12, 17, 7, 0, tzinfo=IST).astimezone(timezone.utc)
    assert S.publish_moment("Asia/Kolkata", "07:00", "08:00", start) == datetime(2026, 12, 17, 8, 0, tzinfo=IST).astimezone(timezone.utc)
    assert S.publish_moment("Asia/Kolkata", "20:00", "06:00", start.replace(hour=14, minute=30)).astimezone(IST).day == 18   # next morning
    assert S.publish_moment("Asia/Kolkata", "07:00", None, start) is None
    assert S.is_missed(start, start + timedelta(hours=7)) and not S.is_missed(start, start + timedelta(minutes=5))


def test_topic_picking():
    ts = [{"id": "a", "status": "proposed", "virality_score": 60, "created": "1"}, {"id": "b", "status": "proposed", "virality_score": 82, "created": "0"},
          {"id": "c", "status": "used", "virality_score": 99}, {"id": "d", "status": "rejected", "virality_score": 99}]
    assert S.pick_topic(ts)["id"] == "b" and S.pick_topic(ts, "newest")["id"] == "a" and S.pick_topic([ts[2], ts[3]]) is None


def test_plan_validation():
    ok = S.validate_plan({"tz": "Asia/Kolkata", "start_time": "07:00", "publish_time": "08:00", "days": [0, 1, 2], "config": {"language": "hi", "minutes": 8}})
    assert ok["config"]["targets"] == ["youtube"] and ok["config"]["max_credits_per_run"] == 100 and ok["publish_time"] == "08:00"
    base = {"days": [0], "config": {}}
    for bad in ({**base, "start_time": "7am"}, {**base, "days": []}, {**base, "tz": "x/y"}, {"days": [0], "config": {"minutes": 45}},
                {"days": [0], "config": {"targets": ["instagram"], "format": "landscape"}}, {"days": [0], "config": {"language": "xx"}},
                {"days": [0], "config": {"max_credits_per_run": 0}}):
        with pytest.raises(ValueError):
            S.validate_plan(bad)
    assert S.validate_plan({"days": [0], "config": {"targets": ["instagram", "youtube"], "format": "portrait"}})["config"]["targets"] == ["instagram", "youtube"]


def test_never_reply_to_robots_lists_or_ourselves():
    own = "me@example.com"
    assert E.skip_reason({"Subject": "hi"}, "Ann <ann@x.com>", own) is None
    cases = [({"Auto-Submitted": "auto-generated"}, "a@x.com"), ({"Precedence": "bulk"}, "a@x.com"), ({"List-Unsubscribe": "<mailto:x>"}, "a@x.com"),
             ({"List-Id": "<l.x.com>"}, "a@x.com"), ({}, "noreply@x.com"), ({}, "do-not-reply@x.com"), ({}, "MAILER-DAEMON@x.com"), ({}, own),
             ({"Content-Type": "multipart/report; report-type=delivery-status"}, "a@x.com"), ({"X-Auto-Response-Suppress": "All"}, "a@x.com"), ({}, "")]
    for h, frm in cases:
        assert E.skip_reason(h, frm, own), (h, frm)
    assert E.skip_reason({"Auto-Submitted": "no"}, "ann@x.com", own) is None


def test_reply_is_threaded_and_marked_automatic():
    m = E.build_reply({"Message-ID": "<1@x>", "References": "<0@x>", "Subject": "Quote please", "Reply-To": "Ann <ann@x.com>"}, "Bob <bob@x.com>", "me@example.com", "Priya", "Sure, here you go.", "-- Priya")
    assert m["To"] == "ann@x.com" and m["Subject"] == "Re: Quote please" and m["In-Reply-To"] == "<1@x>" and m["References"] == "<0@x> <1@x>"
    assert m["Auto-Submitted"] == "auto-replied" and m.get_content().strip().endswith("-- Priya")
    assert E.reply_subject("Re: hi") == "Re: hi" and E.reply_subject("") == "Re: (no subject)"


def test_plain_text_strips_quotes_and_html():
    raw = b"From: a@x.com\nTo: me@example.com\nSubject: s\nContent-Type: text/html\n\n<html><style>p{}</style><p>Hello <b>there</b></p><p>On Mon, Dec 14, 2026 at 9:00 AM Bob wrote:</p><p>old</p></html>"
    t = E.plain_text(email.message_from_bytes(raw, policy=policy.default))
    assert "Hello" in t and "there" in t and "old" not in t and "<" not in t
