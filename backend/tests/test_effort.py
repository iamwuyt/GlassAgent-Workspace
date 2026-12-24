"""Chế độ AI: Nhanh / Xem kĩ / Cẩn trọng = mức suy nghĩ low / medium / high."""
import pytest

import llm_providers as lp


@pytest.fixture
def effort():
    tokens = []

    def _set(value):
        tokens.append(lp._effort_var.set(value))
    yield _set
    for t in reversed(tokens):
        lp._effort_var.reset(t)


def test_profile_mapping():
    assert lp.effort_from_profile("fast") == "low"
    assert lp.effort_from_profile("thorough") == "medium"
    assert lp.effort_from_profile("careful") == "high"
    assert lp.effort_from_profile(None) == "medium"
    assert lp.effort_from_profile("la") == "medium"
    for e, tag in (("low", "NHANH"), ("medium", "XEM KĨ"), ("high", "CẨN TRỌNG")):
        assert tag in lp.ai_profile_instruction(e)


@pytest.mark.parametrize("level,flash,pro", [("low", 0, 128), ("medium", 1024, 2048), ("high", 8192, 8192)])
def test_gemini_25_budget(effort, level, flash, pro):
    effort(level)
    assert lp.gemini_generation_config("gemini-2.5-flash", 1000)["thinkingConfig"]["thinkingBudget"] == flash
    cfg = lp.gemini_generation_config("gemini-2.5-pro", 1000)
    assert cfg["thinkingConfig"]["thinkingBudget"] == pro
    assert cfg["maxOutputTokens"] == 1000 + pro


def test_gemini_3_level(effort):
    effort("low")
    assert lp.gemini_generation_config("gemini-3-flash", 500)["thinkingConfig"] == {"thinkingLevel": "low"}
    effort("medium")
    assert "thinkingConfig" not in lp.gemini_generation_config("gemini-flash-latest", 500)
    effort("high")
    assert lp.gemini_generation_config("gemini-3.1-pro", 500)["thinkingConfig"] == {"thinkingLevel": "high"}
    assert lp.gemini_generation_config("gemma-4-31b-it", 500)["thinkingConfig"] == {"thinkingLevel": "minimal"}
    # model không có chế độ suy nghĩ
    assert "thinkingConfig" not in lp.gemini_generation_config("gemini-2.0-flash", 500)
    assert "thinkingConfig" not in lp.gemini_generation_config("gemini-2.5-flash-image", 500)


def test_openai_compat_params(effort):
    effort("high")
    p = lp._openai_compat_params("openai", "o4-mini", 1000)
    assert p["reasoning_effort"] == "high" and p["max_completion_tokens"] == 6000 and "temperature" not in p
    p = lp._openai_compat_params("groq", "openai/gpt-oss-120b", 1000)
    assert p["reasoning_effort"] == "high" and p["max_tokens"] > 1000
    p = lp._openai_compat_params("openrouter", "openai/gpt-oss-20b:free", 1000)
    assert p["reasoning"] == {"effort": "high"}
    # model thường: không gửi tham số suy nghĩ
    p = lp._openai_compat_params("groq", "llama-3.3-70b-versatile", 1000)
    assert p == {"temperature": 0.2, "max_tokens": 1000}
    effort("low")
    assert lp._openai_compat_params("openai", "gpt-5-mini", 1000)["reasoning_effort"] == "low"


def test_rejected_thinking_params_are_dropped():
    payload = {"generationConfig": {"thinkingConfig": {"thinkingLevel": "low"}}}
    assert lp._drop_gemini_thinking_if_rejected(payload, 400, "thinking_level is not supported")
    assert "thinkingConfig" not in payload["generationConfig"]
    assert not lp._drop_gemini_thinking_if_rejected(payload, 400, "thinking")  # đã bỏ rồi
    payload = {"reasoning_effort": "low", "model": "x"}
    assert not lp._drop_reasoning_if_rejected(payload, 401, "reasoning")
    assert lp._drop_reasoning_if_rejected(payload, 400, "Unsupported parameter: reasoning_effort")
    assert payload == {"model": "x"}
