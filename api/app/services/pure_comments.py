"""Rules for handling comments. No I/O, so every decision is testable."""
import re

CATEGORIES = ("question", "correction", "praise", "bait", "spam", "other")
CONTROLS = ("question", "praise", "correction", "spam")      # what the owner can switch
LEVELS = ("off", "ask", "auto")
DEFAULT_MODES = {"question": "ask", "praise": "ask", "correction": "ask", "spam": "ask"}
_RISKY = re.compile(r"://|www\.|\b[\w.+-]+@[\w-]+\.\w+|\b[a-z0-9-]+\.(com|in|net|org|io|ly|me|co)\b|\d[\d\s-]{6,}\d", re.I)


def clean_modes(modes: dict | None) -> dict:
    out = dict(DEFAULT_MODES)
    for k, v in (modes or {}).items():
        if k in CONTROLS:
            if v not in LEVELS:
                raise ValueError("Each choice must be off, ask or auto")
            out[k] = v
    if out["correction"] == "auto":       # admitting a mistake is the owner's call
        out["correction"] = "ask"
    return out


def decide(category: str, reply: str, modes: dict) -> tuple[str, str]:
    """-> (action, status): action reply | hold | none; status pending (ask first) | queued (do it) | skipped."""
    if category == "spam":
        action, level = "hold", modes["spam"]
    elif category in ("question", "praise", "correction") and reply:
        action, level = "reply", modes[category]
    else:                                  # bait and anything unclear is never answered
        return "none", "skipped"
    if level == "off":
        return action, "skipped"
    if level == "auto" and not (action == "reply" and _RISKY.search(reply)):   # links and numbers always wait for a person
        return action, "queued"
    return action, "pending"


def parse_triage(out, count: int) -> dict[int, tuple[str, str]]:
    """Model output -> {index: (category, reply)}; anything malformed is dropped, never guessed."""
    rows = out.get("items") if isinstance(out, dict) else out
    found: dict[int, tuple[str, str]] = {}
    for r in rows if isinstance(rows, list) else []:
        if not isinstance(r, dict) or not isinstance(r.get("i"), int) or not 0 <= r["i"] < count:
            continue
        cat = r.get("category") if r.get("category") in CATEGORIES else "other"
        found[r["i"]] = (cat, " ".join(str(r.get("reply") or "").split())[:500])
    return found
