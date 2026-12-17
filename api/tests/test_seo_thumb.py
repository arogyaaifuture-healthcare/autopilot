import asyncio
import tempfile
from pathlib import Path

import pytest

from app.services import pure_seo as S
from app.services import thumbnail as T
from app.services import video as V


def test_title_and_tags_rules():
    assert S.clean_title("<b>Hello</b>  world") == "bHello/b world" or "<" not in S.clean_title("<b>Hello</b>  world")
    long = ("word " * 40).strip()
    t = S.clean_title(long); assert len(t) <= 100 and not t.endswith(" ")
    tags = S.clean_tags(["#Phones", "phones", "Best phones 2027", "x" * 80] + [f"tag{i}" for i in range(40)])
    assert tags[0] == "Phones" and len(tags) <= 15 and all(len(x) <= 30 for x in tags) and sum(len(x) + 1 for x in tags) <= 400
    assert S.clean_hashtags(["Tech Talk", "#भारत", "a b c"], 3)[0] == "#TechTalk"


def test_chapters_follow_youtube_rules():
    sm = [{"section": "Intro", "start": 0.0}, {"section": "Intro", "start": 20.0}, {"section": "Budget", "start": 60.0},
          {"section": "Quick", "start": 130.0}, {"section": "Camera", "start": 135.0}, {"section": "Verdict", "start": 300.0}]
    ch = S.build_chapters(sm, 420.0)
    assert ch[0][0] == 0.0 and len(ch) >= 3
    assert all(b[0] - a[0] >= 10 for a, b in zip(ch, ch[1:])) and 420 - ch[-1][0] >= 10
    assert "Quick" not in [c[1] for c in ch]                       # a 5-second chapter is merged away
    assert S.build_chapters([{"section": "A", "start": 0}, {"section": "B", "start": 50}], 100) == []   # fewer than 3 -> none
    assert S.fmt_ts(65) == "1:05" and S.fmt_ts(3725) == "1:02:05"


def test_description_never_exceeds_limit_and_keeps_chapters():
    body = ("यह एक बहुत लंबा विवरण है। " * 400)
    ch = [(0.0, "Intro"), (30.0, "Main"), (90.0, "End")]
    d = S.assemble_description(body, ch, "Footage: Pexels (pexels.com)", "AI-generated voice.", ["#tech"])
    assert len(d.encode("utf-8")) <= 5000 and "0:00 Intro" in d and "Footage: Pexels" in d and d.rstrip().endswith("#tech")
    assert "<" not in d and ">" not in d


def test_credit_lines():
    c = S.credit_lines([{"source": "Pexels", "author": "A"}, {"source": "Pexels", "author": "B"}, {"source": "Pixabay", "author": "C"}])
    assert "Pexels (pexels.com) - A, B" in c and "Pixabay" in c


@pytest.mark.skipif(not V.have_ffmpeg(), reason="ffmpeg not installed")
def test_thumbnail_is_16x9_jpeg_under_2mb():
    from PIL import Image

    async def go(tmp: Path):
        vid = tmp / "v.mp4"
        await V.run("ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc2=s=1920x1080:d=10:r=30", "-pix_fmt", "yuv420p", str(vid))
        names = await T.from_video(vid, tmp / "thumbs", ["सबसे अच्छे फ़ोन", "सच क्या है?", "₹20,000 में"], "hi", 10.0)
        assert len(names) == 3
        for n in names:
            p = tmp / n
            im = Image.open(p); assert im.size == (1280, 720) and p.stat().st_size <= 2 * 1024 * 1024 and im.format == "JPEG"
        img = tmp / "bg.png"; Image.new("RGB", (1536, 1024), "#336699").save(img)
        n = await T.from_image(img, tmp / "thumbs", "Best phones 2027", "en", 3)
        assert Image.open(tmp / n).size == (1280, 720)
        import shutil; shutil.copy(tmp / names[0], "/tmp/thumb_hi.jpg"); shutil.copy(tmp / n, "/tmp/thumb_en.jpg")
    with tempfile.TemporaryDirectory() as d:
        asyncio.run(go(Path(d)))
