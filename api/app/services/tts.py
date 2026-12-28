import asyncio
import base64
import re
import time

import httpx

from ..config import settings
from . import keys, usage

ELEVEN = "https://api.elevenlabs.io/v1"
SARVAM = "https://api.sarvam.ai/text-to-speech"
SARVAM_LANG = {"en": "en-IN", "hi": "hi-IN", "bn": "bn-IN", "pa": "pa-IN", "ta": "ta-IN", "te": "te-IN", "gu": "gu-IN", "kn": "kn-IN", "ml": "ml-IN", "mr": "mr-IN"}
SARVAM_VOICES = [{"id": "shubh", "name": "Shubh"}, {"id": "priya", "name": "Priya"}, {"id": "roopa", "name": "Roopa"}]   # speakers named in Sarvam's docs
PROVIDER_OF = {"eleven": "elevenlabs", "sarvam": "sarvam", "google_tts": "google"}
GOOGLE = "https://texttospeech.googleapis.com/v1"
GOOGLE_MAX_BYTES = 4500          # the API limit is 5000 bytes per request; Indian scripts use 3 bytes per letter


class TTSError(Exception):
    pass


async def synthesize(text: str, voice_id: str, lang: str, prev_text: str | None = None, next_text: str | None = None,
                     provider: str = "elevenlabs") -> tuple[bytes, dict | None]:
    """One scene -> (mp3 bytes, per-character alignment or None). Sarvam gives no timings: captions then use length-weighted timing."""
    if voice_id and not re.fullmatch(r"[A-Za-z0-9_-]{1,80}", voice_id):
        raise TTSError("That voice is not valid. Choose one from the list.")
    if len(text) > 2000:
        raise TTSError("A scene is too long for one voice request. Shorten it (max 2000 characters).")
    if provider == "google":
        return await _google(text, voice_id, lang)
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


def split_bytes(text: str, limit: int = GOOGLE_MAX_BYTES) -> list[str]:
    """Cut at sentence ends (else spaces, else letters) so every piece is within `limit` UTF-8 bytes."""
    size = lambda s: len(s.encode())
    units: list[str] = []
    for sentence in re.split(r"(?<=[.!?।॥])\s+", text.strip()):
        if size(sentence) <= limit:
            units.append(sentence)
            continue
        for word in sentence.split():
            while size(word) > limit:
                n = limit // 4
                units.append(word[:n])
                word = word[n:]
            units.append(word)
    out: list[str] = []
    for u in units:
        if out and size(out[-1]) + 1 + size(u) <= limit:
            out[-1] += " " + u
        elif u:
            out.append(u)
    return out


_google_cache: dict = {}


async def _google_voices(c: httpx.AsyncClient, key: str, code: str) -> list[str]:
    """Voice names for a language, WaveNet first. Asked from Google, so nothing goes stale in our code."""
    hit = _google_cache.get(code)
    if hit and time.time() - hit[0] < 3600:
        return hit[1]
    r = await c.get(f"{GOOGLE}/voices", params={"languageCode": code}, headers={"X-Goog-Api-Key": key})
    if r.status_code != 200:
        _raise_for(r.status_code)
    names = [v["name"] for v in r.json().get("voices", []) if code in v.get("languageCodes", [])]
    names = sorted(n for n in names if "-Wavenet-" in n) or sorted(n for n in names if "-Standard-" in n)
    if names:
        _google_cache[code] = (time.time(), names)
    return names


async def _google(text, voice_id, lang):
    key = keys.pick("google_tts", settings.google_tts_api_key)
    if not key:
        raise TTSError("The Google voice is not set up on this server yet")
    code = SARVAM_LANG.get(lang)
    if not code:
        raise TTSError("This voice provider does not support that language")
    audio = b""
    async with httpx.AsyncClient(timeout=120) as c:
        names = await _google_voices(c, key, code)
        if not names:
            raise TTSError("Google has no suitable voice for that language")
        name = voice_id if voice_id in names else names[0]
        if not keys.mine("google_tts") and not await usage.take("google_tts_chars", len(text), settings.google_tts_monthly_chars):
            raise TTSError("This month's Google voice allowance is used up. Choose Sarvam or ElevenLabs.")
        for part in split_bytes(text):
            body = {"input": {"text": part}, "voice": {"languageCode": code, "name": name}, "audioConfig": {"audioEncoding": "MP3"}}
            for attempt in range(5):
                r = await c.post(f"{GOOGLE}/text:synthesize", headers={"X-Goog-Api-Key": key}, json=body)
                if r.status_code == 200:
                    audio += base64.b64decode(r.json()["audioContent"])      # MP3 frames can simply be joined
                    break
                if r.status_code in (429, 500, 502, 503):
                    await asyncio.sleep(2 ** attempt)
                    continue
                _raise_for(r.status_code)
            else:
                raise TTSError("The voice provider is busy. Please try again shortly.")
    return audio, None


def _raise_for(status: int):
    if status in (401, 403):
        raise TTSError("The voice provider rejected the API key.")
    if status in (400, 422):
        raise TTSError("The voice provider rejected this text or voice. Check the voice and language.")
    raise TTSError(f"Voice provider error {status}")


_cache: dict = {"t": 0.0, "v": []}


async def list_voices(provider: str = "elevenlabs", lang: str = "hi") -> list[dict]:
    if provider == "google":
        key = keys.pick("google_tts", settings.google_tts_api_key)
        code = SARVAM_LANG.get(lang)
        if not key or not code:
            return []
        try:
            async with httpx.AsyncClient(timeout=20) as c:
                return [{"id": n, "name": n} for n in await _google_voices(c, key, code)]
        except (TTSError, httpx.HTTPError):
            return []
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
