import sys
import types
from types import SimpleNamespace as NS

# costing reads settings; stand in for app.config so this runs without pydantic-settings installed
_saved = sys.modules.get("app.config")
cfg = types.ModuleType("app.config")
cfg.settings = NS(openai_api_key="k", runway_api_key="k", ai_image_credits=2, ai_clip_credits=10, ai_clip_seconds=5)
sys.modules["app.config"] = cfg

import pytest  # noqa: E402

from app.services import costing  # noqa: E402

# put the real modules back so later (database-backed) tests are not handed this stub
sys.modules.pop("app.services.costing", None)
if _saved is None:
    sys.modules.pop("app.config", None)
else:
    sys.modules["app.config"] = _saved


def script(n=10, minutes=5, lang="hi"):
    return NS(language=lang, minutes=minutes, content={"scenes": [{}] * n, "est_total_seconds": minutes * 60})


def test_ai_worst_case_and_actuals():
    base = costing.video_plan(script(), mode="balanced")["total_credits"]
    p = costing.video_plan(script(), mode="balanced", ai_fallback=True, ai_clips=3)
    assert p["ai"]["max_credits"] == 3 * (10 + 2) + 7 * 2 and p["total_credits"] == base + p["ai"]["max_credits"] == p["ai_reserved"] + base
    assert costing.actual_ai_credits(0, 0) == 0                                   # nothing generated -> everything refunded
    assert costing.actual_ai_credits(2, 3) == 2 * 2 + 3 * 12 <= p["ai"]["max_credits"]
    assert costing.actual_ai_credits(7, 3) == p["ai"]["max_credits"]              # the maximum can never exceed the reservation


def test_ai_off_costs_nothing_extra_and_clips_need_both_providers():
    p = costing.video_plan(script(), mode="balanced")
    assert p["ai"]["max_credits"] == 0 and "AI" not in " ".join(p["visuals_order"])
    cfg.settings.runway_api_key = ""
    with pytest.raises(ValueError, match="clips"):
        costing.video_plan(script(), ai_clips=2)
    assert costing.video_plan(script(), ai_clips=2, user_providers={"runway"})["ai"]["credits_per_clip"] == 2   # own Runway key: only the still is ours
    cfg.settings.runway_api_key = "k"


def test_voice_provider_choice_and_byok():
    assert costing.video_plan(script(), voice_provider="sarvam")["voice_provider"] == "sarvam"
    e = costing.video_plan(script(), voice_provider="elevenlabs")
    assert e["voice_provider"] == "elevenlabs" and e["total_credits"] > costing.video_plan(script(), voice_provider="elevenlabs", user_providers={"elevenlabs"})["total_credits"]
    with pytest.raises(ValueError):
        costing.video_plan(script(), voice_provider="nope")
