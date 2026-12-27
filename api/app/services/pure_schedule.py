"""Autopilot scheduling and plan rules (pure). Local times are interpreted in the plan's own timezone."""
import re
from datetime import datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

LANGS = {"en", "hi", "bn", "pa", "ta", "te", "mr", "gu", "kn", "ml"}
HHMM = re.compile(r"^([01]\d|2[0-3]):([0-5]\d)$")
MISSED_AFTER = timedelta(hours=6)   # if the server was down this long, skip the run instead of posting at a strange hour


def _tz(name: str) -> ZoneInfo:
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError):
        raise ValueError("Unknown timezone")


def _t(s: str) -> time:
    m = HHMM.match(s or "")
    if not m:
        raise ValueError("Times must look like 07:00")
    return time(int(m.group(1)), int(m.group(2)))


def next_run(tz: str, start_time: str, days: list[int], after: datetime) -> datetime:
    """First local `start_time` strictly after `after` on one of `days` (Monday=0). Returns UTC."""
    z, t = _tz(tz), _t(start_time)
    if not days:
        raise ValueError("Pick at least one day")
    local = after.astimezone(z)
    for add in range(0, 9):
        d = (local + timedelta(days=add)).date()
        if d.weekday() not in days:
            continue
        cand = datetime.combine(d, t, tzinfo=z)
        if cand.astimezone(timezone.utc) > after:
            return cand.astimezone(timezone.utc)
    raise ValueError("No upcoming run found")


def pieces(cfg: dict) -> list[dict]:
    """The videos one run makes. Shorts are kept at 3 minutes or less."""
    content = cfg.get("content") or ("shorts" if cfg.get("format") == "portrait" else "long")
    long = {"kind": "long", "format": "landscape", "minutes": cfg["minutes"]}
    if content == "long":
        return [long]
    if content == "shorts":
        return [{"kind": "short", "format": "portrait", "minutes": min(cfg["minutes"], 3)}]
    return [long, {"kind": "short", "format": "portrait", "minutes": 1}]


def publish_moment(tz: str, start_time: str, publish_time: str | None, scheduled_for: datetime) -> datetime | None:
    """When the video should go live: the next occurrence of publish_time after the run's local start."""
    if not publish_time:
        return None
    z = _tz(tz)
    start_local = scheduled_for.astimezone(z)
    d = start_local.date()
    cand = datetime.combine(d, _t(publish_time), tzinfo=z)
    if cand <= start_local:
        cand += timedelta(days=1)
    return cand.astimezone(timezone.utc)


def is_missed(scheduled_for: datetime, now: datetime) -> bool:
    return now - scheduled_for > MISSED_AFTER


def pick_topic(topics: list[dict], strategy: str = "top_score") -> dict | None:
    """topics: [{id, status, virality_score, created}] -> best unused proposed topic."""
    pool = [t for t in topics if t.get("status") == "proposed"]
    if not pool:
        return None
    if strategy == "newest":
        return max(pool, key=lambda t: t.get("created") or "")
    return max(pool, key=lambda t: (float(t.get("virality_score") or 0), t.get("created") or ""))


def validate_plan(p: dict) -> dict:
    """Returns the cleaned plan fields. Raises ValueError with a message safe to show."""
    _tz(p.get("tz", "Asia/Kolkata")); _t(p.get("start_time", "07:00"))
    if p.get("publish_time"):
        _t(p["publish_time"])
    days = sorted({int(d) for d in p.get("days", [])})
    if not days or any(d < 0 or d > 6 for d in days):
        raise ValueError("Pick at least one day")
    c = p.get("config") or {}
    lang, minutes = c.get("language", "en"), int(c.get("minutes", 8))
    if lang not in LANGS:
        raise ValueError("Unsupported language")
    if not 1 <= minutes <= 30:
        raise ValueError("Video length must be 1 to 30 minutes")
    content = c.get("content") or ("shorts" if c.get("format") == "portrait" else "long")
    if content not in ("long", "shorts", "both"):
        raise ValueError("Choose long video, Shorts or both")
    fmt, res = "portrait" if content == "shorts" else "landscape", int(c.get("resolution", 1080))
    if res not in (720, 1080):
        raise ValueError("Choose landscape or portrait, and 720 or 1080")
    targets = [t for t in c.get("targets", ["youtube"]) if t in ("youtube", "instagram")]
    if not targets:
        raise ValueError("Choose where to publish")
    if "instagram" in targets and content == "long":
        raise ValueError("Instagram Reels need Shorts (9:16). Choose Shorts or Both.")
    privacy = c.get("privacy", "public")
    if privacy not in ("private", "unlisted", "public"):
        raise ValueError("Privacy must be private, unlisted or public")
    budget = int(c.get("max_credits_per_run", 100))
    if budget < 1:
        raise ValueError("Set a credit budget for each run")
    mood, style = c.get("music_mood", "calm"), c.get("style", "cinematic")
    if mood not in ("off", "calm", "uplift", "dark", "library") or style not in ("cinematic", "clean"):
        raise ValueError("Unknown music or style option")
    vp = c.get("voice_provider", "auto")
    if vp not in ("auto", "elevenlabs", "sarvam", "google"):
        raise ValueError("Unknown voice provider")
    strategy = c.get("topic_strategy", "top_score")
    if strategy not in ("top_score", "newest"):
        raise ValueError("Unknown topic strategy")
    return {"name": str(p.get("name") or "My channel")[:100], "tz": p.get("tz", "Asia/Kolkata"), "start_time": p.get("start_time", "07:00"),
            "publish_time": p.get("publish_time") or None, "days": days,
            "config": {"language": lang, "minutes": minutes, "content": content, "approval": bool(c.get("approval", False)),
                       "channel_id": str(c.get("channel_id") or "")[:64], "format": fmt, "resolution": res, "targets": targets, "privacy": privacy,
                       "max_credits_per_run": budget, "music_mood": mood, "style": style, "voice_provider": vp,
                       "voice_id": str(c.get("voice_id") or "")[:64], "mode": c.get("mode", "balanced") if c.get("mode") in ("free", "balanced", "best") else "balanced",
                       "ai_fallback": bool(c.get("ai_fallback", False)), "ai_clips": max(0, min(int(c.get("ai_clips", 0)), 40)),
                       "topic_strategy": strategy, "notify_email": bool(c.get("notify_email", True)), "platform": c.get("platform") or None}}
