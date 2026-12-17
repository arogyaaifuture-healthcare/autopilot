"""Upload rules + the resumable-upload loop, with no network imports so the tricky protocol logic is unit-tested."""
import asyncio
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Awaitable, Callable

from . import pure_seo as S

CHUNK = 32 * 262144          # 8 MiB; Google requires multiples of 256 KiB
PRIVACY = ("private", "unlisted", "public")


def validate_upload(p: dict, now: datetime | None = None) -> dict:
    """Clean + check user-confirmed metadata. Raises ValueError with a message safe to show."""
    now = now or datetime.now(timezone.utc)
    title = S.clean_title(p.get("title"))
    if not title:
        raise ValueError("Add a title.")
    desc = S.clean_text_keep_newlines(p.get("description"))
    if len(desc.encode("utf-8")) > 5000:
        raise ValueError("The description is too long (YouTube allows 5000 bytes).")
    privacy = p.get("privacy", "private")
    if privacy not in PRIVACY:
        raise ValueError("Privacy must be private, unlisted or public.")
    publish_at = None
    if p.get("publish_at"):
        try:
            dt = datetime.fromisoformat(str(p["publish_at"]).replace("Z", "+00:00"))
        except ValueError:
            raise ValueError("The schedule time is not valid.")
        if dt.tzinfo is None:
            raise ValueError("The schedule time needs a timezone.")
        if dt < now + timedelta(minutes=15):
            raise ValueError("Schedule at least 15 minutes from now.")
        publish_at, privacy = dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z"), "private"   # YouTube publishes scheduled videos from private
    cat = str(p.get("category_id") or "22")
    if not cat.isdigit():
        raise ValueError("Invalid category.")
    return {"title": title, "description": desc, "tags": S.clean_tags(p.get("tags")), "privacy": privacy, "publish_at": publish_at,
            "category_id": cat, "synthetic": bool(p.get("synthetic", True)), "made_for_kids": bool(p.get("made_for_kids", False)),
            "thumbnail": p.get("thumbnail")}


def next_offset(range_header: str | None) -> int:
    """After a 308: 'bytes=0-1048575' means the server has bytes 0..1048575, so we resume at 1048576. No header = nothing received."""
    m = re.fullmatch(r"bytes=0-(\d+)", (range_header or "").strip())
    return int(m.group(1)) + 1 if m else 0


def friendly_error(status: int, body: str) -> str:
    b = body.lower()
    if "quotaexceeded" in b or "uploadlimitexceeded" in b or "dailylimit" in b:
        return "YouTube's daily upload limit was reached. Try again tomorrow."
    if status == 401:
        return "YouTube access expired. Reconnect YouTube in Account settings."
    if status == 403:
        return "YouTube refused the upload. Make sure uploads are allowed and your channel is in good standing."
    if status == 400:
        return "YouTube rejected the video details. Check the title, description and tags."
    return f"YouTube error {status}. Please try again."


class UploadError(Exception):
    pass


async def resumable_send(put: Callable[[bytes, str], Awaitable], path: Path, total: int, on_progress: Callable[[int], Awaitable],
                         chunk: int = CHUNK, sleep=asyncio.sleep) -> dict:
    """put(data, content_range) -> response(status_code, headers, json(), text). It raises ConnectionError on network failure.
    Handles partial acknowledgements (308), transient failures (ask the server what it has, resume) and hard errors."""
    offset, fails = 0, 0
    with open(path, "rb") as fh:
        while True:
            fh.seek(offset)
            data = fh.read(chunk)
            if not data:
                raise UploadError("Upload ended unexpectedly. Please try again.")
            try:
                r = await put(data, f"bytes {offset}-{offset + len(data) - 1}/{total}")
            except ConnectionError:
                r = None
            if r is not None and r.status_code in (200, 201):
                return r.json()
            if r is not None and r.status_code == 308:
                offset, fails = next_offset(r.headers.get("range")), 0
                await on_progress(int(offset / total * 95))
                continue
            if r is None or r.status_code >= 500:
                fails += 1
                if fails > 6:
                    raise UploadError("The connection to YouTube kept failing. Please try again.")
                await sleep(min(2 ** fails, 30))
                try:   # ask how much the server really has, then continue from there
                    q = await put(b"", f"bytes */{total}")
                except ConnectionError:
                    continue
                if q.status_code == 308:
                    offset = next_offset(q.headers.get("range"))
                elif q.status_code in (200, 201):
                    return q.json()
                continue
            raise UploadError(friendly_error(r.status_code, r.text))
