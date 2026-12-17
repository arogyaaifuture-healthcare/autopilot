"""Full assembly test with FAKE voice and stock providers (needs ffmpeg, no network, no DB)."""
import asyncio
import tempfile
from pathlib import Path

import pytest

from app.services import video as V
from app.services.assemble import assemble

pytestmark = pytest.mark.skipif(not V.have_ffmpeg(), reason="ffmpeg not installed")
SCENES = [{"n": i + 1, "narration": f"यह दृश्य संख्या {i + 1} है। हम अपनी कहानी आगे बढ़ाते हैं और दर्शकों को जोड़ते हैं।", "visual_hint": "city skyline at night"} for i in range(6)]


async def _fake_voice_factory(tmp: Path, fail_at: int | None = None):
    async def voice(i, scene, prev, nxt):
        if fail_at == i:
            raise RuntimeError("voice provider down")
        p = tmp / f"fake{i}.mp3"
        await V.run("ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", f"sine=frequency={180 + 30 * i}:duration={2.0 + 0.3 * i}", str(p))
        return p.read_bytes(), None  # no alignment -> even word timing fallback
    return voice


def test_assemble_portrait_and_failure():
    async def go(tmp: Path):
        clip = tmp / "c.mp4"
        await V.run("ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc2=s=640x360:d=3:r=30", "-pix_fmt", "yuv420p", str(clip))

        async def clip_fn(i, scene, w, h, portrait):
            return (clip, {"url": "https://www.pexels.com/video/1", "author": "A", "author_url": "https://www.pexels.com/@a"}) if i % 2 == 0 else None

        marks = []

        async def prog(p): marks.append(p)
        out = await assemble(tmp / "ok", "hi", SCENES, "portrait", 720, await _fake_voice_factory(tmp), clip_fn, None, prog)
        expected = sum(2.0 + 0.3 * i for i in range(6)) + 0.35 * 5 + 0.8
        assert abs(out["duration"] - expected) < 0.7, (out["duration"], expected)
        assert (out["width"], out["height"]) == (720, 1280) and len(out["attributions"]) == 1  # same clip url deduped
        assert marks == sorted(marks) and marks[-1] == 100
        names = {p.name for p in (tmp / "ok").iterdir()}
        assert names == {"final.mp4", "poster.jpg", "captions.srt"}, names  # intermediates cleaned up
        srt = (tmp / "ok" / "captions.srt").read_text(encoding="utf-8")
        assert srt.startswith("1\n00:00:00,") and "-->" in srt

        # failure in one scene: raises promptly, nothing hangs
        with pytest.raises(RuntimeError):
            await asyncio.wait_for(assemble(tmp / "bad", "hi", SCENES, "landscape", 720, await _fake_voice_factory(tmp, 3), clip_fn, None, prog), 60)

    with tempfile.TemporaryDirectory() as d:
        asyncio.run(go(Path(d)))
