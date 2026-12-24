"""Lỗi từ nguồn AI: báo dễ hiểu, không lộ nội dung thô, tạm dừng rồi chạy tiếp, mất mạng thì tự thử lại."""
import asyncio
import json
import time
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import httpx
import pytest

import ai_problems
import llm_providers
from llm_providers import NoApiKeyError, ProviderAuthError, QuotaLimitError, TransientServerError, _raise_for_provider_error
from test_agent_reliability import META, engine  # noqa: F401

RAW = '{"error": {"code": 429, "status": "RESOURCE_EXHAUSTED", "message": "Quota exceeded: GenerateRequestsPerDayPerProjectPerModel"}}'


def config(auto_rotate=True, **providers):
    return {"settings": {"auto_rotate_until_done": auto_rotate},
            "providers": {p: {"keys": [{"id": "k", "key": "x", "enabled": True, "status": st}]} for p, st in providers.items()}}


def tagged(exc, provider):
    exc.provider = provider
    return exc


@pytest.mark.parametrize("exc,kind", [
    (QuotaLimitError("gemini", RAW), "quota"),
    (tagged(ProviderAuthError(f"Gemini key không hợp lệ (401): {RAW}"), "gemini"), "auth"),
    (NoApiKeyError("Chưa có API key"), "no_key"),
    (tagged(httpx.ConnectError("[Errno 11001] getaddrinfo failed"), "groq"), "network"),
    (tagged(httpx.ReadTimeout(""), "groq"), "network"),
    (tagged(TransientServerError(f"Groq tạm quá tải (503): {RAW}"), "groq"), "busy"),
    (tagged(RuntimeError(f"Gemini HTTP 400: {RAW}"), "gemini"), "other"),
])
def test_every_ai_error_becomes_plain_words(exc, kind):
    p = ai_problems.describe(exc, config(gemini="ok"))
    assert p["kind"] == kind
    shown = p["title"] + p["body"]
    assert not any(bad in shown for bad in ("{", "RESOURCE", "Errno", "error", "—", "&"))


def test_other_bugs_are_not_blamed_on_the_ai():
    assert ai_problems.describe(KeyError("x"), config()) is None


def test_daily_gemini_quota_resets_at_midnight_pacific():
    noon_utc = 1766404800  # 22/12/2025 12:00 UTC, 04:00 ở Los Angeles
    p = ai_problems.describe(QuotaLimitError("gemini", RAW), config(), now=noon_utc)
    assert p["retry_at"] == (noon_utc + 20 * 3600) * 1000


def test_pacific_midnight_matches_the_real_timezone():
    zone = ZoneInfo("America/Los_Angeles")
    for hour in range(0, 24 * 366, 7):
        now = 1767225600 + hour * 3600
        here = datetime.fromtimestamp(now, zone)
        want = (here + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
        assert ai_problems.next_midnight("gemini", now) == want.timestamp(), here


def test_reset_time_comes_from_the_provider_or_stays_unknown():
    now = 1_000_000.0
    p = ai_problems.describe(QuotaLimitError("groq", "Rate limit. Please try again in 7m12s."), config(), now=now)
    assert p["retry_at"] == int((now + 432.5) * 1000)
    assert ai_problems.describe(QuotaLimitError("openai", "insufficient_quota"), config())["retry_at"] is None


def test_backup_only_offers_a_source_that_can_really_answer():
    err = QuotaLimitError("gemini", RAW)
    assert ai_problems.describe(err, config(False, gemini="quota_exceeded", groq="ok"))["backup"] == {"provider": "groq", "label": "Groq", "model": ""}
    assert ai_problems.describe(err, config(False, gemini="quota_exceeded", groq="invalid"))["backup"] is None
    # Tự đổi nguồn đang bật thì Groq đã được thử rồi.
    assert ai_problems.describe(err, config(True, gemini="quota_exceeded", groq="ok"))["backup"] is None


def run_with(engine, errors, during):  # noqa: F811
    events = []

    async def emit(e):
        events.append(e)

    async def complete(**_kw):
        if errors:
            raise errors.pop(0)
        return "ok", dict(META)
    engine.llm.complete = complete

    async def main():
        engine.status = "running"
        task = asyncio.create_task(engine._call_with_quota_pause("chat", "s", "u", emit))
        await during(engine, events)
        return await asyncio.wait_for(task, 5)
    return asyncio.run(main()), events


def test_bad_key_waits_for_a_new_one_then_continues(engine):  # noqa: F811
    async def fix(eng, events):
        await asyncio.sleep(0.05)
        assert eng.get_state()["problem"]["kind"] == "auth"
        eng.resume_after_quota()
    res, events = run_with(engine, [tagged(ProviderAuthError("401"), "groq")], fix)
    assert res["text"] == "ok"
    assert engine.get_state()["problem"] is None
    assert [e["type"] for e in events] == ["quota_paused", "status", "ai_recovered"]
    assert "401" not in json.dumps(events[0]["message"])


def test_lost_network_retries_by_itself(engine, monkeypatch):  # noqa: F811
    monkeypatch.setattr(ai_problems, "NETWORK_RETRY_SEC", (0.05, 0.05))

    async def nothing(_eng, _events):
        return None
    before = time.time()
    res, events = run_with(engine, [httpx.ConnectError("x"), httpx.ConnectError("x")], nothing)
    assert res["text"] == "ok"
    assert [e["problem"]["auto_retry_at"] >= int(before * 1000) for e in events if e["type"] == "quota_paused"] == [True, True]


def test_stop_while_waiting_ends_the_run(engine):  # noqa: F811
    async def stop(eng, _events):
        await asyncio.sleep(0.05)
        eng._stop_event.set()
        eng._resume_event.set()
    res, _ = run_with(engine, [QuotaLimitError("groq", "429")], stop)
    assert res is None


def test_http_errors_map_to_the_right_kind():
    for status, kind in ((429, "quota"), (401, "auth"), (503, "busy")):
        with pytest.raises(Exception) as e:
            _raise_for_provider_error("groq", "m", status, "{}")
        assert ai_problems.describe(tagged(e.value, "groq"), config())["kind"] == kind


def test_key_check_without_network_does_not_call_the_key_bad(monkeypatch):
    async def offline(*_a):
        raise httpx.ConnectError("getaddrinfo failed")
    monkeypatch.setattr(llm_providers, "fetch_provider_models_detailed", offline)
    res = asyncio.run(llm_providers.test_api_connection("groq", "k"))
    assert (res["ok"], res["status_hint"]) == (False, "busy")
