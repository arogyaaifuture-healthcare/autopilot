"""Footage fallback chain. Pure orchestration (no network imports) so the ordering and cost rules are testable.
Order: free stock video > free stock photo (animated) > AI image (ONLY if the user allowed it) > generated background."""
import asyncio
import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Awaitable, Callable

from .pure_media import search_query

log = logging.getLogger("visuals")


@dataclass
class Asset:
    path: Path
    kind: str                      # "video" | "image"
    source: str                    # pexels_video, pixabay_photo, ai_image, ...
    attribution: dict | None = None


@dataclass
class Source:
    name: str
    fetch: Callable[[str, str], Awaitable["Asset | None"]]   # (search_query, full_visual_hint) -> Asset | None
    paid: bool = False


class AIGate:
    """Caps how many AI images one video may generate, so spending can never exceed what the user approved."""

    def __init__(self, max_images: int):
        self.left, self.used, self._lock = max_images, 0, asyncio.Lock()

    async def take(self) -> bool:
        async with self._lock:
            if self.left <= 0:
                return False
            self.left -= 1
            return True

    async def give_back(self):   # generation failed: not billed
        async with self._lock:
            self.left += 1

    async def force(self):       # already generated (cost incurred): count it even past the cap, the reservation covers it
        async with self._lock:
            self.used += 1

    async def confirm(self):
        async with self._lock:
            self.used += 1


def queries_for(hint: str) -> list[str]:
    out = []
    for n in (5, 3, 2):          # broad-to-simple retries before giving up on a source
        q = search_query(hint, n)
        if q not in out:
            out.append(q)
    return out


async def resolve(sources: list[Source], hint: str, allow_paid: bool) -> "Asset | None":
    qs = queries_for(hint)
    for s in sources:
        if s.paid and not allow_paid:
            continue
        for q in (qs[:1] if s.paid else qs):       # a paid source is tried once: never a second charge for the same scene
            try:
                a = await s.fetch(q, hint)
            except Exception:
                log.warning("source %s failed, moving on", s.name, exc_info=True)
                break                                # provider down: don't hammer it with more queries
            if a:
                return a
    return None
