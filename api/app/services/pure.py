"""Pure logic (no network, no DB) so it is unit-testable."""
import json
import math
import re
import statistics
from datetime import datetime, timezone

WPM = {"en": 150, "hi": 140, "bn": 130, "pa": 130, "ta": 120, "te": 125, "mr": 130, "gu": 130, "kn": 125, "ml": 115}
LANG_NAMES = {"en": "English", "hi": "Hindi (Devanagari script)", "bn": "Bengali (Bengali script)", "pa": "Punjabi (Gurmukhi script)",
              "ta": "Tamil", "te": "Telugu", "mr": "Marathi (Devanagari)", "gu": "Gujarati", "kn": "Kannada", "ml": "Malayalam"}


def extract_json(text: str):
    """LLMs sometimes wrap JSON in fences or prose. Find the first valid object/array."""
    t = re.sub(r"^```(?:json)?|```$", "", text.strip(), flags=re.M).strip()
    for opener, closer in (("{", "}"), ("[", "]")):
        i, j = t.find(opener), t.rfind(closer)
        if i != -1 and j > i:
            try:
                return json.loads(t[i:j + 1])
            except json.JSONDecodeError:
                continue
    raise ValueError("Model did not return valid JSON")


def clean(text: str | None, limit: int = 300) -> str:
    """Channel text is untrusted user content. Strip control chars and cap length before it goes in a prompt."""
    return re.sub(r"[\x00-\x1f\x7f]+", " ", text or "").strip()[:limit]


def iso_duration_seconds(d: str) -> int:
    m = re.fullmatch(r"P(?:(\d+)D)?T?(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?", d or "")
    if not m:
        return 0
    dd, h, mi, s = (int(x or 0) for x in m.groups())
    return dd * 86400 + h * 3600 + mi * 60 + s


def channel_metrics(videos: list[dict], now: datetime | None = None) -> dict:
    """videos: [{id,title,published(iso),views,likes,comments,seconds,category}]"""
    now = now or datetime.now(timezone.utc)
    rows = []
    for v in videos:
        pub = datetime.fromisoformat(v["published"].replace("Z", "+00:00"))
        days = max((now - pub).days, 1)
        rows.append({**v, "age_days": days, "views_per_day": round(v["views"] / days, 2),
                     "like_rate": round(v["likes"] / v["views"], 4) if v["views"] else 0})
    if not rows:
        return {"video_count": 0}
    span_weeks = max((max(r["age_days"] for r in rows)) / 7, 1)
    secs = [r["seconds"] for r in rows if r["seconds"]]
    cats = [r["category"] for r in rows if r.get("category")]
    # performance ranking: only videos older than 3 days, so brand-new uploads don't look like flops
    mature = [r for r in rows if r["age_days"] >= 3] or rows
    top = sorted(mature, key=lambda r: r["views_per_day"], reverse=True)[:8]
    return {
        "video_count": len(rows),
        "uploads_per_week": round(len(rows) / span_weeks, 2),
        "median_views": int(statistics.median(r["views"] for r in rows)),
        "median_minutes": round(statistics.median(secs) / 60, 1) if secs else 0,
        "shorts_ratio": round(sum(1 for s in secs if s <= 60) / len(secs), 2) if secs else 0,
        "top_category": max(set(cats), key=cats.count) if cats else None,
        "top_videos": [{k: r[k] for k in ("id", "title", "views", "views_per_day", "like_rate", "seconds")} for r in top],
    }


def pick_region(countries: list[dict] | None, default: str = "IN") -> str:
    return countries[0]["country"] if countries else default


def plan_sections(minutes: int, lang: str, n: int | None = None) -> list[dict]:
    """Split a long video into ~2 minute sections so each LLM call stays small and reliable."""
    n = n or max(1, math.ceil(minutes / 2))
    base = minutes / n
    wpm = WPM.get(lang, 130)
    return [{"index": i + 1, "minutes": round(base, 2), "target_words": int(base * wpm)} for i in range(n)]


def est_seconds(words: int, lang: str) -> int:
    return round(words / WPM.get(lang, 130) * 60)
