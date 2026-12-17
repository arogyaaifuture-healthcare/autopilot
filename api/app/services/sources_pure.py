"""Choosing a file from provider JSON (shapes follow Pexels / Pixabay docs). Pure and unit-tested."""
import hashlib


def _vary(pool: list, seed: str):
    return pool[int(hashlib.md5(seed.encode()).hexdigest(), 16) % min(len(pool), 5)]


def pick_pexels_video(videos: list[dict], min_h: int, seed: str, used: set) -> tuple[dict, dict] | None:
    ok = [v for v in videos if ("pexels", v["id"]) not in used]
    pool = [v for v in ok if 4 <= v.get("duration", 0) <= 90] or ok
    if not pool:
        return None
    v = _vary(pool, seed)
    files = [f for f in v.get("video_files", []) if f.get("file_type") == "video/mp4" and f.get("link")]
    if not files:
        return None
    big = sorted([f for f in files if f.get("height", 0) >= min_h], key=lambda f: f["height"])
    return v, (big[0] if big else max(files, key=lambda f: f.get("height", 0)))


def pick_pixabay_video(hits: list[dict], portrait: bool, min_h: int, seed: str, used: set) -> tuple[dict, dict] | None:
    def shape_ok(h):
        m = (h.get("videos") or {}).get("medium") or (h.get("videos") or {}).get("large") or {}
        return bool(m) and ((m.get("height", 0) >= m.get("width", 0)) == portrait)
    ok = [h for h in hits if ("pixabay", h["id"]) not in used and shape_ok(h)]
    pool = [h for h in ok if 4 <= h.get("duration", 0) <= 90] or ok
    if not pool:
        return None
    h = _vary(pool, seed)
    files = [f for f in (h.get("videos") or {}).values() if f.get("url")]
    if not files:
        return None
    big = sorted([f for f in files if f.get("height", 0) >= min_h], key=lambda f: f["height"])
    return h, (big[0] if big else max(files, key=lambda f: f.get("height", 0)))


def pick_pexels_photo(photos: list[dict], seed: str, used: set) -> tuple[dict, str] | None:
    pool = [p for p in photos if ("pexels_photo", p["id"]) not in used and (p.get("src") or {}).get("large2x")]
    return (lambda p: (p, p["src"]["large2x"]))(_vary(pool, seed)) if pool else None


def pick_pixabay_photo(hits: list[dict], seed: str, used: set) -> tuple[dict, str] | None:
    pool = [h for h in hits if ("pixabay_photo", h["id"]) not in used and h.get("largeImageURL")]
    return (lambda h: (h, h["largeImageURL"]))(_vary(pool, seed)) if pool else None
