import asyncio

import httpx

from ..config import settings
from . import keys
from .pure import extract_json

URL = "https://api.anthropic.com/v1/messages"


class LLMError(Exception):
    pass


THINKING_HEADROOM = 6000


async def ask(system: str, user: str, max_tokens: int = 4000) -> str:
    api_key = keys.pick("anthropic", settings.anthropic_api_key)
    if not api_key:
        raise LLMError("The AI writer is not set up on this server yet")
    headers = {"x-api-key": api_key, "anthropic-version": "2023-06-01", "content-type": "application/json"}
    # Current Sonnet models always think, and thinking is billed as output and counts towards max_tokens. `max_tokens` here means
    # room for the answer, so thinking gets its own headroom; without it a short request can come back with no text at all.
    body = {"model": settings.llm_model, "max_tokens": max_tokens + THINKING_HEADROOM, "system": system,
            "messages": [{"role": "user", "content": user}]}
    if settings.llm_effort:
        body["output_config"] = {"effort": settings.llm_effort}
    async with httpx.AsyncClient(timeout=180) as c:
        for attempt in range(4):
            r = await c.post(URL, headers=headers, json=body)
            if r.status_code == 200:
                data = r.json()
                text = "".join(b.get("text", "") for b in data.get("content", []) if b.get("type") == "text")
                if not text.strip() or data.get("stop_reason") == "max_tokens":
                    raise LLMError("The AI writer did not finish its answer. Please try again.")
                return text
            if r.status_code in (429, 500, 502, 503, 529):
                await asyncio.sleep(2 ** attempt)  # backoff
                continue
            raise LLMError(f"LLM error {r.status_code}: {r.text[:200]}")
    raise LLMError("LLM is busy, try again shortly")


async def ask_json(system: str, user: str, max_tokens: int = 4000):
    system += "\nReturn ONLY valid JSON. No markdown fences, no commentary."
    for _ in range(2):  # one repair retry
        text = await ask(system, user, max_tokens)
        try:
            return extract_json(text)
        except ValueError:
            user += "\n\nYour previous reply was not valid JSON. Reply again with valid JSON only."
    raise LLMError("Model returned invalid JSON twice")
