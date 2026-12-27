"""FFmpeg rendering. Every scene is rendered independently (in parallel), then joined without re-encoding video."""
import asyncio
import math
import os
import shutil
import time
from pathlib import Path

FPS = 30


class RenderError(Exception):
    pass


async def run(*args: str) -> str:
    p = await asyncio.create_subprocess_exec(*args, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
    try:
        out, err = await p.communicate()
    except BaseException:  # cancelled (job failed or timed out): never leave orphan ffmpeg processes burning CPU
        try:
            p.kill()
        except ProcessLookupError:
            pass
        await p.wait()
        raise
    if p.returncode != 0:
        raise RenderError(f"{args[0]} failed: {err.decode(errors='replace')[-400:]}")
    return out.decode()


async def probe_duration(path: str | Path) -> float:
    out = await run("ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=nw=1:nk=1", str(path))
    return float(out.strip())


def _esc_filter_path(p: str) -> str:
    return p.replace("\\", "/").replace(":", "\\:").replace("'", "\\'")


def _kenburns(w: int, h: int, duration: float, motion: str) -> str:
    n = max(1, math.ceil(duration * FPS))
    z, x, y = {"in": (f"1+0.15*on/{n}", "iw/2-(iw/zoom/2)", "ih/2-(ih/zoom/2)"),
               "out": (f"1.15-0.15*on/{n}", "iw/2-(iw/zoom/2)", "ih/2-(ih/zoom/2)"),
               "pan": ("1.15", f"(iw-iw/zoom)*on/{n}", "ih/2-(ih/zoom/2)"),
               "left": ("1.15", f"(iw-iw/zoom)*(1-on/{n})", "ih/2-(ih/zoom/2)"),
               "up": ("1.15", "iw/2-(iw/zoom/2)", f"(ih-ih/zoom)*(1-on/{n})")}[motion]
    return (f"scale={2 * w}:{2 * h}:force_original_aspect_ratio=increase,crop={2 * w}:{2 * h},"
            f"zoompan=z='{z}':x='{x}':y='{y}':d={n}:s={w}x{h}:fps={FPS},setsar=1,format=yuv420p")


# Profiled on 1080p: colorbalance cost more than all other effects together, so the grade is eq + a light cool tint + vignette.
CINEMATIC = ",eq=contrast=1.07:saturation=1.12:gamma=0.97,lutyuv=u='clip(val+2,0,255)':v='clip(val-2,0,255)',vignette=angle=PI/5:eval=init"
GRAIN = ",noise=alls=4:allf=t"      # optional film grain (about +35% render time)


async def gradient_image(w: int, h: int, folder: Path) -> Path:
    """One cached still for scenes with no footage: far cheaper than generating a moving gradient for every scene."""
    p = folder / f"_bg_{w}x{h}.jpg"
    if not p.exists():
        tmp = p.with_name(f"{p.stem}.{os.getpid()}.{id(p)}.{time.monotonic_ns()}.tmp.jpg")
        await run("ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i",
                  f"gradients=s={w}x{h}:c0=0x1b1035:c1=0x0b3a4a:x0=0:y0=0:x1={w}:y1={h}:d=1:rate=1", "-frames:v", "1", "-q:v", "3", str(tmp))
        os.replace(tmp, p)
    return p


async def render_scene(out: Path, audio: Path, duration: float, w: int, h: int, ass: Path | None, clip: Path | None,
                       fonts_dir: str | None, threads: int = 2, still: Path | None = None, motion: str = "in",
                       style: str = "clean", fade_in: float = 0.0, fade_out: float = 0.0, grain: bool = False) -> None:
    """One scene: background (stock clip, a photo with slow zoom, or a dark gradient) + narration + burned-in captions."""
    if not still and not clip:
        still = await gradient_image(w, h, out.parent)
    vf = _kenburns(w, h, duration, motion) if still else f"scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h},setsar=1,fps={FPS},format=yuv420p"
    if style == "cinematic":      # grade + vignette (+ optional grain), applied BEFORE captions so text stays crisp
        vf += CINEMATIC + (GRAIN if grain else "")
    if fade_in > 0:
        vf += f",fade=t=in:st=0:d={fade_in:.2f}"
    if fade_out > 0:
        vf += f",fade=t=out:st={max(duration - fade_out, 0):.2f}:d={fade_out:.2f}"
    if ass:
        vf += f",subtitles='{_esc_filter_path(str(ass))}'" + (f":fontsdir='{_esc_filter_path(fonts_dir)}'" if fonts_dir else "")
    if still:
        src = ["-i", str(still)]
    elif clip:
        src = ["-stream_loop", "-1", "-i", str(clip)]
    af = f"apad=whole_dur={duration:.3f},afade=t=in:d=0.01,afade=t=out:st={max(duration - 0.05, 0):.3f}:d=0.05"
    await run("ffmpeg", "-y", "-hide_banner", "-loglevel", "error", *src, "-i", str(audio), "-t", f"{duration:.3f}",
              "-map", "0:v:0", "-map", "1:a:0", "-vf", vf, "-af", af,
              "-c:v", "libx264", "-preset", "veryfast", "-crf", "21", "-threads", str(threads), "-pix_fmt", "yuv420p",
              "-c:a", "aac", "-b:a", "192k", "-ar", "44100", "-ac", "2", "-movflags", "+faststart", str(out))


async def concat(parts: list[Path], out: Path) -> None:
    lst = out.with_suffix(".txt")
    lst.write_text("".join(f"file '{p.resolve()}'\n" for p in parts))
    await run("ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(lst), "-c", "copy", str(out))
    lst.unlink(missing_ok=True)


async def finalize(body: Path, out: Path, music: Path | None, sfx: Path | None = None, sfx_offsets: list[float] | None = None) -> None:
    """Video is copied untouched. Audio: whoosh effects at section changes, optional music ducked under the voice, loudness-normalised."""
    offs = [max(0.0, o) for o in (sfx_offsets or [])][:24]
    use_sfx = bool(sfx and offs)
    args = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", str(body)]
    idx = 1
    music_i = sfx_i = None
    if music:
        args += ["-stream_loop", "-1", "-i", str(music)]; music_i = idx; idx += 1
    if use_sfx:
        args += ["-i", str(sfx)]; sfx_i = idx; idx += 1
    parts = []
    if use_sfx:
        k = len(offs)
        parts.append(f"[{sfx_i}:a]" + (f"asplit={k}" + "".join(f"[s{i}]" for i in range(k)) if k > 1 else "anull[s0]"))
        for i, o in enumerate(offs):
            ms = int(o * 1000)
            parts.append(f"[s{i}]adelay={ms}|{ms}[d{i}]")
        parts.append("".join(f"[d{i}]" for i in range(k)) + (f"amix=inputs={k}:duration=longest:normalize=0[bus]" if k > 1 else "anull[bus]"))
        parts.append("[0:a][bus]amix=inputs=2:duration=first:normalize=0[vo]")
    else:
        parts.append("[0:a]anull[vo]")
    if music:
        parts.append("[vo]asplit=2[v][sc]")
        parts.append(f"[{music_i}:a]volume=0.35[m]")
        parts.append("[m][sc]sidechaincompress=threshold=0.02:ratio=9:attack=20:release=300[d]")
        parts.append("[v][d]amix=inputs=2:duration=first:normalize=0,loudnorm=I=-16:TP=-1.5:LRA=11[a]")
    else:
        parts.append("[vo]loudnorm=I=-16:TP=-1.5:LRA=11[a]")
    args += ["-filter_complex", ";".join(parts), "-map", "0:v", "-map", "[a]", "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-ar", "44100"]
    if music:
        args += ["-shortest"]
    await run(*args, "-movflags", "+faststart", str(out))


async def poster(video: Path, out: Path, at: float = 1.0) -> None:
    await run("ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-ss", f"{at}", "-i", str(video), "-frames:v", "1", "-q:v", "3", str(out))


def have_ffmpeg() -> bool:
    return bool(shutil.which("ffmpeg") and shutil.which("ffprobe"))


def default_parallel() -> int:
    return max(1, (os.cpu_count() or 2) // 2)  # each scene uses 2 encoder threads
