"""Real FFmpeg render test (skipped if ffmpeg is missing). Uses synthetic audio and a synthetic stock clip: no network."""
import asyncio
import shutil
import tempfile
import time
from pathlib import Path

import pytest

from app.services import pure_media as pm
from app.services import video as V

pytestmark = pytest.mark.skipif(not V.have_ffmpeg(), reason="ffmpeg not installed")
SCENES = [("hi", "यह पहला दृश्य है। भारत की कहानी यहीं से शुरू होती है।", 3.0),
          ("bn", "এটি দ্বিতীয় দৃশ্য। আমাদের গল্প এখান থেকে এগিয়ে চলে।", 4.2),
          ("pa", "ਇਹ ਤੀਜਾ ਦ੍ਰਿਸ਼ ਹੈ। ਸਾਡੀ ਕਹਾਣੀ ਇੱਥੇ ਖ਼ਤਮ ਹੁੰਦੀ ਹੈ।", 2.5)]


def test_render_pipeline(keep: str | None = None):
    async def go(tmp: Path):
        clip = tmp / "stock.mp4"
        await V.run("ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc2=s=640x360:d=2:r=30", "-pix_fmt", "yuv420p", str(clip))
        music = tmp / "music.mp3"
        await V.run("ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "sine=frequency=330:duration=3", str(music))
        w, h = pm.target_size("landscape", 720)
        parts, expected = [], 0.0

        async def one(i, lang, text, secs):
            audio = tmp / f"a{i}.mp3"
            await V.run("ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", f"sine=frequency={200 + i * 50}:duration={secs}", str(audio))
            dur = await V.probe_duration(audio) + 0.35
            words = pm.words_from_alignment(None, text, dur - 0.35)
            ass = tmp / f"s{i}.ass"
            ass.write_text(pm.ass_document(pm.caption_events(words, pm.max_chars_per_line(w, h, lang)), w, h, pm.font_for(lang)), encoding="utf-8")
            out = tmp / f"p{i}.mp4"
            await V.render_scene(out, audio, dur, w, h, ass, clip if i == 1 else None, None)  # scene 1 loops a short clip
            return out, dur

        t0 = time.time()
        res = await asyncio.gather(*[one(i, *s) for i, s in enumerate(SCENES)])
        parts = [r[0] for r in res]; expected = sum(r[1] for r in res)
        body = tmp / "body.mp4"; await V.concat(parts, body)
        final = tmp / "final.mp4"; await V.finalize(body, final, music)
        plain = tmp / "plain.mp4"; await V.finalize(body, plain, None)
        for f in (final, plain):
            d = await V.probe_duration(f)
            assert abs(d - expected) < 0.5, (f.name, d, expected)
        info = await V.run("ffprobe", "-v", "error", "-show_entries", "stream=codec_type,width,height", "-of", "csv=p=0", str(final))
        assert "video,1280,720" in info and "audio" in info, info
        await V.poster(final, tmp / "poster.jpg", 0.5)
        assert (tmp / "poster.jpg").stat().st_size > 1000
        return time.time() - t0, expected

    with tempfile.TemporaryDirectory() as d:
        secs, dur = asyncio.run(go(Path(d)))
        print(f"rendered {dur:.1f}s of video in {secs:.1f}s")
        if keep:
            shutil.copytree(d, keep, dirs_exist_ok=True)
