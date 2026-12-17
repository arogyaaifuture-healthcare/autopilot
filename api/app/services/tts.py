import asyncio
import base64
import time

import httpx

from ..config import settings
from . import keys

ELEVEN = "https://api.elevenlabs.io/v1"
SARVAM = "https://api.sarvam.ai/text-to-speech"
SARVAM_LANG = {"en": "en-IN", "hi": "hi-IN", "bn": "bn-IN", "pa": "pa-IN", "ta": "ta-IN", "te": "te-IN", "gu": "gu-IN", "kn": "kn-IN", "ml": "ml-IN", "mr": "mr-IN"}
SARVAM_VOICES = [{"id": "shubh", "name": "Shubh"}, {"id": "priya", "name": "Priya"}, {"id": "roopa", "name": "Roopa"}]   # speakers named in Sarvam's docs
PROVIDER_OF = {"eleven": "elevenlabs", "sarvam": "sarvam"}


class TTSError(Exception):
    pass


async def synthesize(text: str, voice_id: str, lang: str, prev_text: str | None = None, next_text: str | None = None,
                     provider: str = "elevenlabs") -> tuple[bytes, dict | None]:
    """One scene -> (mp3 bytes, per-character alignment or None). Sarvam gives no timings: captions then use length-weighted timing."""
    if len(text) > 2000:
        raise TTSError("A scene is too long for one voice request. Shorten it (max 2000 characters).")
    if provider == "sarvam":
        return await _sarvam(text, voice_id, lang)
    return await _eleven(text, voice_id, lang, prev_text, next_text)


async def _eleven(text, voice_id, lang, prev_text, next_text):
    key = keys.pick("elevenlabs", settings.eleven_api_key)
    if not key:
        raise TTSError("The ElevenLabs voice is not set up on this server yet")
    body: dict = {"text": text, "model_id": settings.eleven_model_id}
    if settings.eleven_model_id != "eleven_multilingual_v2":   # language_code is not supported by multilingual_v2
        body["language_code"] = lang
    if prev_text:
        body["previous_text"] = prev_text
    if next_text:
        body["next_text"] = next_text
    async with httpx.AsyncClient(timeout=120) as c:
        for attempt in range(5):
            r = await c.post(f"{ELEVEN}/text-to-speech/{voice_id}/with-timestamps", params={"output_format": "mp3_44100_128"},
                             headers={"xi-api-key": key}, json=body)
            if r.status_code == 200:
                j = r.json()
                return base64.b64decode(j["audio_base64"]), j.get("alignment")
            if r.status_code in (429, 500, 502, 503):
                await asyncio.sleep(2 ** attempt)
                continue
            _raise_for(r.status_code)
    raise TTSError("The voice provider is busy. Please try again shortly.")


async def _sarvam(text, voice_id, lang):
    key = keys.pick("sarvam", settings.sarvam_api_key)
    if not key:
        raise TTSError("The Sarvam voice is not set up on this server yet")
    code = SARVAM_LANG.get(lang)
    if not code:
        raise TTSError("This voice provider does not support that language")
    body = {"text": text, "language_code": code, "target_language_code": code, "model": settings.sarvam_model,
            "speaker": voice_id or settings.sarvam_speaker, "output_audio_codec": "mp3", "speech_sample_rate": 24000}
    async with httpx.AsyncClient(timeout=120) as c:
        for attempt in range(5):
            r = await c.post(SARVAM, headers={"api-subscription-key": key}, json=body)
            if r.status_code == 200:
                return base64.b64decode(r.json()["audios"][0]), None
            if r.status_code in (429, 500, 502, 503):
                await asyncio.sleep(2 ** attempt)
                continue
            _raise_for(r.status_code)
    raise TTSError("The voice provider is busy. Please try again shortly.")


def _raise_for(status: int):
    if status in (401, 403):
        raise TTSError("The voice provider rejected the API key.")
    if status in (400, 422):
        raise TTSError("The voice provider rejected this text or voice. Check the voice and language.")
    raise TTSError(f"Voice provider error {status}")


_cache: dict = {"t": 0.0, "v": []}


async def list_voices(provider: str = "elevenlabs") -> list[dict]:
    if provider == "sarvam":
        return SARVAM_VOICES
    key = keys.pick("elevenlabs", settings.eleven_api_key)
    if not key:
        return []
    if time.time() - _cache["t"] < 600 and _cache["v"] and not keys.mine("elevenlabs"):
        return _cache["v"]
    async with httpx.AsyncClient(timeout=20) as c:
        r = await c.get(f"{ELEVEN}/voices", headers={"xi-api-key": key})
    if r.status_code != 200:
        return []
    v = [{"id": x["voice_id"], "name": x.get("name", ""), "category": x.get("category", ""), "labels": x.get("labels") or {},
          "preview_url": x.get("preview_url")} for x in r.json().get("voices", [])][:150]
    if not keys.mine("elevenlabs"):
        _cache.update(t=time.time(), v=v)
    return v
