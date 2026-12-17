"""Thumbnails: 1280x720 JPEG, under YouTube's 2 MB limit. Free variants come from the video's own frames; one optional AI variant."""
import math
from pathlib import Path

from . import pure_media as pm
from . import video as V

W, H = 1280, 720
COLORS = ["&H00FFFFFF", "&H0000D4FF", "&H00FFE066"]     # white, yellow, light blue (ASS is BGR)
MAX_BYTES = 2 * 1024 * 1024
FROM_VIDEO_CROP = 0.76    # burned-in captions live in the bottom ~20%: crop them away before composing


def _vf(ass: Path, fonts_dir: str | None, crop_captions: bool) -> str:
    pre = f"crop=iw:ih*{FROM_VIDEO_CROP}:0:0," if crop_captions else ""
    sub = f"subtitles='{V._esc_filter_path(str(ass))}'" + (f":fontsdir='{V._esc_filter_path(fonts_dir)}'" if fonts_dir else "")
    return (f"{pre}scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},eq=saturation=1.25:contrast=1.08,"
            f"drawbox=x=0:y=ih*0.50:w=iw:h=ih*0.50:color=black@0.45:t=fill,{sub}")


async def _render(src: list[str], ass: Path, out: Path, fonts_dir: str | None, crop_captions: bool):
    for q in (3, 6, 10):     # shrink quality until it fits YouTube's size limit
        await V.run("ffmpeg", "-y", "-hide_banner", "-loglevel", "error", *src, "-frames:v", "1", "-vf", _vf(ass, fonts_dir, crop_captions), "-q:v", str(q), str(out))
        if out.stat().st_size <= MAX_BYTES:
            return
    raise V.RenderError("Could not make a thumbnail under 2 MB")


async def from_video(video: Path, out_dir: Path, hooks: list[str], lang: str, duration: float, fonts_dir: str | None = None) -> list[str]:
    out_dir.mkdir(parents=True, exist_ok=True)
    names = []
    for i, hook in enumerate(hooks[:3]):
        ass = out_dir / f"t{i}.ass"
        ass.write_text(pm.thumb_ass(hook, W, H, pm.font_for(lang), COLORS[i % 3]), encoding="utf-8")
        t = max(0.5, duration * (0.18, 0.45, 0.72)[i % 3])
        await _render(["-ss", f"{t:.2f}", "-i", str(video)], ass, out_dir / f"t{i}.jpg", fonts_dir, True)
        ass.unlink(missing_ok=True)
        names.append(f"thumbs/t{i}.jpg")
    return names


async def from_image(image: Path, out_dir: Path, hook: str, lang: str, index: int, fonts_dir: str | None = None) -> str:
    out_dir.mkdir(parents=True, exist_ok=True)
    ass = out_dir / f"t{index}.ass"
    ass.write_text(pm.thumb_ass(hook, W, H, pm.font_for(lang), COLORS[index % 3]), encoding="utf-8")
    await _render(["-i", str(image)], ass, out_dir / f"t{index}.jpg", fonts_dir, False)
    ass.unlink(missing_ok=True)
    return f"thumbs/t{index}.jpg"
