"""YouTube upload via the resumable protocol. Only runs after the user explicitly presses Publish."""
from datetime import datetime, timezone
from pathlib import Path

import httpx

from ..config import settings
from ..models import Video
from .pure_upload import UploadError, resumable_send, validate_upload, friendly_error
from .channels import google_account
from .youtube import YouTubeError, access_token

UPLOAD_URL = "https://www.googleapis.com/upload/youtube/v3/videos"
THUMB_URL = "https://www.googleapis.com/upload/youtube/v3/thumbnails/set"
async def upload_video(db, job) -> dict:
    p = validate_upload(job.payload)
    v = await db.get(Video, job.payload["video_id"])
    if not v or v.user_id != job.user_id:
        raise ValueError("Video not found.")
    acct = await google_account(db, job.user_id, (v.meta or {}).get("channel_id"))   # only ever the channel it was made for
    if not acct:
        raise YouTubeError("The YouTube channel for this video is not connected. Connect it again in Account.")
    if "youtube.upload" not in (acct.scopes or ""):
        raise YouTubeError("Allow uploads first (Studio > Publish > Allow uploads).")
    path = Path(settings.media_dir) / v.rel_dir / "final.mp4"
    if not path.is_file():
        raise ValueError("The video file is missing on the server.")
    total = path.stat().st_size
    token = await access_token(db, acct)
    status = {"privacyStatus": p["privacy"], "selfDeclaredMadeForKids": p["made_for_kids"], "containsSyntheticMedia": p["synthetic"]}
    if p["publish_at"]:
        status["publishAt"] = p["publish_at"]
    meta = {"snippet": {"title": p["title"], "description": p["description"], "categoryId": p["category_id"], "defaultLanguage": v.language,
                        "defaultAudioLanguage": v.language, **({"tags": p["tags"]} if p["tags"] else {})}, "status": status}
    async with httpx.AsyncClient(timeout=httpx.Timeout(120, connect=20)) as c:
        init = await c.post(UPLOAD_URL, params={"uploadType": "resumable", "part": "snippet,status"}, json=meta,
                            headers={"Authorization": f"Bearer {token}", "X-Upload-Content-Length": str(total), "X-Upload-Content-Type": "video/mp4"})
        if init.status_code != 200 or not init.headers.get("location"):
            raise YouTubeError(friendly_error(init.status_code, init.text))
        session = init.headers["location"]

        async def put(data: bytes, content_range: str):
            try:
                return await c.put(session, content=data, headers={"Content-Range": content_range, "Content-Type": "video/mp4"})
            except httpx.HTTPError as ex:
                raise ConnectionError(str(ex))

        async def on_progress(pct: int):
            if pct > job.progress:
                job.progress = pct
                await db.commit()

        try:
            result = await resumable_send(put, path, total, on_progress)
        except UploadError as ex:
            raise YouTubeError(str(ex))
        yt_id = result["id"]
        thumb_note = "none"
        if p.get("thumbnail") and str(p["thumbnail"]) in (v.thumbnails or []):
            tp = Path(settings.media_dir) / v.rel_dir / str(p["thumbnail"])
            if tp.is_file():
                tr = await c.post(THUMB_URL, params={"videoId": yt_id}, content=tp.read_bytes(),
                                  headers={"Authorization": f"Bearer {token}", "Content-Type": "image/jpeg"})
                thumb_note = "set" if tr.status_code == 200 else "not set (YouTube may require a verified channel for custom thumbnails)"
    info = {"id": yt_id, "url": f"https://youtu.be/{yt_id}", "privacy": p["privacy"], "publish_at": p["publish_at"], "thumbnail": thumb_note,
            "uploaded_at": datetime.now(timezone.utc).isoformat()}
    v.youtube = info
    job.progress = 100
    await db.commit()
    return info
