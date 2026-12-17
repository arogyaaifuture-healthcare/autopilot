import asyncio
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace as NS

import pytest

from app.services import pure_upload as U


def test_validate_upload():
    now = datetime(2026, 12, 16, 12, 0, tzinfo=timezone.utc)
    ok = U.validate_upload({"title": "  My <b>video</b> ", "description": "hi", "tags": ["a", "A", "b"]}, now)
    assert ok["privacy"] == "private" and "<" not in ok["title"] and ok["tags"] == ["a", "b"] and ok["synthetic"] is True and ok["made_for_kids"] is False
    s = U.validate_upload({"title": "t", "privacy": "public", "publish_at": "2026-12-20T10:00:00+05:30"}, now)
    assert s["privacy"] == "private" and s["publish_at"] == "2026-12-20T04:30:00.000Z"        # scheduled videos are uploaded as private
    for bad in ({"title": ""}, {"title": "t", "privacy": "secret"}, {"title": "t", "publish_at": "2026-12-16T12:05:00+00:00"},
                {"title": "t", "publish_at": "2026-12-20T10:00:00"}, {"title": "t", "publish_at": "nope"}, {"title": "t", "category_id": "x"},
                {"title": "t", "description": "é" * 3000}):
        with pytest.raises(ValueError):
            U.validate_upload(bad, now)


def test_range_parsing_and_errors():
    assert U.next_offset("bytes=0-1048575") == 1048576 and U.next_offset(None) == 0 and U.next_offset("garbage") == 0
    assert "daily upload limit" in U.friendly_error(403, '{"error":{"errors":[{"reason":"quotaExceeded"}]}}')
    assert "Reconnect" in U.friendly_error(401, "") and "details" in U.friendly_error(400, "")


class FakeServer:
    """Simulates YouTube's resumable endpoint: stores bytes, can drop connections, return 500s, or reject."""
    def __init__(self, total, script=()):
        self.total, self.have, self.script, self.calls = total, bytearray(), list(script), 0

    async def put(self, data, rng):
        self.calls += 1
        step = self.script.pop(0) if self.script else None
        if step == "drop":
            raise ConnectionError("reset")
        if step == "500":
            return NS(status_code=503, headers={}, text="busy", json=lambda: {})
        if step == "403":
            return NS(status_code=403, headers={}, text="quotaExceeded", json=lambda: {})
        if rng.startswith("bytes */"):
            return NS(status_code=308, headers={"range": f"bytes=0-{len(self.have) - 1}"} if self.have else {}, text="", json=lambda: {})
        start = int(rng.split(" ")[1].split("-")[0])
        self.have[start:start + len(data)] = data       # overwrite from the claimed offset, like a real server
        if len(self.have) >= self.total:
            return NS(status_code=200, headers={}, text="", json=lambda: {"id": "VID123"})
        return NS(status_code=308, headers={"range": f"bytes=0-{len(self.have) - 1}"}, text="", json=lambda: {})


def _run(script, size=1000, chunk=256):
    async def go():
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "v.mp4"; payload = bytes(range(256)) * (size // 256) + bytes(size % 256); f.write_bytes(payload)
            srv, marks = FakeServer(size, script), []

            async def prog(p): marks.append(p)
            async def nosleep(_): pass
            res = await U.resumable_send(srv.put, f, size, prog, chunk=chunk, sleep=nosleep)
            return res, bytes(srv.have), payload, marks, srv
    return asyncio.run(go())


def test_clean_upload_is_byte_exact():
    res, got, want, marks, _ = _run([])
    assert res["id"] == "VID123" and got == want and marks == sorted(marks)


def test_survives_dropped_connections_and_5xx():
    res, got, want, _, srv = _run([None, "drop", "500", None, "drop"])
    assert res["id"] == "VID123" and got == want       # resumed from what the server had, no gaps, no corruption


def test_hard_errors_stop_immediately_with_friendly_message():
    with pytest.raises(U.UploadError, match="daily upload limit"):
        _run(["403"])


def test_gives_up_after_repeated_failures():
    with pytest.raises(U.UploadError, match="kept failing"):
        _run(["drop"] * 30)
