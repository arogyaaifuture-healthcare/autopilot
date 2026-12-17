"""YouTube metadata rules (pure). Limits follow YouTube's documented constraints: title 100 chars, description 5000 bytes,
no angle brackets, tags total about 500 chars, chapters need 0:00 start, 3+ entries, each at least 10 seconds."""
import re

MAX_TITLE = 100
MAX_DESC_BYTES = 4900   # YouTube's cap is 5000 bytes; keep headroom
MAX_TAG_CHARS = 400     # of the 500 allowed, leaving headroom for how YouTube counts quotes/commas


def clean_text(s: str | None) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[<>\x00-\x08\x0b-\x1f\x7f]", "", s or "")).strip()


def clean_title(s: str | None) -> str:
    t = clean_text(s)
    if len(t) <= MAX_TITLE:
        return t
    cut = t[:MAX_TITLE].rsplit(" ", 1)[0]
    return cut if len(cut) >= 20 else t[:MAX_TITLE]


def clean_tags(tags: list[str] | None, limit: int = 15) -> list[str]:
    out, seen, total = [], set(), 0
    for t in tags or []:
        t = clean_text(t).lstrip("#")[:30]
        if not t or t.lower() in seen:
            continue
        if total + len(t) + 1 > MAX_TAG_CHARS or len(out) >= limit:
            break
        seen.add(t.lower()); out.append(t); total += len(t) + 1
    return out


def clean_hashtags(tags: list[str] | None, limit: int = 3) -> list[str]:
    out = []
    for t in tags or []:
        t = "#" + re.sub(r"[^\w]", "", clean_text(t).lstrip("#"), flags=re.UNICODE)
        if len(t) > 1 and t.lower() not in [x.lower() for x in out]:
            out.append(t)
    return out[:limit]


def fmt_ts(sec: float) -> str:
    s = int(sec)
    h, r = divmod(s, 3600); m, s = divmod(r, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


def build_chapters(scene_meta: list[dict], total: float, min_len: float = 10.0) -> list[tuple[float, str]]:
    """One chapter per script section. Chapters shorter than 10s are merged into the previous one. Fewer than 3 -> none."""
    secs: list[list] = []
    for sc in scene_meta:
        title = clean_text(sc.get("section")) or "Part"
        if secs and secs[-1][1] == title:
            continue
        secs.append([float(sc["start"]), title])
    if not secs:
        return []
    secs[0][0] = 0.0
    merged: list[list] = []
    for i, (start, title) in enumerate(secs):
        end = secs[i + 1][0] if i + 1 < len(secs) else total
        if merged and end - start < min_len:
            continue   # too short on its own: it stays inside the previous chapter
        merged.append([start, title[:60]])
    if len(merged) >= 2 and total - merged[-1][0] < min_len:
        merged.pop()
    return [(a, b) for a, b in merged][:30] if len(merged) >= 3 else []


def chapters_text(ch: list[tuple[float, str]]) -> str:
    return "\n".join(f"{fmt_ts(a)} {b}" for a, b in ch)


def credit_lines(attributions: list[dict]) -> str:
    srcs = {}
    for a in attributions or []:
        srcs.setdefault(a.get("source", "Stock"), []).append(a.get("author", ""))
    lines = []
    for s, authors in srcs.items():
        names = ", ".join(sorted({x for x in authors if x})[:8])
        site = {"Pexels": "pexels.com", "Pixabay": "pixabay.com"}.get(s, s)
        lines.append(f"Footage: {s} ({site})" + (f" - {names}" if names else ""))
    return "\n".join(lines)


def assemble_description(body: str, chapters: list[tuple[float, str]], credits: str, disclosure: str, hashtags: list[str]) -> str:
    """Body is trimmed first if the whole thing would exceed the limit; chapters, credits and disclosure always survive."""
    tail = "\n\n".join(x for x in [("Chapters:\n" + chapters_text(chapters)) if chapters else "", credits, disclosure, " ".join(hashtags)] if x)
    body = clean_text_keep_newlines(body)
    while len((body + "\n\n" + tail).encode("utf-8")) > MAX_DESC_BYTES and len(body) > 80:
        body = body[: int(len(body) * 0.9)].rsplit(" ", 1)[0]
    return (body + "\n\n" + tail).strip()


def clean_text_keep_newlines(s: str | None) -> str:
    return "\n".join(clean_text(line) for line in (s or "").splitlines()).strip()


def hook_words(text: str, n: int = 4) -> str:
    return " ".join(clean_text(text).split()[:n])
