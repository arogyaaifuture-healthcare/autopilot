import pytest

from app.providers import registry as r


def test_only_built_providers_are_offered():
    for lang in ("en", "hi", "bn", "pa", "ta"):
        for m in r.MODES:
            for i in r.preview(5, lang, m)["items"]:
                assert i["provider_id"] in r.IMPLEMENTED


def test_modes_are_ordered_by_cost():
    f, b, x = (r.preview(10, "hi", m)["total_credits"] for m in ("free", "balanced", "best"))
    assert f <= b <= x


def test_free_mode_still_labels_paid_steps_honestly():
    p = r.preview(5, "bn", "free")
    voice = next(i for i in p["items"] if i["step"] == "voice")
    assert voice["paid"] is True and voice["credits"] > 0   # no free voice is built yet


def test_all_ten_languages_now_have_a_voice():
    for lang in ("en", "hi", "bn", "pa", "ta", "te", "mr", "gu", "kn", "ml"):
        assert r.preview(5, lang, "balanced", steps=["voice"])["items"][0]["provider_id"] in ("sarvam", "eleven", "google_tts")


def test_unsupported_language_has_clear_error():
    with pytest.raises(ValueError, match="xx"):
        r.preview(5, "xx", "balanced", steps=["voice"])


def test_own_key_makes_the_step_free_to_the_user():
    p = r.preview(10, "hi", "best", steps=["voice"], byok={"elevenlabs"})
    assert p["items"][0]["credits"] == 0 and p["items"][0]["byok"] is True and p["items"][0]["paid"] is False


def test_steps_filter_and_override_errors():
    p = r.preview(5, "hi", "balanced", steps=["voice"])
    assert [i["step"] for i in p["items"]] == ["voice"]
    with pytest.raises(ValueError):
        r.preview(5, "en", "best", {"voice": "nope"})
