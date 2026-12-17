import asyncio
import tempfile
from pathlib import Path

import pytest

from app.services import audiogen
from app.services import video as V
from app.services.assemble import assemble

pytestmark = pytest.mark.skipif(not V.have_ffmpeg(), reason="ffmpeg not installed")
SCENES = [{"n": i + 1, "section": "Intro" if i < 2 else "Main" if i < 4 else "End", "narration": f"यह दृश्य {i + 1} है। हम कहानी आगे बढ़ाते हैं।", "visual_hint": "city"} for i in range(6)]


def test_generated_music_and_whoosh_exist_and_loop_length():
    async def go(tmp: Path):
        for mood in audiogen.MOODS:
            f = await audiogen.make_music(mood, tmp / f"{mood}.mp3")
            assert abs(await V.probe_duration(f) - audiogen.LOOP) < 0.5
        w = await audiogen.make_whoosh(tmp / "w.mp3")
        assert 0.5 < await V.probe_duration(w) < 1.0
    with tempfile.TemporaryDirectory() as d:
        asyncio.run(go(Path(d)))


def test_cinematic_video_with_title_outro_music_and_sfx():
    async def go(tmp: Path):
        clip = tmp / "c.mp4"
        await V.run("ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc2=s=640x360:d=3:r=30", "-pix_fmt", "yuv420p", str(clip))
        music = await audiogen.make_music("uplift", tmp / "m.mp3")
        sfx = await audiogen.make_whoosh(tmp / "w.mp3")

        async def voice(i, sc, p, n):
            f = tmp / f"v{i}.mp3"
            await V.run("ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", f"sine=frequency={200 + 20 * i}:duration=3", str(f))
            return f.read_bytes(), None

        async def clipfn(i, sc, w, h, portrait):
            return (clip, None, "video", "pexels_video") if i % 2 == 0 else None

        async def prog(p): pass
        out = await assemble(tmp / "o", "hi", SCENES, "landscape", 720, voice, clipfn, music, prog, style="cinematic", title="सबसे अच्छे फ़ोन 2027", sfx=sfx)
        final = tmp / "o" / "final.mp4"
        expected = 6 * 3 + 5 * 0.35 + 0.8
        assert abs(out["duration"] - expected) < 0.8 and out["by_source"] == {"pexels_video": 3, "generated_background": 3}
        assert [s["section"] for s in out["scene_meta"]][:3] == ["Intro", "Intro", "Main"]
        await V.run("ffmpeg", "-y", "-loglevel", "error", "-ss", "1.5", "-i", str(final), "-frames:v", "1", "/tmp/cine_title.png")   # title card on scene 1
        await V.run("ffmpeg", "-y", "-loglevel", "error", "-ss", str(out["duration"] - 1.5), "-i", str(final), "-frames:v", "1", "/tmp/cine_outro.png")
    with tempfile.TemporaryDirectory() as d:
        asyncio.run(go(Path(d)))
