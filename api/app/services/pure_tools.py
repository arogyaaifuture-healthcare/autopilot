"""Creator tools ported from the youtube-agent-skill pack (MIT, data/SKILL_PACK_LICENSE.txt): cut list, chapters,
retention leaks, outlier videos. Changed from the originals so Indian-language text works. No I/O except the formula list."""
import csv
import io
import json
import re
import statistics
import unicodedata
from functools import lru_cache
from importlib.resources import files

_TIME = re.compile(r"^\s*(\d[\d:.,]{0,14})\s*-->\s*(\d[\d:.,]{0,14})")
_FILLER = {"um", "umm", "uh", "uhh", "er", "ah", "so", "okay", "ok", "right", "yeah", "like", "anyway", "basically", "actually",
           "you know", "i mean", "let me see", "hold on", "अं", "उम्म", "मतलब", "तो"}
_STOP = set("the a an of for to in on and or is are was were be been with this that it as at by from you your i my we our they them he she but "
            "so if then than there here what which who how when where why not no yes do does did just really very like about into over out up "
            "down can could will would should have has had get got make made go going went one two hai hain aur yeh woh nahi कि है हैं और का की के को में से पर यह वह नहीं तो भी".split())


def _seconds(s: str) -> float:
    total = 0.0
    for part in s.replace(",", ".").split(":"):
        total = total * 60 + float(part)
    return total


def parse_transcript(text: str) -> list[tuple[float, float, str]]:
    """SRT, VTT or Whisper JSON -> [(start, end, text)] in time order."""
    cues: list = []
    if text.lstrip().startswith(("{", "[")):
        try:
            d = json.loads(text)
            for s in (d.get("segments", []) if isinstance(d, dict) else d):
                cues.append((float(s["start"]), float(s["end"]), str(s.get("text") or "").strip()))
        except (ValueError, KeyError, TypeError, AttributeError, RecursionError):
            raise ValueError("That JSON is not a Whisper transcript.")
    else:
        cur = None
        for line in text.splitlines():
            m = _TIME.match(line)
            if m:
                try:
                    cur = [_seconds(m.group(1)), _seconds(m.group(2)), []]
                except ValueError:
                    cur = None
                    continue
                cues.append(cur)
            elif cur is not None and line.strip() and not line.strip().isdigit():
                cur[2].append(line.strip())
        cues = [(a, b, " ".join(t)) for a, b, t in cues]
    cues = sorted((a, b, t) for a, b, t in cues if t and 0 <= a <= b <= 86400)
    if not cues:
        raise ValueError("No timed lines found. Paste an SRT or VTT subtitle file.")
    return cues[:5000]


def _words(text: str) -> list[str]:
    """Lower-case words with punctuation removed. Keeps vowel signs, which \\w would drop."""
    return "".join(c if unicodedata.category(c)[0] in "LMN" or c == "'" else " " for c in text.lower()).split()


def _is_filler(text: str) -> bool:
    rest = " " + " ".join(_words(text)) + " "
    for f in sorted(_FILLER, key=len, reverse=True):
        while f" {f} " in rest:
            rest = rest.replace(f" {f} ", " ")
    return bool(_words(text)) and not rest.strip()


def dead_air(cues: list, floor: float = 0.45) -> dict:
    cuts, last = [], None       # last = the latest cue that was real speech, so a retake after an "um" is still found
    for i, (s, e, t) in enumerate(cues):
        filler = _is_filler(t)
        if filler:
            cuts.append({"kind": "FILLER", "start": s, "end": e, "why": t[:48]})
        if i and s - cues[i - 1][1] > floor:
            cuts.append({"kind": "DEAD", "start": round(cues[i - 1][1] + floor / 2, 3), "end": round(s - floor / 2, 3),
                         "why": f"{s - cues[i - 1][1]:.2f}s gap"})
        if not filler:
            if last:
                a, b = _words(last[2])[:5], _words(t)[:5]
                if len(a) >= 3 and a == b:
                    cuts.append({"kind": "REPEAT", "start": last[0], "end": last[1], "why": f'restart of "{" ".join(a)}"'})
            last = (s, e, t)
    cuts = sorted((c for c in cuts if c["end"] > c["start"]), key=lambda c: c["start"])
    removed, edge = 0.0, 0.0     # overlapping cuts are counted once
    for c in cuts:
        removed += max(0.0, c["end"] - max(c["start"], edge))
        edge = max(edge, c["end"])
    dur = max(b for _, b, _ in cues)
    return {"cuts": cuts, "duration": round(dur, 2), "removed": round(removed, 2), "result": round(dur - removed, 2)}


def _keywords(text: str) -> list[str]:
    return [w for w in _words(text) if len(w) > 2 and w not in _STOP]


def mmss(t: float) -> str:
    h, m, s = int(t) // 3600, int(t) % 3600 // 60, int(t) % 60
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m:02d}:{s:02d}"


def chapters(cues: list, target: int = 7) -> dict:
    """Draft chapter list from the pauses. YouTube needs 00:00 first, 3 or more, each 10 seconds or longer."""
    dur, scored = max(b for _, b, _ in cues), []
    for i in range(1, len(cues)):
        before = set(_keywords(" ".join(c[2] for c in cues[max(0, i - 12):i])))
        after = set(_keywords(" ".join(c[2] for c in cues[i:i + 12])))
        shift = 1 - len(before & after) / len(before | after) if before | after else 0
        scored.append(((cues[i][0] - cues[i - 1][1]) * 1.6 + shift * 3.2, cues[i][0]))
    picked = [0.0]
    for _, t in sorted(scored, reverse=True):
        if len(picked) >= target:
            break
        if all(abs(t - p) >= 10 for p in picked) and dur - t >= 10:
            picked.append(t)
    picked.sort()
    out = []
    for n, t in enumerate(picked):
        end = picked[n + 1] if n + 1 < len(picked) else dur
        words = _keywords(" ".join(c[2] for c in cues if t <= c[0] < end))
        top = sorted(dict.fromkeys(words), key=lambda w: -words.count(w))[:3]
        out.append({"label": mmss(t), "start": round(t, 2), "title": " ".join(w.capitalize() for w in top) or "Section"})
    return {"valid": len(out) >= 3 and dur >= 30, "chapters": out, "text": "\n".join(f"{c['label']} {c['title']}" for c in out)}


def parse_retention(text: str) -> list[tuple[float, float]]:
    rows = []
    for r in csv.reader(io.StringIO(text.lstrip("\ufeff"))):
        nums = []
        for cell in r:
            cell = cell.strip().replace("%", "")
            try:
                if ":" in cell:
                    nums.append(_seconds(cell))
                else:
                    nums.append(float(cell.replace(",", "")))
            except ValueError:
                pass
        if len(nums) >= 2:
            rows.append((nums[0], nums[1]))
    return rows[:5000]


def retention(rows: list, duration: float | None = None, cues: list | None = None) -> dict:
    """rows = [(position, % still watching)], position in percent of the video (needs duration for seconds) or in seconds."""
    if len(rows) < 8:
        raise ValueError("Could not read at least 8 data points.")
    pct = max(x for x, _ in rows) <= 100.5
    at = (lambda x: x / 100 * duration) if pct and duration else (None if pct else (lambda x: x))
    cutoff = 30.0 if not pct else (30 / duration * 100 if duration else 10.0)
    start = rows[0][1] or 100.0
    hook = start - min((y for x, y in rows if x <= cutoff), default=start)
    drops = []
    for (x0, y0), (x1, y1) in zip(rows, rows[1:]):
        drops.append(((y0 - y1) / ((x1 - x0) or 1), x0, x1, y0 - y1))
    mid = [d for d, x0, _, _ in drops if x0 > cutoff]
    cliffs = []
    for _, x0, _, lost in sorted(drops, reverse=True)[:5]:
        if lost <= 0.8:
            continue
        sec = round(at(x0), 1) if at else None
        said = " ".join(t for a, b, t in cues if a <= sec + 4 and b >= sec - 4)[:160] if cues and sec is not None else ""
        cliffs.append({"position": round(x0, 2), "at_seconds": sec, "lost": round(lost, 2), "said": said})
    return {"start": round(start, 1), "end": round(rows[-1][1], 1), "hook_leak": round(hook, 1),
            "hook": "healthy" if hook < 25 else "leaking" if hook < 40 else "severe", "cliffs": cliffs,
            "slide_per_unit": round(sum(mid) / len(mid), 3) if mid else 0}


@lru_cache
def _formulas() -> list[dict]:
    return json.loads(files("app").joinpath("data", "hooks.json").read_text(encoding="utf-8"))["hooks"]


def formula(title: str) -> str:
    """Which of the 21 hook formulas the TITLE reads like. A judgement about the words, not about why it worked."""
    hits = sorted(((sum(bool(re.search(p, title, re.I)) for p in f["match"]), f["name"]) for f in _formulas()), reverse=True)
    return hits[0][1] if hits and hits[0][0] else "Unclassified"


def outliers(videos: list[dict], minimum: float = 1.5) -> dict:
    """Rank by multiple of each channel's OWN median views. A channel with under 4 videos has no meaningful median."""
    by: dict = {}
    for v in videos:
        by.setdefault(v["channel"], []).append(v)
    out, thin = [], []
    for name, vids in by.items():
        med = statistics.median(v["views"] for v in vids)
        if len(vids) < 4 or not med:
            thin.append(name)
            continue
        out += [{**v, "median": int(med), "multiple": round(v["views"] / med, 2), "formula": formula(v["title"])} for v in vids]
    return {"videos": sorted((v for v in out if v["multiple"] >= minimum), key=lambda v: -v["multiple"])[:25], "skipped": thin}


def keep_lines(old: str, new: str) -> tuple[str, bool]:
    """A rewritten description must not lose links or chapter lines. -> (text with anything lost put back, was anything lost)."""
    must = [ln.strip() for ln in (old or "").splitlines() if re.search(r"https?://|www\.|^\s*\(?\d{1,2}:\d{2}", ln)]
    lost = [ln for ln in must if ln not in new]
    return (new.rstrip() + "\n\n" + "\n".join(lost) if lost else new), bool(lost)
