"""Xoay model Gemini trong một key: máy chủ Google giả tính đúng hạn mức miễn phí theo từng model."""
import asyncio
import json
from datetime import datetime
from pathlib import Path

import httpx
import pytest

import fake_llm
import gemini_quota as gq
import llm_providers as lp
import voice_input
from config_store import ConfigStore
from fake_llm import key_entry
from test_llm_complete import Store
from test_rate_limit import Clock

DATA = json.loads((Path(__file__).parent / "gemini_quota.json").read_text(encoding="utf-8"))
MINUTE, DAY, NO_FREE, TOKENS = (e["body"] for e in DATA["errors"])


def at(text):
    return datetime.fromisoformat(text.replace("Z", "+00:00")).timestamp()


def test_table_matches_the_picture():
    assert [[m.id, m.tier, m.rpm, m.tpm, m.rpd] for m in gq.MODELS] == DATA["models"]


@pytest.mark.parametrize("case", DATA["ladder"], ids=lambda c: c["name"])
def test_ladder(case):
    spent = case.get("spent", {})
    got = gq.ladder(case["kind"], case["tokens"], lambda m: spent.get(m, 0), web=case.get("web", False))
    assert [list(x) for x in got] == case["want"]


@pytest.mark.parametrize("case", DATA["errors"], ids=lambda c: c["name"])
def test_reads_google_errors(case):
    assert gq.is_daily(case["body"]) is case["daily"]
    assert gq.retry_sec(case["body"]) == (pytest.approx(case["retry"]) if case["retry"] else None)


@pytest.mark.parametrize("case", DATA["midnight"], ids=lambda c: c["now"])
def test_day_resets_at_pacific_midnight(case):
    assert gq.pacific_day(at(case["now"])) == case["day"]
    assert gq.next_pacific_midnight(at(case["now"])) == at(case["next"])


def test_counts_survive_restart_and_reset_next_day(tmp_path):
    now = [at("2026-12-24T10:00:00Z")]
    q = gq.GeminiQuota(tmp_path / "q.json", lambda: now[0])
    q.succeeded("k", "gemini-helium")
    q.hit_limit("k", "gemini-3.8-flash", DAY)
    again = gq.GeminiQuota(tmp_path / "q.json", lambda: now[0])
    assert again.spent("k", "gemini-helium") == 1 and again.blocked_for("k", "gemini-3.8-flash") == 22 * 3600
    now[0] = at("2026-12-25T08:00:01Z")
    assert again.spent("k", "gemini-helium") == 0 and again.blocked_for("k", "gemini-3.8-flash") == 0
    (tmp_path / "q.json").write_text("[hỏng", encoding="utf-8")
    assert gq.GeminiQuota(tmp_path / "q.json").spent("k", "gemini-helium") == 0


def test_minute_wait_counts_requests_and_tokens():
    now = [1000.0]
    q = gq.GeminiQuota(now=lambda: now[0])
    for _ in range(5):
        assert q.minute_wait("k", "gemini-helium", 100) == 0
        q.note("k", "gemini-helium", 100)
        now[0] += 1
    assert q.minute_wait("k", "gemini-helium", 100) == pytest.approx(56)
    assert q.minute_wait("k", "gemini-3.8-flash", 100) == 0 == q.minute_wait("k2", "gemini-helium", 100)
    q.note("k", "gemma-4-31b-it", 9000)
    assert q.minute_wait("k", "gemma-4-31b-it", 7000) == 0
    assert q.minute_wait("k", "gemma-4-31b-it", 7001) == pytest.approx(61)


class Google:
    """Tính hạn mức theo dự án và từng model như bảng, trả đúng kiểu lỗi 429 của Google."""

    def __init__(self, clock):
        self.clock, self.log, self.refused = clock, [], []
        self.used = {}
        self.down, self.missing, self.day_out = set(), set(), set()
        self.bad_key_calls = None

    def __call__(self, request):
        path = request.url.path
        model = path.split("/models/")[-1].split(":")[0]
        key = request.url.params.get("key") or request.headers.get("x-goog-api-key")
        limits = gq.BY_ID.get(model)
        if self.bad_key_calls is not None:
            self.bad_key_calls.append(model)
            return httpx.Response(400, json={"error": {"message": "API key not valid. Please pass a valid API key.", "status": "INVALID_ARGUMENT"}})
        if model in self.missing or not limits:
            return httpx.Response(404, json={"error": {"code": 404, "message": f"models/{model} is not found for API version v1beta"}})
        if model in self.down:
            return httpx.Response(503, json={"error": {"code": 503, "message": "The model is overloaded.", "status": "UNAVAILABLE"}})
        times = self.used.setdefault((key, model), [])
        recent = [t for t in times if t > self.clock.now - 60]
        if len(times) >= limits.rpd or model in self.day_out:
            self.refused.append(model)
            return httpx.Response(429, text=DAY)
        if len(recent) >= limits.rpm:
            self.refused.append(model)
            return httpx.Response(429, text=MINUTE)
        times.append(self.clock.now)
        self.log.append(model)
        answer = {"candidates": [{"content": {"parts": [{"text": "xong"}]}}]}
        if ":stream" in path:
            return httpx.Response(200, text="data: " + json.dumps(answer) + "\n\n")
        return httpx.Response(200, json=answer)


@pytest.fixture
def clock(monkeypatch):
    c = Clock()
    c.now = at("2026-12-24T10:00:00Z")
    monkeypatch.setattr(lp.asyncio, "sleep", c.sleep)
    return c


@pytest.fixture
def google(clock, monkeypatch):
    server = Google(clock)
    for name, fn in fake_llm.REAL.items():
        monkeypatch.setattr(lp, name, fn)
    real = httpx.AsyncClient
    monkeypatch.setattr(lp.httpx, "AsyncClient", lambda **_kw: real(transport=httpx.MockTransport(server)))
    return server


def make(clock, keys=1, **settings):
    """Chỉ có key Gemini, không bật Chế độ Key API."""
    store = Store(enabled=False)
    store.config["providers"] = {"gemini": {"keys": [key_entry(f"g{i + 1}") for i in range(keys)], "cached_models": []}}
    for role in ("chat", "coordinator", "vision", "thinking"):
        store.config["model_roles"][role] = {"provider": "gemini", "model": gq.AUTO}
    store.config["settings"].update(settings)
    llm = lp.MultiProviderLLM(store)
    llm.limiter.clock = llm.gemini.now = lambda: clock.now
    return llm


async def ask(llm, n=1, role="chat", clock=None, **kw):
    """`clock`: mỗi câu cách nhau 3 giây, như lúc Agent chờ AI trả lời và thao tác."""
    out = []
    for i in range(n):
        out.append((await llm.complete(role, "s", f"câu {i}", **kw))[1]["model"])
        if clock:
            clock.now += 3
    return out


def test_one_key_runs_a_whole_day_of_agent_steps(clock, google):
    """400 bước Agent rồi 60 câu hỏi khó trên đúng 1 key: không lần nào lỗi, không lần nào bị Google từ chối."""
    llm = make(clock)
    steps = asyncio.run(ask(llm, 400, "vision", clock, image_base64="AA", json_example="{}"))
    assert set(steps) <= {"gemini-3.5-flash-lite", "gemini-3.1-flash-lite", "gemma-4-31b-it", "gemma-4-26b-a4b-it"}
    deep = asyncio.run(ask(llm, 60, "thinking", clock))
    assert deep.count("gemini-helium") + deep.count("gemini-3.8-flash") + deep.count("gemini-3.6-flash") >= 30
    assert google.refused == [] and len(google.log) == 460
    assert llm.store.config["providers"]["gemini"]["keys"][0]["status"] == "ok"


def test_model_out_for_the_day_does_not_kill_the_key(clock, google):
    llm = make(clock)
    google.day_out.add("gemini-helium")
    assert asyncio.run(ask(llm, 3)) == ["gemini-3.8-flash"] * 3
    assert google.refused == ["gemini-helium"]  # chỉ hỏi hụt đúng một lần
    assert llm.store.config["providers"]["gemini"]["keys"][0]["status"] == "ok"


def test_overloaded_and_missing_models_are_skipped(clock, google):
    llm = make(clock)
    google.down.add("gemini-helium")
    google.missing.add("gemini-3.8-flash")
    assert asyncio.run(ask(llm, 2)) == ["gemini-3.6-flash"] * 2
    google.down.clear()
    clock.now += gq.BUSY_SEC + 1
    assert asyncio.run(ask(llm)) == ["gemini-helium"]


def test_streaming_rotates_too(clock, google):
    google.day_out.add("gemini-helium")
    got = []

    async def on_delta(text):
        got.append(text)
    assert asyncio.run(ask(make(clock), on_delta=on_delta)) == ["gemini-3.8-flash"]
    assert got == ["xong"]


def test_next_key_before_gemma_and_whole_key_marked_only_when_everything_is_out(clock, google):
    llm = make(clock, keys=2)
    google.day_out.update(m.id for m in gq.MODELS if m.tier != "gemma")
    assert asyncio.run(ask(llm)) == ["gemma-4-31b-it"]
    assert google.refused == [m.id for m in gq.MODELS if m.tier != "gemma"] * 2
    google.day_out.update(gq.BY_ID)
    with pytest.raises(lp.QuotaLimitError) as err:
        asyncio.run(ask(llm))
    assert "PerDay" in str(err.value)
    keys = llm.store.config["providers"]["gemini"]["keys"]
    assert [k["status"] for k in keys] == ["quota_exceeded"] * 2
    calls = len(google.refused)
    with pytest.raises(lp.QuotaLimitError):
        asyncio.run(ask(llm))
    assert len(google.refused) == calls + 1  # đã biết hết lượt thì chỉ hỏi một lần để báo lỗi
    # Sang ngày mới theo giờ Google thì key tự chạy lại.
    google.day_out.clear()
    clock.now = at("2026-12-25T08:00:01Z")
    assert asyncio.run(ask(llm)) == ["gemini-helium"]
    assert {k["status"] for k in keys} == {"ok", "untested"}


def test_picked_model_goes_first_then_falls_back(clock, google):
    llm = make(clock)
    llm.store.config["model_roles"]["chat"] = {"provider": "gemini", "model": "gemini-3.1-flash-lite", "user_overridden": True}
    assert asyncio.run(ask(llm)) == ["gemini-3.1-flash-lite"]
    google.day_out.add("gemini-3.1-flash-lite")
    assert asyncio.run(ask(llm)) == ["gemini-helium"]


def test_rotation_off_keeps_the_key_but_still_changes_models(clock, google):
    llm = make(clock, keys=2, auto_rotate_until_done=False)
    llm.store.get_active_keys = lambda p: llm.store.config["providers"].get(p, {}).get("keys", [])[:1]
    google.day_out.update({"gemini-helium", "gemini-3.8-flash"})
    assert asyncio.run(ask(llm)) == ["gemini-3.6-flash"]
    llm.store.config["model_roles"]["chat"] = {"provider": "gemini", "model": "gemini-helium", "user_overridden": True}
    with pytest.raises(lp.QuotaLimitError):
        asyncio.run(ask(llm))


def test_paid_key_is_not_held_to_the_free_table(clock, google):
    llm = make(clock)
    llm.store.config["providers"]["gemini"]["keys"][0]["billing_tier"] = "paid"
    google.used = {}
    google.clock = type("C", (), {"now": 0})()  # máy chủ không tính theo phút
    llm.gemini._day, llm.gemini._spent = gq.pacific_day(clock.now), {"g1|gemini-helium": 500}
    google.used[("Kg1", "gemini-helium")] = []
    assert asyncio.run(ask(llm, 4)) == ["gemini-helium"] * 4


def test_wrong_key_is_tried_once(clock, google):
    google.bad_key_calls = []
    with pytest.raises(lp.ProviderAuthError):
        asyncio.run(ask(make(clock, auto_rotate_until_done=False)))
    assert len(google.bad_key_calls) == 1


def test_burst_of_parallel_steps_never_fails(clock, google):
    """5 nhánh Sub-Agent cùng gọi dồn trên 1 key: đổi model hoặc chờ, không lỗi, không bị từ chối."""
    llm = make(clock)

    async def main():
        return await asyncio.gather(*[ask(llm, 40, "coordinator", json_example="{}") for _ in range(5)])
    assert sum(len(x) for x in asyncio.run(main())) == 200
    assert google.refused == []


def test_search_quota_is_separate(clock, google):
    llm = make(clock)
    entry = llm.store.config["providers"]["gemini"]["keys"][0]
    assert llm.gemini_search_models(entry) == ["gemini-3.5-flash-lite", "gemini-3.1-flash-lite", "gemini-3.8-flash", "gemini-3.6-flash"]
    llm.note_gemini_search("g1", "gemini-3.5-flash-lite", 429, DAY)
    assert llm.gemini_search_models(entry)[0] == "gemini-3.1-flash-lite"
    assert llm.gemini.blocked_for("g1", "gemini-3.5-flash-lite") == 0


def test_voice_uses_another_model_of_the_same_key(clock, google):
    llm = make(clock)
    google.day_out.add("gemini-3.5-flash-lite")
    client = httpx.AsyncClient(transport=httpx.MockTransport(google))
    out = asyncio.run(voice_input.transcribe(llm, b"RIFF", client))
    assert out == {"text": "xong", "provider": "gemini"} and google.log == ["gemini-3.1-flash-lite"]


def test_connection_test_spares_the_strong_models():
    models = ["gemini-3.8-flash", "gemini-helium", "gemini-3.1-flash-lite", "gemma-4-31b-it"]
    assert lp._test_candidates("gemini", models)[:2] == ["gemini-3.1-flash-lite", "gemma-4-31b-it"]


def test_old_config_is_unpinned():
    cfg = {
        "providers": {"gemini": {"keys": [{"id": "a", "status": "quota_exceeded"}, {"id": "b", "status": "quota_exceeded", "quota_until": 9}]}},
        "model_roles": {
            "chat": {"provider": "gemini", "model": "gemini-2.5-flash"},
            "coder": {"provider": "gemini", "model": "gemini-3.8-flash", "user_overridden": True},
            "image_gen": {"provider": "gemini", "model": "gemini-2.5-flash-image"},
        },
    }
    assert ConfigStore._migrate_config(cfg)
    assert [r["model"] for r in cfg["model_roles"].values()] == [gq.AUTO, "gemini-3.8-flash", "gemini-2.5-flash-image"]
    assert [k["status"] for k in cfg["providers"]["gemini"]["keys"]] == ["untested", "quota_exceeded"]
