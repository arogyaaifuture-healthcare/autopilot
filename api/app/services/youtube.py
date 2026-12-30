from datetime import datetime, timedelta, timezone

from zoneinfo import ZoneInfo

import httpx

from ..config import settings
from ..models import OAuthAccount
from ..security import decrypt, encrypt
from .pure import clean, iso_duration_seconds

API = "https://www.googleapis.com/youtube/v3"
ANALYTICS = "https://youtubeanalytics.googleapis.com/v2/reports"


class YouTubeError(Exception):
    pass


async def access_token(db, acct: OAuthAccount) -> str:
    if acct.expires_at and acct.expires_at > datetime.now(timezone.utc) + timedelta(seconds=60):
        return decrypt(acct.access_token_enc)
    refresh = decrypt(acct.refresh_token_enc)
    if not refresh:
        raise YouTubeError("YouTube connection expired. Please reconnect YouTube.")
    async with httpx.AsyncClient(timeout=15) as c:
        r = await c.post("https://oauth2.googleapis.com/token", data={
            "client_id": settings.google_client_id, "client_secret": settings.google_client_secret,
            "refresh_token": refresh, "grant_type": "refresh_token"})
    if r.status_code != 200:
        raise YouTubeError("YouTube connection expired. Please reconnect YouTube.")
    j = r.json()
    acct.access_token_enc = encrypt(j["access_token"])
    acct.expires_at = datetime.now(timezone.utc) + timedelta(seconds=j.get("expires_in", 3600))
    await db.commit()
    return j["access_token"]


async def _get(c: httpx.AsyncClient, url: str, token: str, params: dict):
    r = await c.get(url, params=params, headers={"Authorization": f"Bearer {token}"})
    return r


async def my_channel(token: str) -> tuple[str, str]:
    """(channel id, title) for this token, or ("", "") when it can't be read. Sign-in must not fail because of this."""
    try:
        async with httpx.AsyncClient(timeout=15) as c:
            r = await _get(c, f"{API}/channels", token, {"part": "snippet", "mine": "true"})
        item = r.json()["items"][0]
        return item["id"], clean(item["snippet"]["title"], 200)
    except (httpx.HTTPError, KeyError, IndexError, ValueError):
        return "", ""


async def fetch_channel(token: str, max_videos: int = 100) -> dict:
    async with httpx.AsyncClient(timeout=30) as c:
        r = await _get(c, f"{API}/channels", token, {"part": "snippet,statistics,contentDetails", "mine": "true"})
        if r.status_code == 401:
            raise YouTubeError("YouTube authorization expired. Disconnect and reconnect YouTube.")
        if r.status_code == 403:
            detail = r.json().get("error", {})
            reason = next((e.get("reason") for e in detail.get("errors", []) if e.get("reason")), None)
            message = detail.get("message")
            if reason == "accessNotConfigured":
                raise YouTubeError("YouTube Data API v3 is not enabled for this Google Cloud project.")
            if reason in ("youtubeSignupRequired", "forbidden", "insufficientPermissions"):
                raise YouTubeError("This Google account cannot access a YouTube channel. Create or connect a YouTube channel, then reconnect.")
            if reason:
                raise YouTubeError(f"YouTube API denied access ({reason}).")
            raise YouTubeError(message or "YouTube access was denied. Check API access for this Google account.")
        if r.status_code != 200:
            raise YouTubeError("YouTube channel lookup failed. Please try reconnecting YouTube.")
        if not r.json().get("items"):
            raise YouTubeError("No YouTube channel found on this Google account.")
        ch = r.json()["items"][0]
        uploads = ch["contentDetails"]["relatedPlaylists"]["uploads"]
        ids, page = [], None
        while len(ids) < max_videos:
            p = {"part": "contentDetails", "playlistId": uploads, "maxResults": 50}
            if page:
                p["pageToken"] = page
            pr = (await _get(c, f"{API}/playlistItems", token, p)).json()
            ids += [i["contentDetails"]["videoId"] for i in pr.get("items", [])]
            page = pr.get("nextPageToken")
            if not page:
                break
        videos = []
        for i in range(0, len(ids[:max_videos]), 50):
            vr = (await _get(c, f"{API}/videos", token, {"part": "snippet,statistics,contentDetails", "id": ",".join(ids[i:i + 50])})).json()
            for v in vr.get("items", []):
                st = v.get("statistics", {})
                videos.append({"id": v["id"], "title": clean(v["snippet"]["title"], 150), "published": v["snippet"]["publishedAt"],
                               "views": int(st.get("viewCount", 0)), "likes": int(st.get("likeCount", 0)),
                               "comments": int(st.get("commentCount", 0)), "seconds": iso_duration_seconds(v["contentDetails"]["duration"]),
                               "category": v["snippet"].get("categoryId")})
        return {"channel": {"id": ch["id"], "title": clean(ch["snippet"]["title"], 100), "description": clean(ch["snippet"].get("description"), 500),
                            "subscribers": int(ch["statistics"].get("subscriberCount", 0)), "country": ch["snippet"].get("country")},
                "videos": videos}


async def fetch_audience(token: str) -> dict | None:
    """Needs yt-analytics.readonly. Returns None (not an error) if unavailable, e.g. too little data or scope not granted."""
    end = datetime.now(timezone.utc).date() - timedelta(days=2)
    start = end - timedelta(days=90)
    base = {"ids": "channel==MINE", "startDate": str(start), "endDate": str(end)}
    out = {}
    async with httpx.AsyncClient(timeout=30) as c:
        a = await _get(c, ANALYTICS, token, {**base, "dimensions": "ageGroup,gender", "metrics": "viewerPercentage"})
        b = await _get(c, ANALYTICS, token, {**base, "dimensions": "country", "metrics": "views", "sort": "-views", "maxResults": 5})
    if a.status_code != 200 and b.status_code != 200:
        return None
    if a.status_code == 200:
        out["age_gender"] = [{"age": r[0].replace("age", ""), "gender": r[1], "pct": round(r[2], 1)} for r in a.json().get("rows", [])]
    if b.status_code == 200:
        out["countries"] = [{"country": r[0], "views": r[1]} for r in b.json().get("rows", [])]
    return out or None


async def most_popular(token: str, region: str, category: str | None, n: int = 20) -> list[dict]:
    params = {"part": "snippet,statistics", "chart": "mostPopular", "regionCode": region, "maxResults": n}
    if category:
        params["videoCategoryId"] = category
    async with httpx.AsyncClient(timeout=20) as c:
        r = await _get(c, f"{API}/videos", token, params)
        if r.status_code != 200 and category:  # some categories have no chart in some regions
            params.pop("videoCategoryId")
            r = await _get(c, f"{API}/videos", token, params)
    if r.status_code != 200:
        return []
    return [{"title": clean(v["snippet"]["title"], 120), "channel": clean(v["snippet"]["channelTitle"], 60),
             "views": int(v.get("statistics", {}).get("viewCount", 0)), "published": v["snippet"]["publishedAt"]} for v in r.json().get("items", [])]


def quota_day() -> str:
    return datetime.now(ZoneInfo("America/Los_Angeles")).date().isoformat()      # YouTube resets quota on Pacific time


async def _json(c: httpx.AsyncClient, url: str, token: str, params: dict) -> dict:
    r = await _get(c, url, token, params)
    if r.status_code != 200:
        raise YouTubeError(f"YouTube would not answer (error {r.status_code}).")
    return r.json()


async def recent_uploads(token: str, days: int) -> list[dict]:
    """The signed-in channel's uploads from the last `days` days, newest first, with their current text."""
    since = datetime.now(timezone.utc) - timedelta(days=days)
    async with httpx.AsyncClient(timeout=30) as c:
        ch = await _json(c, f"{API}/channels", token, {"part": "contentDetails", "mine": "true"})
        if not ch.get("items"):
            return []
        items = await _json(c, f"{API}/playlistItems", token, {"part": "contentDetails", "maxResults": 25,
                            "playlistId": ch["items"][0]["contentDetails"]["relatedPlaylists"]["uploads"]})
        ids = [i["contentDetails"]["videoId"] for i in items.get("items", [])]
        if not ids:
            return []
        rows = await _json(c, f"{API}/videos", token, {"part": "snippet", "id": ",".join(ids)})
    out = [{"id": v["id"], **v["snippet"]} for v in rows.get("items", [])
           if datetime.fromisoformat(v["snippet"]["publishedAt"].replace("Z", "+00:00")) >= since]
    return sorted(out, key=lambda v: v["publishedAt"], reverse=True)


async def video_snippet(token: str, video_id: str) -> dict | None:
    async with httpx.AsyncClient(timeout=30) as c:
        rows = await _json(c, f"{API}/videos", token, {"part": "snippet", "id": video_id})
    return rows["items"][0]["snippet"] if rows.get("items") else None


async def update_snippet(token: str, video_id: str, snippet: dict) -> None:
    """videos.update replaces the whole snippet, so every writable field has to be sent back."""
    keep = ("title", "description", "tags", "categoryId", "defaultLanguage", "defaultAudioLanguage")
    async with httpx.AsyncClient(timeout=30) as c:
        r = await c.put(f"{API}/videos", params={"part": "snippet"}, headers={"Authorization": f"Bearer {token}"},
                        json={"id": video_id, "snippet": {k: snippet[k] for k in keep if k in snippet}})
    if r.status_code != 200:
        raise YouTubeError(f"YouTube refused the change (error {r.status_code}).")


async def retention_curve(token: str, video_id: str) -> list[tuple[float, float]]:
    """(% of the video, % still watching). Empty when Analytics has nothing for it."""
    end = datetime.now(timezone.utc).date()
    try:
        async with httpx.AsyncClient(timeout=30) as c:
            r = await _get(c, ANALYTICS, token, {"ids": "channel==MINE", "startDate": str(end - timedelta(days=365)), "endDate": str(end),
                                                 "dimensions": "elapsedVideoTimeRatio", "metrics": "audienceWatchRatio", "filters": f"video=={video_id}"})
        return [(float(x) * 100, float(y) * 100) for x, y in r.json().get("rows", [])] if r.status_code == 200 else []
    except (httpx.HTTPError, ValueError, TypeError):
        return []


async def public_uploads(token: str, handles: list[str]) -> tuple[list[dict], list[str]]:
    """Recent public uploads of other channels -> (videos, handles not found)."""
    videos, missing = [], []
    async with httpx.AsyncClient(timeout=30) as c:
        for h in handles:
            ch = await _json(c, f"{API}/channels", token, {"part": "snippet,contentDetails", "forHandle": h})
            if not ch.get("items"):
                missing.append(h)
                continue
            name = clean(ch["items"][0]["snippet"]["title"], 80)
            items = await _json(c, f"{API}/playlistItems", token, {"part": "contentDetails", "maxResults": 30,
                                "playlistId": ch["items"][0]["contentDetails"]["relatedPlaylists"]["uploads"]})
            ids = [i["contentDetails"]["videoId"] for i in items.get("items", [])]
            if ids:
                rows = await _json(c, f"{API}/videos", token, {"part": "snippet,statistics", "id": ",".join(ids)})
                videos += [{"channel": name, "title": clean(v["snippet"]["title"], 150), "views": int(v.get("statistics", {}).get("viewCount", 0)),
                            "url": f"https://www.youtube.com/watch?v={v['id']}"} for v in rows.get("items", [])]
    return videos, missing
