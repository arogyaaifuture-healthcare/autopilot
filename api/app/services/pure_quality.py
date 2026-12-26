"""Hook and title scoring (pure). Adapted from hookscore.py and title.py in Jakeschincariol/youtube-agent-skill
(MIT License, see THIRD_PARTY_NOTICES.md). These are heuristics that catch weak wording, not predictions of views.
The word lists are English, so other languages keep the writer's own order (only the length check applies to titles)."""
import re

FILLER = set("basically actually literally just really very so kind sort like guys hey welcome today video subscribe channel".split())
VAGUE = set("amazing incredible insane crazy huge massive secret powerful ultimate best revolutionary unbelievable epic perfect".split())
CONCRETE = re.compile(r"\b(\d[\d,.]*\s?(%|k|m|x|s|h)?|\d+\s?(second|minute|hour|day|week|month|year)s?)\b", re.I)
YOU = re.compile(r"\b(you|your|you're|youre|yourself)\b", re.I)
STAKE = re.compile(r"\b(lose|lost|wasting|waste|quit|fail|broke|cost|risk|before|stop|never|dying|dead)\b", re.I)
CURIOSITY = re.compile(r"\b(why|how|what|which|until|before|but|nobody|almost|except|reason)\b", re.I)


def _words(t: str) -> list[str]:
    return re.findall(r"[a-z0-9'%$.]+", t.lower())


def _clamp(v: int) -> int:
    return max(0, min(100, v))


def hook_score(t: str) -> int:
    """0-100: 60% the average of five properties, 40% the weakest one."""
    w = _words(t)
    if not w:
        return 0
    nums = len(CONCRETE.findall(t))
    specific = _clamp(34 + nums * 22 - 16 * sum(x in VAGUE for x in w) - 5 * sum(x in FILLER for x in w)
                      + min(18, 6 * sum(x[:1].isupper() for x in t.split()[1:])))
    address = _clamp(26 + 20 * len(YOU.findall(t)) + (30 if YOU.search(" ".join(t.split()[:6])) else 0))
    stakes = _clamp(22 + 26 * len(STAKE.findall(t)) + (14 if nums else 0))
    curiosity = _clamp(24 + 17 * len(CURIOSITY.findall(t)) + (18 if t.strip().endswith("?") else 0)
                       - (18 if re.search(r"\b(because|so that|which means)\b", t, re.I) else 0))
    n = len(w)
    brevity = 100 if 9 <= n <= 24 else max(30, 100 - (9 - n) * 11) if n < 9 else max(10, 100 - (n - 24) * 7)
    parts = [specific, address, stakes, curiosity, brevity]
    return round(0.6 * sum(parts) / len(parts) + 0.4 * min(parts))


def rank_hooks(hooks: list, lang: str) -> list[dict]:
    items = [{"text": str(h).strip(), "score": None} for h in hooks if h and str(h).strip()]
    if lang == "en":
        for i in items:
            i["score"] = hook_score(i["text"])
        items.sort(key=lambda i: -i["score"])
    return items


def title_score(title: str, thumb: str = "", lang: str = "en") -> int:
    n = len(title.strip())
    issues = int(n > 60) + int(n > 100)
    if lang == "en":
        w = _words(title)
        caps = [x for x in title.split() if len(x) > 2 and x.isupper()]
        issues += int(len(caps) > 2) + int(any(x in VAGUE for x in w)) + int(not re.search(r"\d", title))
        issues += int(bool({x for x in w if len(x) > 3} & set(_words(thumb))))   # the thumbnail should add, not repeat
    return max(0, 100 - 14 * issues)


def rank_titles(titles: list[dict], thumb: str, lang: str) -> list[dict]:
    """[{text, angle}] -> same items with a score, best first; ties keep the writer's order."""
    scored = [{**t, "score": title_score(t["text"], thumb, lang)} for t in titles]
    return sorted(scored, key=lambda t: -t["score"])
