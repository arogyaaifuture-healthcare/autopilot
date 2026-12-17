import asyncio
from datetime import datetime, timezone

import pytest

from app.services import pure_instagram as P


def test_caption_rules():
    c = P.clean_caption("Hello\x00 world #a #b #c " + "#x" * 40, max_tags=5)
    assert "\x00" not in c and c.count("#") == 5
    assert len(P.clean_caption("x" * 5000)) == 2200
    assert P.default_caption({"titles": [{"text": "T"}], "hashtags": ["#a", "#b"]}, "fallback") == "T\n\n#a #b" and P.default_caption(None, "fallback") == "fallback"


def test_metrics_for_instagram_posts():
    now = datetime(2026, 12, 16, tzinfo=timezone.utc)
    media = [{"id": "1", "caption": "Old hit\nmore", "media_product_type": "REELS", "like_count": 900, "comments_count": 100, "timestamp": "2026-11-01T10:00:00+0000"},
             {"id": "2", "caption": "", "media_product_type": "FEED", "like_count": 10, "comments_count": 0, "timestamp": "2026-12-15T10:00:00+0000"}]
    m = P.ig_metrics(media, now)
    assert m["video_count"] == 2 and m["top_videos"][0]["id"] == "1" and m["top_videos"][0]["title"] == "Old hit" and m["shorts_ratio"] == 0.5
    assert P.ig_metrics([], now) == {"video_count": 0}


class FakeIG:
    def __init__(self, script):
        self.script, self.log = list(script), []

    async def call(self, method, path, params):
        self.log.append((method, path))
        return self.script.pop(0)


def _run(script):
    ig = FakeIG(script)
    async def nosleep(_): pass
    res = asyncio.run(P.publish_reel(ig.call, "123", "https://x/v.mp4", "cap", sleep=nosleep, poll_every=5, timeout=60))
    return res, ig


def test_publish_waits_for_processing_then_publishes():
    res, ig = _run([(200, {"id": "C1"}), (200, {"status_code": "IN_PROGRESS"}), (200, {"status_code": "IN_PROGRESS"}), (200, {"status_code": "FINISHED"}),
                    (200, {"id": "M1"}), (200, {"permalink": "https://instagram.com/reel/abc"})])
    assert res == {"id": "M1", "permalink": "https://instagram.com/reel/abc"}
    assert [p for _, p in ig.log][-2:] == ["/123/media_publish", "/M1"]


def test_processing_error_and_api_error_are_friendly():
    with pytest.raises(P.IGError, match="9:16"):
        _run([(200, {"id": "C1"}), (200, {"status_code": "ERROR", "status": "bad aspect"})])
    with pytest.raises(P.IGError, match="Reconnect"):
        _run([(400, {"error": {"code": 190, "message": "token"}})])
    with pytest.raises(P.IGError, match="too long"):
        _run([(200, {"id": "C1"})] + [(200, {"status_code": "IN_PROGRESS"})] * 30)
