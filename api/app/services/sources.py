"""Network adapters for the footage chain. Searches are cached 24h (Pixabay requires it; it also saves Pexels quota)."""
import asyncio
import base64
import hashlib
import json
import logging
import time
from pathlib import Path

import httpx
import redis.asyncio as aioredis

from ..config import settings
from . import keys, runway, sources_pure as sp
from .visuals_chain import AIGate, Asset, Source

log = logging.getLogger("sources")
_redis = aioredis.from_url(settings.redis_url, decode_responses=True)
TTL = 24 * 3600


async def _cached(key: str, fetch):
    k = "srch:" + hashlib.sha1(key.encode()).hexdigest()
    try:
        hit = await _redis.get(k)
        if hit:
            return json.loads(hit)
    except Exception:
        pass
    data = await fetch()
    if data is not None:
        try:
            await _redis.set(k, json.dumps(data), ex=TTL)
        except Exception:
            pass
    return data


async def _within(bucket: str, limit: int, window: int) -> bool:
    try:
        key = f"{bucket}:{int(time.time() // window)}"
        n = await _redis.incr(key)
        if n == 1:
            await _redis.expire(key, window + 60)
        return n <= limit
    except Exception:
        return True


async def _download(c: httpx.AsyncClient, url: str, dest: Path) -> bool:
    if dest.exists():
        return True
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix + ".part")
    async with c.stream("GET", url) as r:
        if r.status_code != 200:
            return False
        with open(tmp, "wb") as fh:
            async for chunk in r.aiter_bytes(1 << 16):
                fh.write(chunk)
    tmp.rename(dest)
    return True


def build_sources(cache: Path, portrait: bool, min_h: int, used: set, gate: AIGate | None, clip_gate: AIGate | None = None) -> list[Source]:
    px = lambda: {"Authorization": keys.pick("pexels", settings.pexels_api_key)}
    pbk = lambda: keys.pick("pixabay", settings.pixabay_api_key)
    mine_budget = lambda name: name + (":own" if keys.mine(name) else "")
    orient = "portrait" if portrait else "landscape"
    pb_orient = "vertical" if portrait else "horizontal"

    async def pexels_video(q, hint):
        if not keys.pick("pexels", settings.pexels_api_key):
            return None
        async def fetch():
            if not await _within(mine_budget("pexels"), settings.pexels_hourly_budget if not keys.mine("pexels") else 190, 3600):
                return None
            async with httpx.AsyncClient(timeout=30) as c:
                r = await c.get("https://api.pexels.com/v1/videos/search", headers=px(), params={"query": q, "orientation": orient, "per_page": 15})
            return r.json().get("videos", []) if r.status_code == 200 else None
        vids = await _cached(f"pexv|{q}|{orient}", fetch)
        pick = sp.pick_pexels_video(vids or [], min_h, q, used)
        if not pick:
            return None
        v, f = pick
        dest = cache / f"pexels_{v['id']}_{f['height']}.mp4"
        async with httpx.AsyncClient(timeout=120, follow_redirects=True) as c:
            if not await _download(c, f["link"], dest):
                return None
        used.add(("pexels", v["id"]))
        return Asset(dest, "video", "pexels_video", {"source": "Pexels", "url": v.get("url", ""), "author": (v.get("user") or {}).get("name", ""), "author_url": (v.get("user") or {}).get("url", "")})

    async def pexels_photo(q, hint):
        if not keys.pick("pexels", settings.pexels_api_key):
            return None
        async def fetch():
            if not await _within(mine_budget("pexels"), settings.pexels_hourly_budget if not keys.mine("pexels") else 190, 3600):
                return None
            async with httpx.AsyncClient(timeout=30) as c:
                r = await c.get("https://api.pexels.com/v1/search", headers=px(), params={"query": q, "orientation": orient, "per_page": 15})
            return r.json().get("photos", []) if r.status_code == 200 else None
        photos = await _cached(f"pexp|{q}|{orient}", fetch)
        pick = sp.pick_pexels_photo(photos or [], q, used)
        if not pick:
            return None
        p, url = pick
        dest = cache / f"pexels_photo_{p['id']}.jpg"
        async with httpx.AsyncClient(timeout=60, follow_redirects=True) as c:
            if not await _download(c, url, dest):
                return None
        used.add(("pexels_photo", p["id"]))
        return Asset(dest, "image", "pexels_photo", {"source": "Pexels", "url": p.get("url", ""), "author": p.get("photographer", ""), "author_url": p.get("photographer_url", "")})

    async def pixabay_video(q, hint):
        if not pbk():
            return None
        async def fetch():
            if not await _within(mine_budget("pixabay"), 80, 60):    # documented limit: 100 per 60s per key
                return None
            async with httpx.AsyncClient(timeout=30) as c:
                r = await c.get("https://pixabay.com/api/videos/", params={"key": pbk(), "q": q, "per_page": 20, "safesearch": "true"})
            return r.json().get("hits", []) if r.status_code == 200 else None
        hits = await _cached(f"pbv|{q}", fetch)
        pick = sp.pick_pixabay_video(hits or [], portrait, min_h, q, used)
        if not pick:
            return None
        h, f = pick
        dest = cache / f"pixabay_{h['id']}_{f['height']}.mp4"
        async with httpx.AsyncClient(timeout=120, follow_redirects=True) as c:
            if not await _download(c, f["url"], dest):   # Pixabay forbids hotlinking: always download to our storage
                return None
        used.add(("pixabay", h["id"]))
        return Asset(dest, "video", "pixabay_video", {"source": "Pixabay", "url": h.get("pageURL", ""), "author": h.get("user", ""), "author_url": ""})

    async def pixabay_photo(q, hint):
        if not pbk():
            return None
        async def fetch():
            if not await _within(mine_budget("pixabay"), 80, 60):
                return None
            async with httpx.AsyncClient(timeout=30) as c:
                r = await c.get("https://pixabay.com/api/", params={"key": pbk(), "q": q, "image_type": "photo", "orientation": pb_orient,
                                                                    "per_page": 20, "safesearch": "true"})
            return r.json().get("hits", []) if r.status_code == 200 else None
        hits = await _cached(f"pbp|{q}|{pb_orient}", fetch)
        pick = sp.pick_pixabay_photo(hits or [], q, used)
        if not pick:
            return None
        h, url = pick
        dest = cache / f"pixabay_photo_{h['id']}.jpg"
        async with httpx.AsyncClient(timeout=60, follow_redirects=True) as c:
            if not await _download(c, url, dest):
                return None
        used.add(("pixabay_photo", h["id"]))
        return Asset(dest, "image", "pixabay_photo", {"source": "Pixabay", "url": h.get("pageURL", ""), "author": h.get("user", ""), "author_url": ""})

    async def ai_image(q, hint):
        if not (gate and keys.pick("openai", settings.openai_api_key) and await gate.take()):
            return None
        try:
            asset = await generate_image(hint, portrait, cache)
        except Exception:
            asset = None
        if asset:
            await gate.confirm()
            return asset
        await gate.give_back()
        return None

    async def ai_clip(q, hint):
        """Paid: make a still with the image model, then animate it into a short clip. If animating fails the still is used instead."""
        if not (clip_gate and keys.pick("runway", settings.runway_api_key) and keys.pick("openai", settings.openai_api_key) and await clip_gate.take()):
            return None
        try:
            img = await generate_image(hint, portrait, cache)
        except Exception:
            img = None
        if not img:
            await clip_gate.give_back()
            return None
        mp4 = await runway.animate(img.path, hint, portrait, cache)
        if mp4:
            await clip_gate.confirm()
            return Asset(mp4, "video", "ai_clip", None)
        await clip_gate.give_back()
        if gate:
            await gate.force()
        return Asset(img.path, "image", "ai_image", None)

    chain = [Source("pexels_video", pexels_video), Source("pixabay_video", pixabay_video)]
    if clip_gate:
        chain.append(Source("ai_clip", ai_clip, paid=True))
    chain += [Source("pexels_photo", pexels_photo), Source("pixabay_photo", pixabay_photo)]
    if gate:
        chain.append(Source("ai_image", ai_image, paid=True))
    return chain


NO_TEXT = " Photorealistic cinematic still frame, natural lighting, no text, no captions, no logos, no watermarks, no recognisable real people."


async def generate_image(prompt: str, portrait: bool, cache: Path, size: str | None = None) -> Asset | None:
    """OpenAI Images API. Returns None on policy refusal or failure so the caller can fall back. Never raises for provider errors."""
    size = size or ("1024x1536" if portrait else "1536x1024")
    full = (prompt.strip() + NO_TEXT)[:3800]
    dest = cache / f"ai_{hashlib.sha1((full + size + settings.openai_image_model).encode()).hexdigest()[:20]}.png"
    if dest.exists():
        return Asset(dest, "image", "ai_image", None)
    body = {"model": settings.openai_image_model, "prompt": full, "size": size, "quality": settings.openai_image_quality, "n": 1}
    okey = keys.pick("openai", settings.openai_api_key)
    async with httpx.AsyncClient(timeout=180) as c:
        for attempt in range(3):
            r = await c.post("https://api.openai.com/v1/images/generations", headers={"Authorization": f"Bearer {okey}"}, json=body)
            if r.status_code == 200:
                b64 = (r.json().get("data") or [{}])[0].get("b64_json")
                if not b64:
                    return None
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(base64.b64decode(b64))
                return Asset(dest, "image", "ai_image", None)
            if r.status_code in (429, 500, 502, 503):
                await asyncio.sleep(2 ** attempt)
                continue
            log.warning("image generation refused/failed: %s %s", r.status_code, r.text[:200])
            return None   # policy refusal (400), bad key (401), etc.: do not retry, do not bill
    return None
