"""Nhiều phiên chạy song song, nhưng chỉ một phiên điều khiển máy tính."""
import asyncio

import pytest

from agent_engine import AgentEngine
from config_store import ConfigStore
from llm_providers import MultiProviderLLM, QuotaLimitError
from mcp.registry import McpRegistry
from run_pool import MAX_PARALLEL, RunPool

META = {"provider": "groq", "model": "m"}


@pytest.fixture
def pool(tmp_path, monkeypatch):
    monkeypatch.setenv("APPDATA", str(tmp_path))
    store, mcp = ConfigStore(), McpRegistry()
    llm = MultiProviderLLM(store)
    pool = RunPool(lambda: AgentEngine(store, llm, mcp))
    pool.store, pool.llm, pool.events = store, llm, []
    pool.gate = None

    async def complete(**kw):
        await pool.gate.wait()
        if kw.get("on_delta"):
            await kw["on_delta"]("xong")
        return "xong", dict(META)
    llm.complete = complete
    return pool


def play(pool, scenario):
    async def main():
        pool.gate = asyncio.Event()

        async def start(mode="chat"):
            sid = pool.store.create_session()["id"]
            ok = await pool.start_run(sid, "việc", emit, chat_mode=mode)
            await asyncio.sleep(0.05)
            return sid, ok

        async def emit(evt):
            pool.events.append(evt)

        async def finished(*sids):
            for _ in range(200):
                if set(sids) <= {e["session_id"] for e in pool.events if e["type"] == "run_finished"}:
                    return
                await asyncio.sleep(0.02)
            raise AssertionError(pool.events)
        await scenario(start, finished)
        await pool.stop("hết")
        await asyncio.sleep(0.05)
    asyncio.run(main())


def test_chats_run_side_by_side_and_events_say_which(pool):
    async def scenario(start, finished):
        (a, _), (b, _) = await start(), await start()
        assert {r["session_id"] for r in pool.get_state()["runs"]} == {a, b}
        pool.gate.set()
        await finished(a, b)
        assert pool.get_state()["runs"] == []
        assert all(e.get("session_id") in (a, b) for e in pool.events)
        for sid in (a, b):
            assert pool.store.get_session(sid)["messages"][-1]["content"].startswith("xong")
            assert pool.store.get_session(sid)["mode"] == "chat"
    play(pool, scenario)


def test_only_one_session_drives_the_computer(pool):
    async def scenario(start, _finished):
        (_a, first), (b, second), (_c, chat) = await start("agent"), await start("agent"), await start("chat")
        assert (first, second, chat) == (True, False, True)
        assert pool.events and any(e["type"] == "error" and e["busy"] and e["session_id"] == b for e in pool.events)
        assert pool.busy_reason(None) and not pool.busy_reason(None, "chat")
    play(pool, scenario)


def test_same_session_and_too_many_are_refused(pool):
    async def scenario(start, _finished):
        sids = [(await start())[0] for _ in range(MAX_PARALLEL)]
        assert "đang chạy dở" in pool.busy_reason(sids[0], "chat")
        assert (await start())[1] is False
    play(pool, scenario)


def test_stopping_one_leaves_the_others(pool):
    async def scenario(start, finished):
        (a, _), (b, _) = await start(), await start()
        await pool.stop("dừng", a)
        assert [r["session_id"] for r in pool.get_state()["runs"]] == [b]
        assert pool.was_stopped(a) and not pool.was_stopped(b)
        pool.gate.set()
        await finished(b)
    play(pool, scenario)


def test_new_key_wakes_every_waiting_session(pool):
    async def scenario(start, finished):
        pool.gate.set()
        good = pool.llm.complete

        async def empty(**_kw):
            raise QuotaLimitError("groq", "429")
        pool.llm.complete = empty
        (a, _), (b, _) = await start(), await start()
        assert {r["status"] for r in pool.get_state()["runs"]} == {"paused_quota"}
        pool.llm.complete = good
        await pool.resume(pool.events.append)
        await finished(a, b)
    play(pool, scenario)


def test_agent_can_start_again_right_after_stop(pool):
    async def scenario(start, _finished):
        a, _ = await start("agent")
        await pool.stop("dừng", a)
        b, ok = await start("agent")
        assert ok
        await asyncio.sleep(0.1)
        assert [r["session_id"] for r in pool.get_state()["runs"]] == [b]
    play(pool, scenario)
