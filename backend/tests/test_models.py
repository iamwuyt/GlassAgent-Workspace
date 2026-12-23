"""Model mặc định còn sống, đổi tên model đã ngừng, và thử key không báo oan khi một model đã ngừng."""
import asyncio
import json

import httpx
import pytest

import config_store
import fake_llm
import llm_providers as lp

DEAD = {"llama-3.3-70b-versatile", "llama-3.1-8b-instant", "meta-llama/llama-4-scout-17b-16e-instruct", "claude-3-5-haiku-20241022",
        "claude-sonnet-4-20250514", "claude-sonnet-4-5", "claude-opus-4-1", "deepseek-chat", "deepseek-reasoner", "gemini-2.0-flash"}


def server(monkeypatch, handler):
    """Mọi lời gọi mạng đi vào `handler`, trả về danh sách model đã được thử."""
    tried = []
    real = httpx.AsyncClient

    def handle(req):
        if req.method == "POST":
            tried.append(json.loads(req.content)["model"])
        return handler(req, tried)
    for name, fn in fake_llm.REAL.items():
        monkeypatch.setattr(lp, name, fn)
    monkeypatch.setattr(lp.httpx, "AsyncClient", lambda **kw: real(transport=httpx.MockTransport(handle)))
    return tried


def models(*ids):
    return httpx.Response(200, json={"data": [{"id": i} for i in ids]})


GONE = httpx.Response(404, json={"error": {"message": "The model has been decommissioned"}})
OK = {"choices": [{"message": {"content": "OK"}}]}


def test_defaults_name_no_retired_model():
    cfg = config_store.DEFAULT_CONFIG
    used = {m for p in cfg["providers"].values() for f in ("cached_models", "free_models") for m in p.get(f, [])}
    used |= {r["model"] for r in cfg["model_roles"].values()}
    used |= {m for roles in lp.DEFAULT_FALLBACK_MODELS.values() for m in roles.values()} | set(lp.ANTHROPIC_FALLBACK_MODELS)
    assert not used & DEAD
    assert not set(config_store.DEPRECATED_MODEL_MAP.values()) & DEAD


def test_saved_config_moves_off_retired_models():
    cfg = {
        "model_roles": {"chat": {"provider": "groq", "model": "llama-3.3-70b-versatile", "user_overridden": True}},
        "providers": {"anthropic": {"tested_model": "claude-3-5-haiku-20241022", "cached_models": ["claude-sonnet-4-5", "claude-sonnet-4-20250514"]}},
        "settings": {"autonomy_mode": "full_auto", "subagents": [{"key": "groq:q2", "model": "llama-3.1-8b-instant"}, {"key": "", "model": ""}]},
    }
    assert config_store.ConfigStore._migrate_config(cfg)
    assert cfg["model_roles"]["chat"]["model"] == "openai/gpt-oss-120b"
    assert cfg["providers"]["anthropic"] == {"tested_model": "claude-haiku-5-5", "cached_models": ["claude-sonnet-5-6"]}
    assert cfg["settings"]["subagents"][0]["model"] == "openai/gpt-oss-20b"
    assert not config_store.ConfigStore._migrate_config(cfg)


@pytest.mark.parametrize("status", [404, 400, 403])
def test_key_is_good_when_only_the_default_model_is_gone(monkeypatch, status):
    def handler(req, tried):
        if req.method == "GET":
            return models("a-new-model", "openai/gpt-oss-120b", "whisper-large-v3")
        return httpx.Response(status, json={"error": {"message": "model gone"}}) if tried[-1] == "openai/gpt-oss-120b" else httpx.Response(200, json=OK)
    tried = server(monkeypatch, handler)
    res = asyncio.run(lp.test_api_connection("groq", "k"))
    assert res["ok"] and res["model_tested"] == "a-new-model" and tried == ["openai/gpt-oss-120b", "a-new-model"]


def test_model_the_user_picked_is_gone(monkeypatch):
    tried = server(monkeypatch, lambda req, t: models("openai/gpt-oss-20b", "openai/gpt-oss-120b") if req.method == "GET"
                   else GONE if t[-1] == "llama-cu" else httpx.Response(200, json=OK))
    res = asyncio.run(lp.test_api_connection("groq", "k", "llama-cu"))
    assert res["ok"] and "llama-cu" in res["warning"] and tried == ["llama-cu", "openai/gpt-oss-120b"]


def test_every_model_gone_does_not_mark_the_key_bad(monkeypatch):
    tried = server(monkeypatch, lambda req, t: models(*"abcdefgh") if req.method == "GET" else GONE)
    res = asyncio.run(lp.test_api_connection("groq", "k"))
    assert (res["ok"], res["status_hint"], len(tried)) == (False, "busy", lp.MAX_TEST_MODELS)


def test_bad_key_is_still_reported_at_once(monkeypatch):
    tried = server(monkeypatch, lambda req, t: models("a", "b") if req.method == "GET" else httpx.Response(401, text="bad key"))
    res = asyncio.run(lp.test_api_connection("openrouter", "k"))
    assert (res["ok"], res["status_hint"], len(tried)) == (False, "invalid", 1)


def test_claude_request_has_no_temperature(monkeypatch):
    sent = []

    def handler(req, _tried):
        if req.method == "GET":
            return models("claude-haiku-5-5", "claude-sonnet-5-6")
        sent.append(json.loads(req.content))
        if "temperature" in sent[-1]:
            return httpx.Response(400, json={"error": {"message": "temperature is not supported"}})
        return httpx.Response(200, json={"content": [{"type": "thinking", "thinking": ""}, {"type": "text", "text": "OK"}]})
    server(monkeypatch, handler)
    res = asyncio.run(lp.test_api_connection("anthropic", "k"))
    assert res["ok"] and res["model_tested"] == "claude-haiku-5-5" and len(sent) == 1
    assert sent[0]["output_config"] == {"effort": "medium"} and sent[0]["max_tokens"] > 1000
    assert lp._anthropic_params("claude-haiku-4-5", 100) == {"max_tokens": 100}
    assert lp._anthropic_params("claude-sonnet-4-20250514", 100) == {"max_tokens": 100}


def test_deepseek_thinks_only_when_asked():
    assert lp._openai_compat_params("deepseek", "deepseek-flash", 100)["thinking"] == {"type": "disabled"}
    pro = lp._openai_compat_params("deepseek", "deepseek-v4-pro", 100)
    assert pro["thinking"] == {"type": "enabled"} and pro["max_tokens"] > 1000
