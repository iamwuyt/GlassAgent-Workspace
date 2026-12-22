"""Giữ nút gửi để nói: chọn đúng nơi nhận âm thanh, key lỗi thì sang key kế tiếp."""
import asyncio
import base64

import httpx
import pytest

import voice_input
from config_store import ConfigStore
from llm_providers import MultiProviderLLM, NoApiKeyError, QuotaLimitError

WAV = b"RIFF____WAVE" + b"\0" * 32


@pytest.fixture
def llm(tmp_path, monkeypatch):
    monkeypatch.setenv("APPDATA", str(tmp_path))
    return MultiProviderLLM(ConfigStore())


def run(llm, reply):
    seen = []

    def handler(request):
        seen.append(request)
        return reply(request)
    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    return asyncio.run(voice_input.transcribe(llm, WAV, client)), seen


def test_groq_gets_the_recording_in_vietnamese(llm):
    llm.store.add_api_key("groq", "a", "gsk_1")
    out, seen = run(llm, lambda r: httpx.Response(200, json={"text": " Mở YouTube "}))
    assert out == {"text": "Mở YouTube", "provider": "groq"}
    body = seen[0].content
    assert b"whisper-large-v3-turbo" in body and b"\r\n\r\nvi\r\n" in body and WAV in body
    assert seen[0].headers["authorization"] == "Bearer gsk_1"


def test_bad_key_falls_through_to_gemini(llm):
    llm.store.add_api_key("groq", "a", "gsk_1")
    llm.store.add_api_key("gemini", "b", "AIza1")

    def reply(r):
        if "groq" in r.url.host:
            return httpx.Response(401, text="bad key")
        assert base64.b64encode(WAV) in r.content and "key=" not in str(r.url)
        return httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": "nghĩ", "thought": True}, {"text": "Xin chào"}]}}]})
    out, _ = run(llm, reply)
    assert out == {"text": "Xin chào", "provider": "gemini"}


def test_reason_is_kept_when_every_key_fails(llm):
    llm.store.add_api_key("groq", "a", "gsk_1")
    llm.store.add_api_key("openai", "b", "sk_1")
    with pytest.raises(QuotaLimitError):
        run(llm, lambda r: httpx.Response(429 if "groq" in r.url.host else 401, text="rate limit"))


def test_no_usable_key(llm):
    llm.store.add_api_key("mistral", "a", "m1")
    with pytest.raises(NoApiKeyError):
        run(llm, lambda r: httpx.Response(200))
