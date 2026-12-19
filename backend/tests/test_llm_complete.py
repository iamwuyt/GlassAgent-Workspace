"""MultiProviderLLM.complete với LLM giả lập: chế độ Key API, tự xoay key, mức suy nghĩ."""
import asyncio

import pytest

import fake_llm
import key_roles
from fake_llm import key_entry
from llm_providers import MultiProviderLLM, QuotaLimitError


class Store:
    def __init__(self, enabled=True, profile="thorough", auto_rotate=True):
        self.config = {
            "providers": {
                "gemini": {"keys": [key_entry("g1"), key_entry("g2")], "cached_models": []},
                "groq": {"keys": [key_entry("q1")], "cached_models": []},
            },
            "model_roles": {
                "coordinator": {"provider": "groq", "model": "llama-3.3-70b-versatile"},
                "chat": {"provider": "gemini", "model": "gemini-2.5-flash"},
                "vision": {"provider": "gemini", "model": "gemini-2.5-pro"},
            },
            "settings": {
                "key_roles_enabled": enabled,
                "coordinator_key": "groq:q1",
                "auto_rotate_until_done": auto_rotate,
                "ai_profile": profile,
            },
        }

    def get_active_keys(self, provider):
        return [k for k in self.config["providers"].get(provider, {}).get("keys", []) if k.get("enabled")]

    def update_api_key(self, provider, key_id, **kw):
        for k in self.config["providers"][provider]["keys"]:
            if k["id"] == key_id:
                k.update({a: b for a, b in kw.items() if b is not None})

    def record_api_usage(self, *a, **kw):
        pass


def run(coro):
    return asyncio.run(coro)


@pytest.fixture(autouse=True)
def no_sleep(monkeypatch):
    async def _fast_sleep(*_a, **_k):
        return None
    import llm_providers
    monkeypatch.setattr(llm_providers.asyncio, "sleep", _fast_sleep)


def test_chat_goes_to_coordinator_key_in_key_mode():
    llm = MultiProviderLLM(Store())
    text, meta = run(llm.complete("chat", "Bạn là trợ lý.", "xin chào"))
    assert meta["key_id"] == "q1" and meta["key_role"] == "coordinator"
    assert meta["model"] == "llama-3.3-70b-versatile"  # model dự phòng của Groq vì vai chat đang chọn Gemini
    assert "xin chào" in text
    assert len(fake_llm.CALLS) == 1


def test_parallel_branches_use_separate_subagent_keys():
    llm = MultiProviderLLM(Store())

    async def branch(i):
        tok = key_roles.set_subagent_slot(i)
        try:
            return await llm.complete("coordinator", "s", f"nhánh {i}")
        finally:
            key_roles.reset_subagent_slot(tok)

    async def main():
        return await asyncio.gather(branch(0), branch(1))
    res = run(main())
    assert [m["key_id"] for _, m in res] == ["g1", "g2"]
    assert all(m["key_role"] == "subagent" for _, m in res)


def test_subagent_called_only_when_coordinator_quota_runs_out():
    llm = MultiProviderLLM(Store())
    fake_llm.QUOTA_KEYS.add("Kq1")
    _text, meta = run(llm.complete("chat", "s", "hỏi"))
    assert meta["key_id"] == "g1" and meta["key_role"] == "subagent"
    assert "q1" in meta["rotated_from"]


def test_no_rotation_raises_quota():
    llm = MultiProviderLLM(Store(auto_rotate=False))
    fake_llm.QUOTA_KEYS.add("Kq1")
    with pytest.raises(QuotaLimitError):
        run(llm.complete("chat", "s", "hỏi"))
    assert {c["key"] for c in fake_llm.CALLS} == {"Kq1"}


def test_key_mode_off_keeps_old_behaviour():
    llm = MultiProviderLLM(Store(enabled=False))
    _text, meta = run(llm.complete("chat", "s", "hỏi"))
    assert meta["provider"] == "gemini" and meta["key_id"] == "g1" and "key_role" not in meta


def test_media_only_uses_gemini_keys():
    llm = MultiProviderLLM(Store())
    _text, meta = run(llm.complete("chat", "s", "xem video", media_base64="AAA", media_mime="video/mp4"))
    assert meta["provider"] == "gemini"


@pytest.mark.parametrize("profile,effort,tag", [("fast", "low", "NHANH"), ("thorough", "medium", "XEM KĨ"), ("careful", "high", "CẨN TRỌNG")])
def test_effort_applies_to_every_call(profile, effort, tag):
    llm = MultiProviderLLM(Store(enabled=False, profile=profile))
    _text, meta = run(llm.complete("chat", "Bạn là trợ lý.", "hỏi"))
    assert meta["effort"] == effort
    call = fake_llm.CALLS[-1]
    assert call["effort"] == effort and tag in call["system"]
    # không gắn chỉ dẫn 2 lần khi prompt đã có
    run(llm.complete("chat", "x [CHẾ ĐỘ AI: NHANH]", "hỏi"))
    assert fake_llm.CALLS[-1]["system"].count("[CHẾ ĐỘ AI:") == 1


def test_streaming_delivers_text():
    llm = MultiProviderLLM(Store())
    got = []

    async def on_delta(chunk):
        got.append(chunk)
    text, _meta = run(llm.complete("chat", "s", "kể chuyện", on_delta=on_delta))
    assert "".join(got) == text
