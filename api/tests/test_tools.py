"""The creator tools, including on Indian-language text."""
import pytest

SRT = """1
00:00:00,000 --> 00:00:04,000
आज हम पैसे बचाने के तीन तरीके देखेंगे

2
00:00:04,200 --> 00:00:05,000
um

3
00:00:07,000 --> 00:00:12,000
आज हम पैसे बचाने के आसान तरीके देखेंगे

4
00:00:30,000 --> 00:00:36,000
अब बजट बनाना सीखिए और खर्च लिखिए

5
00:00:50,000 --> 00:01:05,000
आखिर में निवेश की शुरुआत कैसे करें
"""


def test_cut_list_and_chapters():
    from app.services import pure_tools as T
    cues = T.parse_transcript(SRT)
    edit = T.dead_air(cues)
    assert {c["kind"] for c in edit["cuts"]} == {"FILLER", "DEAD", "REPEAT"}
    assert 0 < edit["removed"] < edit["duration"] == 65
    ch = T.chapters(cues, 4)
    assert ch["valid"] and ch["chapters"][0]["label"] == "00:00"
    with pytest.raises(ValueError):
        T.parse_transcript("just words")
    with pytest.raises(ValueError):
        T.parse_transcript("[1, 2]")


def test_retention_outliers_and_kept_lines():
    from app.services import pure_tools as T
    rows = T.parse_retention("Position,Retention\n" + "\n".join(f"{i * 5},{100 - i * 3 - (30 if i > 0 else 0)}%" for i in range(10)))
    r = T.retention(rows, 600)
    assert r["hook"] == "leaking" and r["cliffs"][0]["at_seconds"] == 0
    out = T.outliers([{"channel": "A", "title": "How to save", "views": v, "url": ""} for v in (10, 10, 10, 100)]
                     + [{"channel": "B", "title": "x", "views": 5, "url": ""}])
    assert out["videos"][0]["multiple"] == 10 and out["skipped"] == ["B"]
    assert T.formula("97% of people quit") != ""
    text, lost = T.keep_lines("a\nhttps://x.in\n0:00 Intro", "new text")
    assert lost and "https://x.in" in text and "0:00 Intro" in text


def test_youtube_requests(monkeypatch):
    """What is sent to and read from YouTube: the update must carry every writable field or YouTube clears it."""
    import asyncio
    import json
    import types
    from datetime import datetime, timezone

    import httpx

    from app.services import youtube    # imported here: settings must not load before the database tests set their address
    sent = []
    now = datetime.now(timezone.utc).isoformat()

    def answer(req: httpx.Request):
        kind, q = req.url.path.rsplit("/", 1)[-1], dict(req.url.params)
        if req.method == "PUT":
            sent.append(json.loads(req.content))
            return httpx.Response(200, json={})
        if kind == "channels":
            if q.get("forHandle") == "@nobody":
                return httpx.Response(200, json={})
            return httpx.Response(200, json={"items": [{"snippet": {"title": "Ch"}, "contentDetails": {"relatedPlaylists": {"uploads": "UU"}}}]})
        if kind == "playlistItems":
            return httpx.Response(200, json={"items": [{"contentDetails": {"videoId": "new"}}, {"contentDetails": {"videoId": "old"}}]})
        return httpx.Response(200, json={"items": [{"id": "new", "snippet": {"title": "N", "publishedAt": now}, "statistics": {"viewCount": "7"}},
                                                   {"id": "old", "snippet": {"title": "O", "publishedAt": "2020-01-01T00:00:00Z"}}]})

    real = httpx.AsyncClient
    monkeypatch.setattr(youtube, "httpx", types.SimpleNamespace(AsyncClient=lambda **k: real(transport=httpx.MockTransport(answer)), HTTPError=httpx.HTTPError))

    async def run():
        assert [v["id"] for v in await youtube.recent_uploads("t", 14)] == ["new"]
        videos, missing = await youtube.public_uploads("t", ["@someone", "@nobody"])
        assert missing == ["@nobody"] and [v["views"] for v in videos] == [7, 0]
        await youtube.update_snippet("t", "new", {"title": "T", "description": "D", "tags": ["a"], "categoryId": "22",
                                                  "defaultLanguage": "hi", "channelId": "UC", "thumbnails": {}})
        assert sent == [{"id": "new", "snippet": {"title": "T", "description": "D", "tags": ["a"], "categoryId": "22", "defaultLanguage": "hi"}}]
    asyncio.run(run())
