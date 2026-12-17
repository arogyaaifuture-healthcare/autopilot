"""Instagram rules + the Reels publishing protocol (no network imports, so the protocol is unit-tested with a fake server)."""
import asyncio
import re
import statistics
from datetime import datetime, timezone
from typing import Awaitable, Callable


class IGError(Exception):
    pass


def clean_caption(text: str | None, max_len: int = 2200, max_tags: int = 30) -> str:
    t = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", "", text or "").strip()
    seen = 0

    def keep(m):
        nonlocal seen
        seen += 1
        return m.group(0) if seen <= max_tags else ""
    t = re.sub(r"#\w+", keep, t, flags=re.UNICODE)
    return re.sub(r"[ \t]+\n", "\n", t)[:max_len].rstrip()


def default_caption(seo: dict | None, title: str) -> str:
    if not seo:
        return title
    tags = " ".join(seo.get("hashtags") or [])
    return clean_caption(f"{seo.get('titles', [{}])[0].get('text', title)}\n\n{tags}".strip())


def ig_metrics(media: list[dict], now: datetime | None = None) -> dict:
    """media: [{id, caption, media_product_type, like_count, comments_count, timestamp(iso)}] -> same shape the Studio already shows."""
    now = now or datetime.now(timezone.utc)
    rows = []
    for m in media:
        try:
            ts = datetime.fromisoformat(m["timestamp"].replace("Z", "+00:00").replace("+0000", "+00:00"))
        except (KeyError, ValueError):
            continue
        eng = int(m.get("like_count") or 0) + int(m.get("comments_count") or 0)
        days = max((now - ts).days, 1)
        title = (m.get("caption") or "").strip().splitlines()[0][:120] if (m.get("caption") or "").strip() else "(no caption)"
        rows.append({"id": m["id"], "title": title, "views": eng, "views_per_day": round(eng / days, 2), "age_days": days,
                     "like_rate": round(int(m.get("like_count") or 0) / eng, 4) if eng else 0, "seconds": 0,
                     "reel": m.get("media_product_type") == "REELS"})
    if not rows:
        return {"video_count": 0}
    weeks = max(max(r["age_days"] for r in rows) / 7, 1)
    mature = [r for r in rows if r["age_days"] >= 2] or rows
    top = sorted(mature, key=lambda r: r["views_per_day"], reverse=True)[:8]
    return {"video_count": len(rows), "uploads_per_week": round(len(rows) / weeks, 2), "median_views": int(statistics.median(r["views"] for r in rows)),
            "median_minutes": 0, "shorts_ratio": round(sum(1 for r in rows if r["reel"]) / len(rows), 2), "top_category": None,
            "top_videos": [{k: r[k] for k in ("id", "title", "views", "views_per_day", "like_rate", "seconds")} for r in top]}


def api_message(status: int, body: dict | None) -> str:
    err = (body or {}).get("error") or {}
    msg = str(err.get("error_user_msg") or err.get("message") or "")[:200]
    if status in (401, 403) or err.get("code") in (190, 10, 200):
        return "Instagram access expired or is missing permission. Reconnect Instagram in Account settings."
    return f"Instagram said: {msg}" if msg else f"Instagram error {status}"


async def publish_reel(call: Callable[[str, str, dict], Awaitable[tuple[int, dict]]], ig_id: str, video_url: str, caption: str,
                       share_to_feed: bool = True, poll_every: float = 5.0, timeout: float = 900.0, sleep=asyncio.sleep) -> dict:
    """call(method, path, params) -> (status, json). Create container -> wait until FINISHED -> publish -> read permalink."""
    st, j = await call("POST", f"/{ig_id}/media", {"media_type": "REELS", "video_url": video_url, "caption": caption,
                                                    "share_to_feed": "true" if share_to_feed else "false"})
    if st != 200 or "id" not in j:
        raise IGError(api_message(st, j))
    container, waited = j["id"], 0.0
    while True:
        st, j = await call("GET", f"/{container}", {"fields": "status_code,status"})
        if st != 200:
            raise IGError(api_message(st, j))
        code = j.get("status_code")
        if code == "FINISHED":
            break
        if code in ("ERROR", "EXPIRED"):
            raise IGError(f"Instagram could not process the video ({j.get('status') or code}). Make sure it is a vertical 9:16 MP4.")
        waited += poll_every
        if waited > timeout:
            raise IGError("Instagram took too long to process the video. Please try again.")
        await sleep(poll_every)
    st, j = await call("POST", f"/{ig_id}/media_publish", {"creation_id": container})
    if st != 200 or "id" not in j:
        raise IGError(api_message(st, j))
    media_id = j["id"]
    st, j = await call("GET", f"/{media_id}", {"fields": "permalink"})
    return {"id": media_id, "permalink": (j or {}).get("permalink") if st == 200 else None}
