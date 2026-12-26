from datetime import datetime, timezone

import pytest

from app.services import pure as p


def test_extract_json_variants():
    assert p.extract_json('```json\n{"a":1}\n```') == {"a": 1}
    assert p.extract_json('Sure! Here: [1,2,3] done') == [1, 2, 3]
    with pytest.raises(ValueError):
        p.extract_json("no json here")


def test_duration():
    assert p.iso_duration_seconds("PT1H2M3S") == 3723
    assert p.iso_duration_seconds("PT45S") == 45
    assert p.iso_duration_seconds("garbage") == 0


def test_sections_cover_length_and_cap():
    for m in (1, 7, 30):
        s = p.plan_sections(m, "hi")
        assert abs(sum(x["minutes"] for x in s) - m) < 0.1
    assert len(p.plan_sections(30, "en")) == 15


def test_metrics_ignore_brand_new_in_ranking():
    now = datetime(2026, 12, 15, tzinfo=timezone.utc)
    v = [dict(id="a", title="old", published="2026-10-01T00:00:00Z", views=9000, likes=90, comments=1, seconds=600, category="22"),
         dict(id="b", title="new", published="2026-12-14T00:00:00Z", views=500, likes=5, comments=0, seconds=30, category="22")]
    m = p.channel_metrics(v, now)
    assert m["top_videos"][0]["id"] == "a" and m["top_category"] == "22" and m["shorts_ratio"] == 0.5


def test_clean_strips_control_chars_and_caps():
    assert p.clean("a\x00b\nc" + "x" * 500, 10) == "a b cxxxxx"


def test_content_choice_and_quality_scores():
    from app.services import pure_quality as Q, pure_schedule as S
    base = {"days": [0], "config": {"content": "both", "minutes": 8, "targets": ["youtube", "instagram"]}}
    cfg = S.validate_plan(base)["config"]
    assert [(p["format"], p["minutes"]) for p in S.pieces(cfg)] == [("landscape", 8), ("portrait", 1)]
    assert S.pieces(S.validate_plan({"days": [0], "config": {"content": "shorts", "minutes": 8}})["config"])[0]["minutes"] == 3
    good, bad = "Why do you lose 80% of viewers before 30 seconds?", "Hey guys welcome to the channel"
    assert Q.rank_hooks([bad, good], "en")[0]["text"] == good
    assert Q.rank_hooks([bad, good], "hi")[0]["text"] == bad          # English heuristics never reorder other languages
    assert Q.title_score("7 edits that doubled watch time") > Q.title_score("The most AMAZING INCREDIBLE INSANE editing secret you will ever see in your life")
