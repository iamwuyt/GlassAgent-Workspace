"""Giới hạn số lần gọi mỗi phút: chờ thay vì báo lỗi, chuyển key còn lượt, không vượt mức khi chạy song song."""
import asyncio

import pytest

import agent_engine
import fake_llm
import key_roles
import llm_providers
import rate_limiter
from fake_llm import key_entry
from llm_providers import MultiProviderLLM, QuotaLimitError
from test_llm_complete import Store


class Clock:
    """Đồng hồ giả: asyncio.sleep chỉ tua thời gian, vẫn xen kẽ các nhánh song song đúng thứ tự."""

    def __init__(self):
        self.now = 1000.0
        self.sleepers = []
        self.real_sleep = asyncio.sleep

    async def sleep(self, sec=0):
        wake = self.now + max(0.0, sec)
        self.sleepers.append(wake)
        try:
            while self.now < wake:
                for _ in range(20):  # cho các nhánh khác chạy tới chỗ chờ của chúng
                    await self.real_sleep(0)
                if min(self.sleepers) == wake:
                    self.now = max(self.now, wake)
        finally:
            self.sleepers.remove(wake)


@pytest.fixture
def clock(monkeypatch):
    c = Clock()
    monkeypatch.setattr(llm_providers.asyncio, "sleep", c.sleep)
    return c


@pytest.fixture
def sent(clock, monkeypatch):
    """[(key, thời điểm gửi)] của mọi lượt gọi."""
    out = []
    orig = fake_llm._reply

    def reply(provider, api_key, *a):
        out.append((api_key, clock.now))
        return orig(provider, api_key, *a)
    monkeypatch.setattr(fake_llm, "_reply", reply)
    return out


def make(clock, auto_rotate=True, **settings):
    llm = MultiProviderLLM(Store(auto_rotate=auto_rotate))
    llm.store.config["settings"].update(settings)
    llm.limiter.clock = llm.gemini.now = lambda: clock.now
    return llm


def max_in_60s(times):
    return max(sum(1 for t in times if a <= t < a + 60) for a in times)


async def calls(llm, n):
    return [(await llm.complete("chat", "s", f"câu {i}"))[1] for i in range(n)]


def test_waits_instead_of_failing_when_rotation_is_off(clock, sent):
    llm = make(clock, auto_rotate=False, coordinator_rpm=3)
    metas = asyncio.run(calls(llm, 7))
    assert [m["key_id"] for m in metas] == ["q1"] * 7
    assert max_in_60s([t for _k, t in sent]) == 3


def test_full_coordinator_hands_over_to_subagent_then_returns(clock, sent):
    llm = make(clock, coordinator_rpm=2)

    async def main():
        first = await calls(llm, 3)
        clock.now += 61
        return first + await calls(llm, 1)
    assert [m["key_id"] for m in asyncio.run(main())] == ["q1", "q1", "g1", "q1"]


def test_every_key_full_waits_for_the_soonest_and_reports(clock, sent):
    llm = make(clock, coordinator_rpm=1, subagents=[{"rpm": 1}, {"rpm": 1}])
    events = []

    async def main():
        async def hook(e):
            events.append(e)
        rate_limiter.set_wait_hook(hook)
        return await calls(llm, 4)
    metas = asyncio.run(main())
    assert [m["key_id"] for m in metas] == ["q1", "g1", "g2", "q1"]
    assert [e["state"] for e in events] == ["start", "end"]
    assert events[0]["rpm"] == 1 and events[0]["provider"] == "groq" and 0 < events[0]["wait_sec"] <= 61


def test_parallel_branches_never_exceed_any_limit(clock, sent):
    llm = make(clock, coordinator_rpm=2, reserve_rpm=2, subagents=[{"rpm": 4}, {"rpm": 3}])

    async def branch(i):
        tok = key_roles.set_subagent_slot(i)
        try:
            for _ in range(8):
                await llm.complete("coordinator", "s", "bước")
        finally:
            key_roles.reset_subagent_slot(tok)

    async def main():
        await asyncio.gather(*[branch(i) for i in range(5)])
    asyncio.run(main())
    assert len(sent) == 40
    limits = {"Kq1": 2, "Kg1": 4, "Kg2": 3}
    for key, rpm in limits.items():
        assert max_in_60s([t for k, t in sent if k == key]) <= rpm, key


def test_waits_for_good_key_rather_than_calling_exhausted_one(clock, sent):
    llm = make(clock, coordinator_rpm=1)
    for k in llm.store.config["providers"]["gemini"]["keys"]:
        k["status"] = "quota_exceeded"
    fake_llm.QUOTA_KEYS.update({"Kg1", "Kg2"})
    assert [m["key_id"] for m in asyncio.run(calls(llm, 2))] == ["q1", "q1"]
    assert {k for k, _t in sent} == {"Kq1"}


def test_new_limit_applies_while_waiting(clock, sent):
    llm = make(clock, auto_rotate=False, coordinator_rpm=1)

    async def main():
        await calls(llm, 1)
        task = asyncio.create_task(calls(llm, 1))
        await clock.sleep(5)
        llm.store.config["settings"]["coordinator_rpm"] = 0
        await task
    asyncio.run(main())
    assert sent[1][1] - sent[0][1] < 10


def test_hard_quota_error_still_raises(clock, sent):
    llm = make(clock, auto_rotate=False, coordinator_rpm=5)
    fake_llm.QUOTA_KEYS.add("Kq1")
    with pytest.raises(QuotaLimitError):
        asyncio.run(calls(llm, 1))


def test_slot_model_is_used_only_when_it_fits_the_job(clock, sent):
    llm = make(clock, subagents=[{"key": "gemini:g2", "model": "gemini-2.5-pro"}])
    llm.store.config["providers"]["groq"]["keys"].append(key_entry("q2"))
    llm.store.config["settings"]["subagents"].append({"key": "groq:q2", "model": "llama-3.1-8b-instant"})

    async def main(slot, **kw):
        key_roles.set_subagent_slot(slot)
        return (await llm.complete("chat", "s", "u", **kw))[1]
    assert asyncio.run(main(0))["model"] == "gemini-2.5-pro"
    assert asyncio.run(main(1))["model"] == "llama-3.1-8b-instant"
    # Ảnh: model chữ của Groq không đọc được ảnh nên dùng model dự phòng của hãng
    assert asyncio.run(main(1, image_base64="AA"))["model"] != "llama-3.1-8b-instant"


def test_resend_after_rejected_reasoning_counts_as_a_request(clock, monkeypatch):
    llm = make(clock, auto_rotate=False, coordinator_rpm=2)

    async def call_twice(provider, api_key, model, system_prompt, user_prompt, **_kw):
        await llm_providers._before_extra_request()
        return "ok"
    monkeypatch.setattr(llm_providers, "_call_single_key", call_twice)
    start = clock.now
    asyncio.run(calls(llm, 1))
    assert clock.now - start < 5
    asyncio.run(calls(llm, 1))
    assert clock.now - start >= 60


def test_agent_time_limit_stops_counting_while_waiting(monkeypatch):
    now = [5000.0]
    monkeypatch.setattr(agent_engine.time, "time", lambda: now[0])
    engine = object.__new__(agent_engine.AgentEngine)
    engine._stop_event = asyncio.Event()
    engine._pause_event = asyncio.Event()
    engine._paused_at, engine._hold_count, engine._deadline = 0.0, 0, 5300.0
    engine._time_limit_sec, engine._active_session_id, engine._active_chat_mode = 300, "s", "agent"
    engine.status, engine._problem, engine._log, engine._guard = "running", None, None, None
    msgs = []

    async def emit(e):
        msgs.append(e)

    async def main():
        hook = engine._make_rate_wait_hook(emit)
        start = {"state": "start", "provider": "groq", "key_label": "A", "rpm": 5, "wait_sec": 40}
        await hook(start)
        now[0] += 20
        await hook(start)  # nhánh thứ hai cùng chờ
        await engine.pause()
        now[0] += 20
        await hook({"state": "end"})
        await hook({"state": "end"})
        assert engine.get_state()["remaining_sec"] == 300  # vẫn đang tạm dừng
        now[0] += 10
        await engine.resume_user()
    asyncio.run(main())
    assert engine._deadline == 5350.0
    assert "5 lần gọi/phút" in msgs[0]["message"]


def test_no_time_limit_never_runs_out():
    engine = object.__new__(agent_engine.AgentEngine)
    engine._deadline, engine._paused_at, engine.status = 0.0, 0.0, "running"
    assert engine._remaining_sec() is None
    assert not engine._out_of_time()
    engine.status = "idle"
    assert engine._remaining_sec() == 0
    engine._deadline = agent_engine.time.time() - 1
    assert engine._out_of_time()
