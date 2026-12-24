"""Xoay model trong một key miễn phí: máy chủ Google, Groq, OpenRouter giả tính đúng hạn mức của từng hãng."""
import asyncio
import json
from datetime import datetime
from pathlib import Path

import httpx
import pytest

import fake_llm
import llm_providers as lp
import model_quota as mq
import voice_input
from config_store import ConfigStore
from fake_llm import key_entry
from test_llm_complete import Store
from test_rate_limit import Clock

DATA = json.loads((Path(__file__).parent / "model_quota.json").read_text(encoding="utf-8"))
MINUTE, DAY, NO_FREE, TOKENS, SEARCH_OUT = (e["body"] for e in DATA["errors"][:5])
GEMINI = mq.models_of("gemini")
AUTO = mq.AUTO["gemini"]


def at(text):
    return datetime.fromisoformat(text.replace("Z", "+00:00")).timestamp()


def test_table_matches_the_picture():
    assert [[m.provider, m.id, m.tier, m.rpm, m.tpm, m.rpd, m.vision] for m in mq.MODELS] == DATA["models"]


@pytest.mark.parametrize("case", DATA["ladder"], ids=lambda c: c["name"])
def test_ladder(case):
    spent = case.get("spent", {})
    got = mq.ladder(
        case["provider"], case["kind"], case["tokens"], lambda m: spent.get(m, 0), web=case.get("web", False), image=case.get("image", False),
    )
    assert [list(x) for x in got] == case["want"]


@pytest.mark.parametrize("case", DATA["chat"], ids=lambda c: (c["said"] or [""])[-1][:40])
def test_chat_difficulty(case):
    assert mq.chat_kind(case["said"], case["think"]) == case["want"]


@pytest.mark.parametrize("case", DATA["errors"], ids=lambda c: c["name"])
def test_reads_google_errors(case):
    assert mq.is_daily(case["body"]) is case["daily"] and mq.is_search_limit(case["body"]) is case["search"]
    assert mq.retry_sec(case["body"]) == (pytest.approx(case["retry"]) if case["retry"] else None)


@pytest.mark.parametrize("case", DATA["midnight"], ids=lambda c: c["provider"] + c["now"])
def test_day_resets_when_the_provider_says(case):
    assert mq.quota_day(case["provider"], at(case["now"])) == case["day"]
    assert mq.next_midnight(case["provider"], at(case["now"])) == at(case["next"])


@pytest.mark.parametrize("case", DATA["hits"], ids=lambda c: c["name"])
def test_who_rests_after_a_429(case):
    q = mq.ModelQuota(now=lambda: at(case["now"]))
    (q.hit_search if case.get("search") else q.hit_limit)(case["key"], case["model"], case["body"])
    assert {m: q.blocked_for(case["key"], m) for m in case["rest"]} == pytest.approx(case["rest"])
    assert q.key_out_for(case["key"]) == pytest.approx(case["out"])


def test_too_large_is_not_a_quota():
    assert [mq.is_too_large(body) for body, _want in DATA["too_large"]] == [want for _body, want in DATA["too_large"]]


def test_openrouter_counts_every_free_model_together():
    q = mq.ModelQuota(now=lambda: 1000.0)
    for m in mq.models_of("openrouter")[:4] * 5:
        q.note("openrouter:k", m.id, 10)
        q.succeeded("openrouter:k", m.id)
    assert q.spent("openrouter:k", mq.OPENROUTER_ANY) == 20 and q.minute_wait("openrouter:k", mq.OPENROUTER_ANY, 10) == 61
    assert q.spent("openrouter:k", "openai/gpt-4o-mini") == 0 == q.minute_wait("openrouter:k", "openai/gpt-4o-mini", 10)


def test_counts_survive_restart_and_reset_next_day(tmp_path):
    now = [at("2026-12-24T10:00:00Z")]
    q = mq.ModelQuota(tmp_path / "q.json", lambda: now[0])
    q.succeeded("gemini:k", "gemini-helium")
    q.hit_limit("gemini:k", "gemini-3.8-flash", DAY)
    again = mq.ModelQuota(tmp_path / "q.json", lambda: now[0])
    assert again.spent("gemini:k", "gemini-helium") == 1 and again.blocked_for("gemini:k", "gemini-3.8-flash") == 22 * 3600
    now[0] = at("2026-12-25T08:00:01Z")
    assert again.spent("gemini:k", "gemini-helium") == 0 and again.blocked_for("gemini:k", "gemini-3.8-flash") == 0
    (tmp_path / "q.json").write_text("[hỏng", encoding="utf-8")
    assert mq.ModelQuota(tmp_path / "q.json").spent("gemini:k", "gemini-helium") == 0


def test_minute_wait_counts_requests_and_tokens():
    now = [1000.0]
    q = mq.ModelQuota(now=lambda: now[0])
    for _ in range(5):
        assert q.minute_wait("gemini:k", "gemini-helium", 100) == 0
        q.note("gemini:k", "gemini-helium", 100)
        now[0] += 1
    assert q.minute_wait("gemini:k", "gemini-helium", 100) == pytest.approx(56)
    assert q.minute_wait("gemini:k", "gemini-3.8-flash", 100) == 0 == q.minute_wait("gemini:k2", "gemini-helium", 100)
    q.note("gemini:k", "gemma-4-31b-it", 9000)
    assert q.minute_wait("gemini:k", "gemma-4-31b-it", 7000) == 0
    assert q.minute_wait("gemini:k", "gemma-4-31b-it", 7001) == pytest.approx(61)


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
        limits = next((m for m in GEMINI if m.id == model), None)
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
        store.config["model_roles"][role] = {"provider": "gemini", "model": AUTO}
    store.config["settings"].update(settings)
    llm = lp.MultiProviderLLM(store)
    llm.limiter.clock = llm.quota.now = lambda: clock.now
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
    assert not {m.id for m in GEMINI if m.tier == "strong"} & set(steps)
    deep = asyncio.run(ask(llm, 60, "thinking", clock))
    assert {mq.tier_of("gemini", m) for m in deep} == {"strong"}
    assert google.refused == [] and len(google.log) == 460
    assert llm.store.config["providers"]["gemini"]["keys"][0]["status"] == "ok"


def test_model_out_for_the_day_does_not_kill_the_key(clock, google):
    llm = make(clock)
    google.day_out.add("gemini-helium")
    assert asyncio.run(ask(llm, 3)) == ["gemini-4-hydrogen"] * 3
    assert google.refused == ["gemini-helium"]  # chỉ hỏi hụt đúng một lần
    assert llm.store.config["providers"]["gemini"]["keys"][0]["status"] == "ok"


def test_overloaded_and_missing_models_are_skipped(clock, google):
    llm = make(clock)
    google.down.add("gemini-helium")
    google.missing.add("gemini-4-hydrogen")
    assert asyncio.run(ask(llm, 2)) == ["gemini-3.8-flash"] * 2
    google.down.clear()
    clock.now += mq.BUSY_SEC + 1
    assert asyncio.run(ask(llm)) == ["gemini-helium"]


def test_streaming_rotates_too(clock, google):
    google.day_out.add("gemini-helium")
    got = []

    async def on_delta(text):
        got.append(text)
    assert asyncio.run(ask(make(clock), on_delta=on_delta)) == ["gemini-4-hydrogen"]
    assert got == ["xong"]


def test_next_key_before_gemma_and_whole_key_marked_only_when_everything_is_out(clock, google):
    llm = make(clock, keys=2)
    google.day_out.update(m.id for m in GEMINI if m.tier != "small")
    assert asyncio.run(ask(llm)) == ["gemma-4-31b-it"]
    assert google.refused == [m.id for m in GEMINI if m.tier != "small"] * 2
    google.day_out.update(m.id for m in GEMINI)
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


def test_long_task_uses_gemma_then_flash_lite_each_minute(clock, google):
    """15 phút, 300 bước, một key: mỗi phút hết phần của hai Gemma thì Flash-Lite bấm tiếp, phút sau quay lại Gemma."""
    llm = make(clock, auto_rotate_until_done=False)
    llm.store.config["model_roles"]["coordinator"] = {"provider": "gemini", "model": "gemini-helium", "user_overridden": True}
    screen, used = "Nút Mua ngay ở giữa màn hình. " * 300, []
    for _ in range(300):
        used.append(asyncio.run(llm.complete(role="coordinator", system_prompt="s", user_prompt=screen, json_example="{}", kind=mq.TAP))[1]["model"])
        clock.now += 1.4
    assert google.refused == [] and set(used) <= {m.id for m in GEMINI if m.tier != "strong"}
    lite = [i for i, m in enumerate(used) if "lite" in m]
    assert used[0] == "gemma-4-31b-it" and "gemma-4-26b-a4b-it" in used[:lite[0]] and "gemma-4-31b-it" in used[lite[0]:]


def test_strong_model_is_saved_for_steps_only_on_free_keys(clock, google):
    llm = make(clock)
    llm.store.config["model_roles"]["chat"] = {"provider": "gemini", "model": "gemini-helium", "user_overridden": True}

    def first(kind):
        return asyncio.run(ask(llm, kind=kind))[0]
    assert [first(k) for k in (mq.TAP, mq.STEP, mq.PLAN, mq.DEEP, mq.CHAT)] == [
        "gemma-4-31b-it", "gemini-3.5-flash-lite", "gemini-3-flash-preview", "gemini-helium", "gemini-helium",
    ]
    llm.store.config["providers"]["gemini"]["keys"][0]["billing_tier"] = "paid"
    assert first(mq.TAP) == "gemini-helium"


def test_a_stuck_step_climbs_to_better_models(clock, google):
    llm, used = make(clock), []
    for _ in range(7):
        _text, meta = asyncio.run(llm.complete(role="coordinator", system_prompt="s", user_prompt="x", json_example="{}", kind=mq.TAP, avoid=mq.outgrown(used)))
        used.append(meta["model"])
    assert used == ["gemma-4-31b-it", "gemini-3.5-flash-lite", *mq.HARD_ORDER]
    assert mq.outgrown(["gemini-3.5-flash-lite"]) >= {"gemma-4-31b-it"}


def test_rotation_off_keeps_the_key_but_still_changes_models(clock, google):
    llm = make(clock, keys=2, auto_rotate_until_done=False)
    llm.store.get_active_keys = lambda p: llm.store.config["providers"].get(p, {}).get("keys", [])[:1]
    google.day_out.update({"gemini-helium", "gemini-4-hydrogen"})
    assert asyncio.run(ask(llm)) == ["gemini-3.8-flash"]
    llm.store.config["model_roles"]["chat"] = {"provider": "gemini", "model": "gemini-helium", "user_overridden": True}
    assert asyncio.run(ask(llm)) == ["gemini-3.8-flash"]


def test_paid_key_is_not_held_to_the_free_table(clock, google):
    llm = make(clock)
    llm.store.config["providers"]["gemini"]["keys"][0]["billing_tier"] = "paid"
    google.used = {}
    google.clock = type("C", (), {"now": 0})()  # máy chủ không tính theo phút
    llm.quota._spent = {"gemini:g1|gemini-helium": (mq.quota_day("gemini", clock.now), 500)}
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
    assert llm.gemini_search_models(entry)[:2] == ["gemini-2.5-flash-lite", "gemini-3.5-flash-lite"]
    llm.note_gemini_search("g1", "gemini-2.5-flash-lite", 404, "")  # key mới không có đời 2.5
    assert llm.gemini_search_models(entry)[0] == "gemini-3.5-flash-lite"
    llm.note_gemini_search("g1", "gemini-3.5-flash-lite", 429, SEARCH_OUT)
    assert llm.gemini_search_models(entry) == []  # đời mới không tìm được trên gói miễn phí thì thôi hỏi từng model
    assert llm.quota.blocked_for("gemini:g1", "gemini-3.5-flash-lite") == 0


class Compat:
    """Groq hoặc OpenRouter giả: `limit(model, các lượt đã nhận)` trả về lỗi hoặc None."""

    def __init__(self, limit=lambda model, log: None):
        self.limit, self.log, self.refused = limit, [], []

    def __call__(self, request):
        model = json.loads(request.content)["model"]
        bad = self.limit(model, self.log)
        if bad:
            self.refused.append(model)
            return httpx.Response(bad[0], json={"error": {"message": bad[1], "code": "rate_limit_exceeded" if bad[0] == 413 else bad[0]}})
        self.log.append(model)
        return httpx.Response(200, json={"choices": [{"message": {"role": "assistant", "content": "xong"}}]})


def compat(clock, monkeypatch, provider, limit, keys=1):
    server = Compat(limit)
    for name, fn in fake_llm.REAL.items():
        monkeypatch.setattr(lp, name, fn)
    real = httpx.AsyncClient
    monkeypatch.setattr(lp.httpx, "AsyncClient", lambda **_kw: real(transport=httpx.MockTransport(server)))
    llm = make(clock)
    llm.store.config["providers"] = {provider: {"keys": [key_entry(f"x{i + 1}") for i in range(keys)], "cached_models": []}}
    for role in ("chat", "coordinator", "vision", "thinking"):
        llm.store.config["model_roles"][role] = {"provider": provider, "model": mq.AUTO[provider]}
    return llm, server


def test_groq_key_keeps_working_when_one_model_is_out(clock, monkeypatch):
    day = next(h["body"] for h in DATA["hits"] if "ngày" in h["name"] and h["key"].startswith("groq"))
    llm, server = compat(clock, monkeypatch, "groq", lambda m, log: (429, json.loads(day)["error"]["message"]) if m == "openai/gpt-oss-120b" else None)
    assert asyncio.run(ask(llm, 3)) == ["qwen/qwen3.8-27b"] * 3
    assert server.refused == ["openai/gpt-oss-120b"]
    assert llm.store.config["providers"]["groq"]["keys"][0]["status"] == "ok"


def test_groq_spreads_a_busy_minute_over_its_models(clock, monkeypatch):
    llm, server = compat(clock, monkeypatch, "groq", lambda m, log: None)
    started = clock.now
    assert len(set(asyncio.run(ask(llm, 18, "coordinator", json_example="{}")))) == 3
    assert clock.now - started < 60  # một model thì phải mất gần hai phút


def test_groq_table_only_picks_the_model_and_never_makes_the_user_wait(clock, monkeypatch):
    llm, server = compat(clock, monkeypatch, "groq", lambda m, log: None)
    for m in mq.models_of("groq"):  # đã dùng gần hết token trong phút này
        llm.quota.note("groq:x1", m.id, 7000)
    started = clock.now
    assert asyncio.run(ask(llm))
    assert clock.now - started < 5  # key trả tiền có hạn mức cao hơn bảng; hết thật thì Groq báo 429 kèm số giây


def test_groq_question_too_long_is_not_repeated_on_every_model(clock, monkeypatch):
    big = json.loads(DATA["too_large"][0][0])["error"]["message"]
    llm, server = compat(clock, monkeypatch, "groq", lambda m, log: (413, big))
    with pytest.raises(lp.QuotaLimitError):
        asyncio.run(ask(llm))
    assert server.refused == ["openai/gpt-oss-120b"]
    assert llm.quota.key_out_for("groq:x1") == 0


def test_groq_agent_follows_its_own_order(clock, monkeypatch):
    llm, _server = compat(clock, monkeypatch, "groq", lambda m, log: None)
    llm.store.config["model_roles"]["coordinator"] = {"provider": "groq", "model": "openai/gpt-oss-120b", "user_overridden": True}
    assert asyncio.run(ask(llm, 1, "coordinator", kind=mq.PLAN)) == ["openai/gpt-oss-120b"]
    assert asyncio.run(ask(llm, 1, "vision", kind=mq.STEP, image_base64="AA")) == ["qwen/qwen3.8-27b"]
    clock.now += 61
    llm.quota.note("groq:x1", "openai/gpt-oss-20b", 4000)
    assert asyncio.run(ask(llm, 1, "coordinator", kind=mq.TAP)) == ["openai/gpt-oss-20b"]
    llm.quota.note("groq:x1", "openai/gpt-oss-20b", 4000)  # hết token phút này
    assert asyncio.run(ask(llm, 1, "coordinator", kind=mq.TAP)) == ["openai/gpt-oss-120b"]
    clock.now += 61
    assert asyncio.run(ask(llm, 1, "coordinator", kind=mq.TAP)) == ["openai/gpt-oss-20b"]


def test_lead_provider_follows_the_key_roles(clock, google):
    llm = make(clock)
    assert llm.lead_provider("coordinator") == "gemini"
    llm.store.config["providers"]["groq"] = {"keys": [key_entry("x1")]}
    llm.store.config["model_roles"]["coordinator"] = {"provider": "groq", "model": "groq-auto"}
    assert llm.lead_provider("coordinator") == "groq" and llm.lead_provider("vision") == "gemini"
    llm.store.config["providers"].pop("gemini")
    assert llm.lead_provider("vision") == "groq"


def test_groq_picture_goes_to_the_model_that_sees(clock, monkeypatch):
    llm, _server = compat(clock, monkeypatch, "groq", lambda m, log: None)
    assert asyncio.run(ask(llm, 1, "vision", image_base64="AA")) == ["qwen/qwen3.8-27b"]


def test_openrouter_changes_model_when_one_is_jammed_and_stops_when_the_account_is_out(clock, monkeypatch):
    def limit(model, log):
        if len(log) >= 3:
            return 429, "Rate limit exceeded: free-models-per-day. Add 10 credits to unlock 1000 free model requests per day"
        if model == "z-ai/glm-5.3:free":
            return 404, "No endpoints found for z-ai/glm-5.3:free."
        if model.startswith("nvidia/nemotron-3-ultra"):
            return 429, "Provider returned error: temporarily rate-limited upstream"
    llm, server = compat(clock, monkeypatch, "openrouter", limit)
    assert asyncio.run(ask(llm, 3)) == ["nvidia/nemotron-3.5-super-vl:free"] * 3
    server.refused.clear()
    with pytest.raises(lp.QuotaLimitError):
        asyncio.run(ask(llm))
    assert len(server.refused) == 1  # hết lượt của cả tài khoản thì không gọi hụt từng model
    key = llm.store.config["providers"]["openrouter"]["keys"][0]
    assert key["status"] == "quota_exceeded" and key["quota_until"] == at("2026-12-25T00:00:00Z")


def test_openrouter_only_offers_models_still_listed(clock, monkeypatch):
    llm, _server = compat(clock, monkeypatch, "openrouter", lambda m, log: None)
    llm.store.config["providers"]["openrouter"]["free_models"] = ["google/gemma-4-31b-it:free", "moi/model:free"]
    assert asyncio.run(ask(llm)) == ["google/gemma-4-31b-it:free"]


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
            "coordinator": {"provider": "groq", "model": "openai/gpt-oss-120b"},
        },
    }
    assert ConfigStore._migrate_config(cfg)
    assert [r["model"] for r in cfg["model_roles"].values()] == [AUTO, "gemini-3.8-flash", "gemini-2.5-flash-image", "groq-auto"]
    assert [k["status"] for k in cfg["providers"]["gemini"]["keys"]] == ["untested", "quota_exceeded"]
