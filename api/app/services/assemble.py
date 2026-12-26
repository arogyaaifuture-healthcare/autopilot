"""Turns an approved script into a finished video. No database or network imports: providers are injected, so this is fully testable."""
import asyncio
from pathlib import Path
from typing import Awaitable, Callable

from . import pure_media as pm
from . import video as V

MOTIONS = ('in', 'pan', 'out', 'left', 'up')
GAP = 0.35        # silence after each scene
TAIL = 0.8        # extra hold on the last scene


def _norm(c):
    """clip_fn may return None, (path, attribution), (path, attribution, kind) or (path, attribution, kind, source)."""
    if not c:
        return None, None, "video", "generated_background"
    path, attr = c[0], c[1]
    return path, attr, (c[2] if len(c) > 2 else "video"), (c[3] if len(c) > 3 else "stock")


async def assemble(work: Path, lang: str, scenes: list[dict], fmt: str, resolution: int,
                   voice_fn: Callable[[int, dict, str | None, str | None], Awaitable[tuple[bytes, dict | None]]],
                   clip_fn: Callable[[int, dict, int, int, bool], Awaitable[tuple | None]],
                   music: Path | None, progress: Callable[[int], Awaitable[None]],
                   fonts_dir: str | None = None, parallel: int = 0, voice_concurrency: int = 3, clip_concurrency: int = 3,
                   style: str = "clean", title: str | None = None, sfx: Path | None = None) -> dict:
    if not scenes:
        raise ValueError("The script has no scenes.")
    if not V.have_ffmpeg():
        raise V.RenderError("Video rendering is not available on this server (ffmpeg missing).")
    w, h = pm.target_size(fmt, resolution)
    work.mkdir(parents=True, exist_ok=True)
    n = len(scenes)
    sv, sc, sr = asyncio.Semaphore(voice_concurrency), asyncio.Semaphore(clip_concurrency), asyncio.Semaphore(parallel or V.default_parallel())
    done = 0
    lock = asyncio.Lock()
    results: dict[int, dict] = {}
    attributions: list[dict] = []
    by_source: dict[str, int] = {}

    async def get_voice(i):
        async with sv:
            prev = scenes[i - 1]["narration"][-300:] if i else None
            nxt = scenes[i + 1]["narration"][:300] if i + 1 < n else None
            return await voice_fn(i, scenes[i], prev, nxt)

    async def get_clip(i):
        async with sc:
            try:
                return await clip_fn(i, scenes[i], w, h, fmt == "portrait")
            except Exception:
                return None  # a missing stock clip must never fail the video: fall back to a generated background

    async def one(i):
        nonlocal done
        scene = scenes[i]
        (audio_bytes, alignment), clip = await asyncio.gather(get_voice(i), get_clip(i))
        audio = work / f"a{i:03d}.mp3"
        audio.write_bytes(audio_bytes)
        speech = await V.probe_duration(audio)
        dur = speech + (TAIL if i == n - 1 else GAP)
        words = pm.words_from_alignment(alignment, scene["narration"], speech)
        events = pm.caption_events(words, pm.max_chars_per_line(w, h, lang))
        ass = work / f"s{i:03d}.ass"
        cine = style == "cinematic"
        ass.write_text(pm.ass_document(events, w, h, pm.font_for(lang), title=title if (cine and i == 0) else None,
                                       outro="Like  •  Subscribe" if (cine and i == n - 1) else None, dur=dur, animate=cine,
                                       section=scene.get("section") if (cine and i and scene.get("section") != scenes[i - 1].get("section")) else None), encoding="utf-8")
        out = work / f"p{i:03d}.mp4"
        path, attr, kind, source = _norm(clip)
        async with sr:
            await V.render_scene(out, audio, dur, w, h, ass, path if kind == "video" else None, fonts_dir,
                                 still=path if kind == "image" else None, motion=MOTIONS[i % len(MOTIONS)], style=style,
                                 fade_in=0.0 if (i == 0 or not cine) else 0.18, fade_out=(0.7 if i == n - 1 else 0.18) if cine else 0.0)
        async with lock:
            results[i] = {"part": out, "dur": dur, "events": events}
            if attr:
                attributions.append(attr)
            by_source[source] = by_source.get(source, 0) + 1
            done += 1
            await progress(5 + int(85 * done / n))

    tasks = [asyncio.create_task(one(i)) for i in range(n)]
    try:
        await asyncio.gather(*tasks)
    except BaseException:
        for t in tasks:
            t.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        raise

    parts = [results[i]["part"] for i in range(n)]
    offsets, t = [], 0.0
    for i in range(n):
        offsets.append(t)
        t += results[i]["dur"]
    body, final = work / "body.mp4", work / "final.mp4"
    await V.concat(parts, body)
    await progress(93)
    bounds = [max(offsets[i] - 0.15, 0.0) for i in range(1, n) if scenes[i].get("section") != scenes[i - 1].get("section")]
    await V.finalize(body, final, music, sfx, bounds)
    await V.poster(final, work / "poster.jpg", min(1.0, t / 2))
    srt = work / "captions.srt"
    srt.write_text(pm.srt_document([(offsets[i], results[i]["events"]) for i in range(n)]), encoding="utf-8")
    for f in list(work.glob("a*.mp3")) + list(work.glob("s*.ass")) + list(work.glob("p*.mp4")) + list(work.glob("_bg_*.jpg")) + [body]:
        f.unlink(missing_ok=True)  # keep only final.mp4, poster.jpg, captions.srt
    seen, uniq = set(), []
    for a in attributions:
        k = a.get("url") or a.get("author") or str(a)
        if k not in seen:
            seen.add(k); uniq.append(a)
    await progress(100)
    scene_meta = [{"n": scenes[i].get("n", i + 1), "section": scenes[i].get("section", ""), "start": round(offsets[i], 2),
                   "end": round(offsets[i] + results[i]["dur"], 2)} for i in range(n)]
    return {"duration": await V.probe_duration(final), "size": final.stat().st_size, "attributions": uniq,
            "width": w, "height": h, "by_source": by_source, "scene_meta": scene_meta}
