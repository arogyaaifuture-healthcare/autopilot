import asyncio
import tempfile
from pathlib import Path

import pytest

from app.services import video as V

pytestmark = pytest.mark.skipif(not V.have_ffmpeg(), reason="ffmpeg not installed")


def test_photo_becomes_a_moving_clip():
    from PIL import Image, ImageChops, ImageDraw

    async def go(tmp: Path):
        img = Image.new("RGB", (1600, 900), "#203050")
        d = ImageDraw.Draw(img)
        for i in range(0, 1600, 80):
            d.rectangle([i, 0, i + 40, 900], fill="#406080")
        d.ellipse([600, 250, 1000, 650], fill="#ffcc00")
        p = tmp / "photo.jpg"; img.save(p)
        audio = tmp / "a.mp3"
        await V.run("ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "sine=frequency=220:duration=3", str(audio))
        for m in ("in", "out", "pan"):
            out = tmp / f"{m}.mp4"
            await V.render_scene(out, audio, 3.0, 1280, 720, None, None, None, still=p, motion=m)
            assert abs(await V.probe_duration(out) - 3.0) < 0.3
            f0, f1 = tmp / f"{m}0.png", tmp / f"{m}1.png"
            await V.run("ffmpeg", "-y", "-loglevel", "error", "-ss", "0.05", "-i", str(out), "-frames:v", "1", str(f0))
            await V.run("ffmpeg", "-y", "-loglevel", "error", "-ss", "2.8", "-i", str(out), "-frames:v", "1", str(f1))
            diff = ImageChops.difference(Image.open(f0).convert("RGB"), Image.open(f1).convert("RGB")).getbbox()
            assert diff is not None, f"{m}: first and last frame identical, no motion"
            assert Image.open(f0).size == (1280, 720)
    with tempfile.TemporaryDirectory() as d:
        asyncio.run(go(Path(d)))
