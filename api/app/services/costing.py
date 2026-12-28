"""One place that prices a video, used by the API (preview + start) and by Autopilot, so they can never disagree."""
import math

from ..config import settings
from ..providers import registry

MUSIC_MOODS = ("off", "calm", "uplift", "dark", "library")
STYLES = ("cinematic", "clean")
CHARS_PER_MINUTE = 1200     # generous: normal speech is below this in all supported languages
VOICE_PROVIDER_ID = {"elevenlabs": "eleven", "sarvam": "sarvam", "google": "google_tts"}


def video_plan(script, *, mode: str = "balanced", voice_provider: str = "auto", ai_fallback: bool = False, ai_clips: int = 0,
               user_providers: set | None = None, google_full: bool = False) -> dict:
    """Raises ValueError with a user-safe message."""
    user_providers = user_providers or set()
    if mode not in registry.MODES:
        raise ValueError("Mode must be free, balanced or best")
    if voice_provider != "auto" and voice_provider not in VOICE_PROVIDER_ID:
        raise ValueError("Unknown voice provider")
    scenes = script.content.get("scenes", [])
    n = len(scenes)
    # editing a script must not buy a longer video at the old price: the text itself sets a floor
    chars = sum(len(sc.get("narration", "")) for sc in scenes)
    minutes = max(1, math.ceil(script.content.get("est_total_seconds", script.minutes * 60) / 60), math.ceil(chars / CHARS_PER_MINUTE))
    overrides = {} if voice_provider == "auto" else {"voice": VOICE_PROVIDER_ID[voice_provider]}
    # the Google voice needs a key, and room in this month's allowance unless the user brought their own key
    usable = "google_tts" in user_providers or (bool(getattr(settings, "google_tts_api_key", "")) and not google_full)
    off = set() if usable else {"google_tts"}
    if voice_provider == "google" and off:
        raise ValueError("The Google voice isn't available right now. Choose another voice.")
    plan = registry.preview(minutes, script.language, mode, overrides, ["voice", "visuals", "music"], user_providers, off)
    voice_item = next(i for i in plan["items"] if i["step"] == "voice")
    plan["voice_provider"] = {v: k for k, v in VOICE_PROVIDER_ID.items()}[voice_item["provider_id"]]

    ai_clips = max(0, min(int(ai_clips or 0), n, 40))
    img_avail = bool(settings.openai_api_key) or "openai" in user_providers
    clip_avail = bool(settings.runway_api_key) or "runway" in user_providers
    if ai_fallback and not img_avail:
        raise ValueError("AI images aren't set up on this server yet")
    if ai_clips and not (img_avail and clip_avail):
        raise ValueError("AI video clips aren't set up on this server yet")
    img = 0 if "openai" in user_providers else max(1, settings.ai_image_credits)
    clip = 0 if "runway" in user_providers else max(1, settings.ai_clip_credits)
    worst = ai_clips * (clip + img) + ((n - ai_clips) * img if ai_fallback else 0)
    plan["ai"] = {"images_available": img_avail, "clips_available": clip_avail, "fallback": ai_fallback, "clips": ai_clips, "scenes": n,
                  "credits_per_image": img, "credits_per_clip": clip + img, "max_credits": worst, "clip_seconds": settings.ai_clip_seconds,
                  "note": "Used only for scenes where no free stock video is found. You are charged only for what is actually generated; the rest is refunded."}
    order = ["Pexels video", "Pixabay video"] + (["AI video clip (paid)"] if ai_clips else []) + ["Pexels photo (slow zoom)", "Pixabay photo (slow zoom)"] \
        + (["AI image (paid)"] if ai_fallback else []) + ["Generated background"]
    plan["visuals_order"] = order
    plan["total_credits"] += worst
    plan["ai_reserved"] = worst
    return plan


async def google_full(db, script) -> bool:
    from . import usage          # imported here: pricing itself stays free of database code
    chars = sum(len(sc.get("narration", "")) for sc in script.content.get("scenes", []))
    return not await usage.has_room(db, "google_tts_chars", chars, getattr(settings, "google_tts_monthly_chars", 0))


def actual_ai_credits(images_used: int, clips_used: int, user_providers: set | None = None) -> int:
    user_providers = user_providers or set()
    img = 0 if "openai" in user_providers else max(1, settings.ai_image_credits)
    clip = 0 if "runway" in user_providers else max(1, settings.ai_clip_credits)
    return images_used * img + clips_used * (clip + img)
