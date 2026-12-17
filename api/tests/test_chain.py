import asyncio
from pathlib import Path

import pytest

from app.services import sources_pure as sp
from app.services.visuals_chain import AIGate, Asset, Source, queries_for, resolve


def _src(name, result, paid=False, log=None, boom=False):
    async def f(q, hint):
        if log is not None:
            log.append((name, q))
        if boom:
            raise RuntimeError("provider down")
        return result
    return Source(name, f, paid)


A = lambda s, k="video": Asset(Path("/x"), k, s)


def test_free_sources_first_and_paid_last():
    log = []
    got = asyncio.run(resolve([_src("pexels_video", None, log=log), _src("pixabay_video", A("pixabay_video"), log=log), _src("ai", A("ai", "image"), True, log)],
                              "drone shot of Taj Mahal at sunrise", allow_paid=True))
    assert got.source == "pixabay_video" and not any(n == "ai" for n, _ in log)


def test_paid_skipped_when_not_allowed_and_tried_once_when_allowed():
    log = []
    assert asyncio.run(resolve([_src("ai", A("ai", "image"), True, log)], "city at night", allow_paid=False)) is None and log == []
    log.clear()
    assert asyncio.run(resolve([_src("ai", None, True, log)], "big red old city at night", allow_paid=True)) is None
    assert len(log) == 1   # never a second paid attempt for the same scene


def test_provider_errors_fall_through_and_free_sources_retry_simpler_queries():
    log = []
    got = asyncio.run(resolve([_src("a", None, boom=True, log=log), _src("b", None, log=log), _src("c", A("c"), log=log)], "a very long descriptive footage hint here", True))
    assert got.source == "c" and len([1 for n, _ in log if n == "b"]) == len(queries_for("a very long descriptive footage hint here"))


def test_nothing_found_returns_none_for_generated_background():
    assert asyncio.run(resolve([_src("a", None)], "x", True)) is None


def test_ai_gate_caps_and_refunds_failures():
    async def go():
        g = AIGate(2)
        assert await g.take() and await g.take() and not await g.take()
        await g.give_back(); assert await g.take()
        await g.confirm(); assert g.used == 1
    asyncio.run(go())


def test_picks_follow_provider_shapes():
    pv = [{"id": 1, "duration": 12, "video_files": [{"file_type": "video/mp4", "link": "u1", "height": 480}, {"file_type": "video/mp4", "link": "u2", "height": 1080}]}]
    v, f = sp.pick_pexels_video(pv, 720, "q", set()); assert f["height"] == 1080            # smallest file that is big enough
    assert sp.pick_pexels_video(pv, 720, "q", {("pexels", 1)}) is None                      # never reuse a clip in one video
    pb = [{"id": 5, "duration": 10, "videos": {"large": {"url": "L", "width": 1920, "height": 1080}, "medium": {"url": "M", "width": 1280, "height": 720}, "tiny": {"url": "T", "width": 480, "height": 270}}}]
    h, f = sp.pick_pixabay_video(pb, False, 720, "q", set()); assert f["url"] == "M"
    assert sp.pick_pixabay_video(pb, True, 720, "q", set()) is None                         # landscape clip rejected for portrait video
    assert sp.pick_pexels_photo([{"id": 9, "src": {"large2x": "P"}}], "q", set())[1] == "P"
    assert sp.pick_pixabay_photo([{"id": 3, "largeImageURL": "X"}], "q", set())[1] == "X"
    assert sp.pick_pixabay_photo([{"id": 3}], "q", set()) is None
