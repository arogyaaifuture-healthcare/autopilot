"""AI video clips: animate a still image with Runway (image-to-video). Never raises for provider problems: returns None."""
import asyncio
import base64
import hashlib
import logging
import time
from pathlib import Path

import httpx

from ..config import settings
from . import keys, video as V

log = logging.getLogger("runway")
BASE = "https://api.dev.runwayml.com/v1"
VERSION = "2024-11-06"
MOTION = "slow cinematic camera movement, subtle natural motion, realistic, stable, no text"


async def _data_uri(image: Path, tmp: Path) -> str:
    jpg = tmp.with_suffix(".jpg")
    await V.run("ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", str(image), "-vf", "scale=1280:-2", "-q:v", "4", str(jpg))
    uri = "data:image/jpeg;base64," + base64.b64encode(jpg.read_bytes()).decode()
    jpg.unlink(missing_ok=True)
    return uri


async def animate(image: Path, hint: str, portrait: bool, cache: Path, timeout: float = 480) -> Path | None:
    key = keys.pick("runway", settings.runway_api_key)
    if not key:
        return None
    ratio = "720:1280" if portrait else "1280:720"
    dest = cache / f"clip_{hashlib.sha1((image.name + hint + ratio + settings.runway_model).encode()).hexdigest()[:20]}.mp4"
    if dest.exists():
        return dest
    headers = {"Authorization": f"Bearer {key}", "X-Runway-Version": VERSION}
    try:
        cache.mkdir(parents=True, exist_ok=True)
        uri = await _data_uri(image, cache / f"_tmp_{image.stem}")
        async with httpx.AsyncClient(timeout=60, follow_redirects=True) as c:
            r = await c.post(f"{BASE}/image_to_video", headers=headers, json={
                "model": settings.runway_model, "promptImage": uri, "ratio": ratio,
                "promptText": f"{hint[:600]}. {MOTION}", "duration": settings.ai_clip_seconds})
            if r.status_code != 200:
                log.warning("runway submit failed %s %s", r.status_code, r.text[:200])
                return None
            task, t0 = r.json()["id"], time.time()
            while time.time() - t0 < timeout:
                await asyncio.sleep(6)       # Runway asks for polling no more than once every 5 seconds
                s = await c.get(f"{BASE}/tasks/{task}", headers=headers)
                if s.status_code != 200:
                    continue
                j = s.json()
                if j.get("status") == "SUCCEEDED" and j.get("output"):
                    tmp = dest.with_suffix(".part")
                    async with c.stream("GET", j["output"][0]) as dl:   # output links expire after 24-48h: download now
                        if dl.status_code != 200:
                            return None
                        with open(tmp, "wb") as fh:
                            async for chunk in dl.aiter_bytes(1 << 16):
                                fh.write(chunk)
                    tmp.rename(dest)
                    return dest
                if j.get("status") in ("FAILED", "CANCELLED"):
                    log.warning("runway task failed: %s", str(j)[:200])
                    return None
    except Exception:
        log.warning("runway animate failed", exc_info=True)
    return None
