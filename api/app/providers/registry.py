"""Provider registry: every tool is data. Add a tool = add one entry.
verified=False means price/limits/languages are PLACEHOLDERS and must be checked in the provider's
docs before launch (we verify each in the phase that uses it)."""
import math
from dataclasses import dataclass, field

STEPS = ["research", "script", "voice", "visuals", "music"]
MODES = ("free", "balanced", "best")


@dataclass(frozen=True)
class Provider:
    id: str
    step: str
    name: str
    paid: bool
    quality: int                      # 1-10, set by our own listening/reading tests
    credits: float                    # credits per unit
    unit: str                         # "video" | "minute"
    languages: frozenset = field(default_factory=frozenset)  # empty = all
    commercial_ok: bool = True
    note: str = ""
    verified: bool = False


R = [
    Provider("yt_data", "research", "YouTube Data API + Google Trends", False, 7, 0, "video", note="Daily quota applies", verified=False),
    Provider("llm_premium", "script", "Claude (premium script)", True, 9, 1.0, "minute", verified=False),
    Provider("llm_open", "script", "Open-source LLM (free)", False, 5, 0, "minute", note="Weaker in Bengali/Punjabi", verified=False),
    Provider("eleven", "voice", "ElevenLabs (Eleven v3)", True, 9, 3.0, "minute", frozenset({"en", "hi", "bn", "pa", "ta", "te", "mr", "gu"}),
             note="Languages per ElevenLabs docs. Kannada/Malayalam not confirmed. Price is a placeholder.", verified=False),
    Provider("sarvam", "voice", "Sarvam AI (Indian languages)", True, 8, 2.0, "minute", frozenset({"en", "hi", "bn", "pa", "ta", "te", "mr", "gu", "kn", "ml"}),
             note="All 10 languages per Sarvam docs. Price is a placeholder.", verified=False),
    Provider("google_tts", "voice", "Google Cloud voice (low cost)", True, 7, 1.0, "minute", frozenset({"en", "hi", "bn", "pa", "ta", "te", "mr", "gu", "kn", "ml"}),
             note="Google gives a monthly free character allowance; needs a billing account.", verified=False),
    Provider("oss_tts", "voice", "Open-source TTS (free)", False, 4, 0, "minute", frozenset({"en", "hi"}), verified=False),
    Provider("stock_free", "visuals", "Free stock footage (Pexels-style)", False, 6, 0, "minute", note="Check license per asset", verified=False),
    Provider("ai_image", "visuals", "AI images", True, 8, 1.5, "minute", verified=False),
    Provider("ai_clip", "visuals", "AI video clips (premium)", True, 10, 6.0, "minute", note="Most expensive step", verified=False),
    Provider("music_free", "music", "Royalty-free music library", False, 6, 0, "video", note="Check license per track", verified=False),
]
# Only tools that are actually built are offered. Phase 3 adds voice, stock visuals and music.
IMPLEMENTED = {"yt_data", "llm_premium", "eleven", "sarvam", "google_tts", "stock_free", "music_free"}
KEY_FOR = {"eleven": "elevenlabs", "sarvam": "sarvam", "google_tts": "google_tts", "llm_premium": "anthropic", "ai_image": "openai", "ai_clip": "runway"}
BY_STEP: dict[str, list[Provider]] = {s: [p for p in R if p.step == s] for s in STEPS}


def _supports(p: Provider, lang: str) -> bool:
    return not p.languages or lang in p.languages


def choose(step: str, mode: str, lang: str, override: str | None = None, off: set | None = None) -> Provider:
    """`off` = built tools that have no key on this server."""
    cands = [p for p in BY_STEP[step] if p.id in IMPLEMENTED and _supports(p, lang) and p.commercial_ok and p.id not in (off or set())]
    if override:
        for p in cands:
            if p.id == override:
                return p
        raise ValueError(f"{override} not available for {step}/{lang}")
    if not cands:
        raise ValueError(f"No {step} option is available for language '{lang}' yet")
    if mode == "free":
        free = [p for p in cands if not p.paid]
        if free:
            return max(free, key=lambda p: p.quality)
        return min(cands, key=lambda p: p.credits)  # no free option: cheapest, flagged Paid in preview
    if mode == "best":
        return max(cands, key=lambda p: (p.quality, -p.credits))
    good = [p for p in cands if p.quality >= 7]  # balanced: cheapest option that is still good quality
    if good:
        return min(good, key=lambda p: (p.credits, -p.quality))
    return max(cands, key=lambda p: p.quality)


def preview(minutes: int, lang: str, mode: str, overrides: dict | None = None, steps: list[str] | None = None, byok: set | None = None, off: set | None = None) -> dict:
    overrides = overrides or {}
    byok = byok or set()
    items, total = [], 0
    for step in steps or STEPS:
        p = choose(step, mode, lang, overrides.get(step), off)
        own = KEY_FOR.get(p.id) in byok
        credits = 0 if own else math.ceil(p.credits * (minutes if p.unit == "minute" else 1))
        total += credits
        items.append({
            "step": step, "provider_id": p.id, "provider": p.name, "paid": p.paid and credits > 0, "byok": own,
            "credits": credits, "quality": p.quality, "note": p.note, "verified": p.verified,
            "alternatives": [{"id": a.id, "name": a.name, "paid": a.paid} for a in BY_STEP[step] if a.id in IMPLEMENTED and _supports(a, lang) and a.id != p.id and a.id not in (off or set())],
        })
    return {"minutes": minutes, "language": lang, "mode": mode, "total_credits": total, "items": items,
            "disclaimer": "Estimates. Provider prices are being verified before launch."}
