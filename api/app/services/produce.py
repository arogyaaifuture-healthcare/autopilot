"""Phase 3-5 job: approved script -> finished video. Wires the database, voice providers and the footage chain into services.assemble."""
import hashlib
import shutil
from pathlib import Path

from .. import credits
from ..config import settings
from ..models import Script, Topic, Video
from . import audiogen, costing, keys, tts
from .assemble import assemble
from .pure_media import target_size
from .sources import build_sources
from .visuals_chain import AIGate, resolve

MUSIC_EXT = {".mp3", ".wav", ".m4a", ".ogg", ".flac"}


def pick_library_music(job_id: str) -> Path | None:
    d = Path(settings.music_dir)
    tracks = sorted(p for p in d.glob("*") if p.suffix.lower() in MUSIC_EXT) if d.is_dir() else []
    return tracks[int(hashlib.md5(job_id.encode()).hexdigest(), 16) % len(tracks)] if tracks else None


async def choose_music(mood: str, job_id: str, cache: Path) -> Path | None:
    if mood in (None, "", "off"):
        return None
    if mood == "library":
        mine = pick_library_music(job_id)      # tracks the operator licensed; falls back to a generated bed
        if mine:
            return mine
        mood = "calm"
    return await audiogen.make_music(mood, cache / f"music_{mood}.mp3")


async def produce_video(db, job) -> dict:
    p = job.payload
    script = await db.get(Script, p["script_id"])
    if not script or script.user_id != job.user_id or script.status != "approved":
        raise ValueError("The script must be approved before making a video.")
    provider = p.get("voice_provider", "elevenlabs")
    voice_id = p.get("voice_id") or {"sarvam": settings.sarvam_speaker, "google": ""}.get(provider, settings.eleven_default_voice_id)
    if not voice_id and provider != "google":      # Google picks a voice for the language
        raise ValueError("Choose a voice first.")
    jid, uid, lang = job.id, job.user_id, script.language
    rel = f"{uid}/{jid}"
    work = Path(settings.media_dir) / rel
    cache = Path(settings.media_dir) / "_asset_cache"
    w, h = target_size(p["format"], int(p["resolution"]))
    n = len(script.content["scenes"])
    reserved_ai = int(p.get("ai_reserved", 0))
    img_gate = AIGate(n) if p.get("ai_fallback") and reserved_ai else None   # can never exceed what the user pre-approved
    clip_gate = AIGate(int(p.get("ai_clips", 0))) if p.get("ai_clips") and reserved_ai else None
    sources = build_sources(cache, p["format"] == "portrait", min(w, h), set(), img_gate, clip_gate)

    async def voice_fn(i, scene, prev, nxt):
        return await tts.synthesize(scene["narration"], voice_id, lang, prev, nxt, provider)

    async def clip_fn(i, scene, w_, h_, portrait):
        a = await resolve(sources, scene.get("visual_hint", ""), allow_paid=bool(img_gate or clip_gate))
        return (a.path, a.attribution, a.kind, a.source) if a else None

    async def progress(pct: int):
        if pct > job.progress:  # only moves forward; also bumps updated_at so the stuck-job reaper knows we're alive
            job.progress = pct
            await db.commit()

    style = p.get("style", "cinematic")
    try:
        music = await choose_music(p.get("music_mood", "off"), jid, cache)
        sfx = await audiogen.make_whoosh(cache / "whoosh.mp3") if style == "cinematic" else None
        out = await assemble(work, lang, script.content["scenes"], p["format"], int(p["resolution"]), voice_fn, clip_fn, music, progress,
                             fonts_dir=settings.fonts_dir or None, parallel=settings.render_parallel, style=style,
                             title=script.content.get("title"), sfx=sfx)
    except BaseException:
        shutil.rmtree(work, ignore_errors=True)  # no half-finished files left behind
        raise
    imgs, clips = (img_gate.used if img_gate else 0), (clip_gate.used if clip_gate else 0)
    mine = {pv for pv in ("openai", "runway") if keys.mine(pv)}
    unused = reserved_ai - costing.actual_ai_credits(imgs, clips, mine)   # only pay for what was actually generated
    if unused > 0:
        await credits.apply(db, uid, unused, "ai_unused_refund", f"unused:{jid}", jid)
        job.credits_reserved = max(0, job.credits_reserved - unused)
    topic = await db.get(Topic, script.topic_id)
    v = Video(user_id=uid, script_id=script.id, job_id=jid, title=script.content.get("title") or "Untitled", language=lang,
              fmt=p["format"], resolution=int(p["resolution"]), duration=out["duration"], size_bytes=out["size"], rel_dir=rel,
              attributions=out["attributions"], meta={"scenes": out["scene_meta"], "by_source": out["by_source"], "ai_images": imgs, "ai_clips": clips,
                                                      "style": style, "voice_provider": provider,
                                                      "channel_id": (topic.data or {}).get("channel_id", "") if topic else ""})
    db.add(v)
    await db.flush()
    vid = v.id
    await db.commit()
    return {"video_id": vid, "duration": out["duration"], "by_source": out["by_source"], "ai_images": imgs, "ai_clips": clips}
