"""The writer must leave room for the model's thinking, and must not accept a cut-off or empty answer."""
import asyncio
import types

import pytest


def test_thinking_gets_headroom_and_cut_off_answers_are_errors(monkeypatch):
    from app.services import llm    # imported here: settings must not load before the database tests set their address
    sent, replies = [], [{"content": [{"type": "thinking", "thinking": "x"}, {"type": "text", "text": "Hi"}], "stop_reason": "end_turn"},
                         {"content": [{"type": "thinking", "thinking": "x"}], "stop_reason": "max_tokens"}]

    class Http:
        def __init__(self, *a, **k): pass
        async def __aenter__(self): return self
        async def __aexit__(self, *a): return False
        async def post(self, url, headers, json):
            sent.append(json)
            data = replies.pop(0)
            return types.SimpleNamespace(status_code=200, json=lambda: data)

    monkeypatch.setattr(llm, "httpx", types.SimpleNamespace(AsyncClient=Http))
    monkeypatch.setattr(llm.keys, "pick", lambda *a: "k")
    assert asyncio.run(llm.ask("s", "u", 700)) == "Hi"
    assert sent[0]["max_tokens"] == 700 + llm.THINKING_HEADROOM and sent[0]["output_config"] == {"effort": "low"}
    with pytest.raises(llm.LLMError):
        asyncio.run(llm.ask("s", "u", 700))
