"""Agent không báo xong giả, dừng là dừng hẳn, không mất giờ khi chờ người dùng, xoay key ngay khi bị giới hạn."""
import asyncio
import json
import os
import sys
import time

import pytest

import computer_use
import llm_providers
from agent_engine import AgentEngine, _format_history, _parse_json
from config_store import ConfigStore
from llm_providers import MultiProviderLLM, QuotaLimitError, _extract_retry_after_sec
from mcp_manager import MCPManager
from test_rate_limit import calls, clock, make, sent  # noqa: F401

META = {"provider": "groq", "model": "m"}


async def _noemit(_event):
    return None


@pytest.fixture
def engine(tmp_path, monkeypatch):
    monkeypatch.setenv("APPDATA", str(tmp_path))
    store = ConfigStore()
    store.config["settings"]["step_delay_ms"] = 0
    return AgentEngine(store, MultiProviderLLM(store), MCPManager())


def script(engine, replies):
    """AI giả trả lần lượt từng câu; trả về danh sách tham số của mỗi lần hỏi."""
    asked = []

    async def fake(**kw):
        asked.append(kw)
        reply = replies[min(len(asked), len(replies)) - 1]
        return {"text": reply if isinstance(reply, str) else json.dumps(reply), "meta": dict(META)}
    engine._call_with_quota_pause = fake
    return asked


def run_cdp(engine, history=None):
    async def main():
        engine._deadline = time.time() + 99
        sid = engine.store.create_session()["id"]
        return await engine._run_browser_cdp_loop(sid, "việc", ["x"], "full_auto", history if history is not None else [], _noemit)
    return asyncio.run(main())


DONE = {"done": True, "final_answer": "Đây là câu trả lời cuối cùng đầy đủ."}
CUT = '{"thought":"ghi tep","done":false,"action":{"type":"write_file","path":"C:/a.txt","content":"dong 1 dong'


def test_next_step_sees_the_whole_file(engine, tmp_path):
    f = tmp_path / "a.txt"
    f.write_text("A" * 3000 + "CUOI_TEP", encoding="utf-8")
    asked = script(engine, [{"thought": "đọc", "action": {"type": "read_file", "path": str(f)}}, DONE])
    assert run_cdp(engine)["summary"] == DONE["final_answer"]
    assert "CUOI_TEP" in asked[1]["user_prompt"]


def test_history_keeps_only_the_latest_long_result_in_full():
    text = _format_history(["a" * 3000, "b" * 3000, "ngắn"], 5)
    assert text.count("a") < 500 and text.count("b") == 3000 and text.endswith("ngắn")


def test_cut_reply_is_asked_again_with_more_room(engine):
    asked = script(engine, [CUT, DONE])
    assert run_cdp(engine) == {"status": "done", "summary": DONE["final_answer"]}
    assert asked[1]["max_tokens"] > asked[0]["max_tokens"]
    assert "không phải JSON" in asked[1]["user_prompt"]


def test_always_broken_reply_is_not_reported_as_done(engine):
    asked = script(engine, [CUT])
    out = run_cdp(engine)
    assert out["status"] == "failed" and out["summary"].startswith("Chưa làm xong")
    assert len(asked) == 3


def test_json_with_raw_newlines_is_accepted():
    assert _parse_json('Đây:\n```json\n{"a": "dòng 1\ndòng 2",}\n```')["a"] == "dòng 1\ndòng 2"
    assert _parse_json("không có gì") is None


def _writes_later(marker, delay):
    """Lệnh mở thêm 1 chương trình con; chương trình con mới là thứ ghi tệp."""
    code = f"import time;time.sleep({delay});open(r'{marker}','w').close()"
    return f'"{sys.executable}" -c "{code}"' + ("" if os.name == "nt" else "; true")


def test_stop_kills_the_running_command(engine, tmp_path):
    marker = tmp_path / "van_chay.txt"
    engine.store.config["settings"]["orange_ask"] = False
    script(engine, [{"mode": "browser_cdp", "action": {"type": "run_command", "command": _writes_later(marker, 3)}}])

    async def main():
        await engine.start_run(engine.store.create_session()["id"], "x", _noemit, autonomy_mode="full_auto")
        await asyncio.sleep(1.5)
        assert engine.status == "running"
        await engine.stop()
        await asyncio.sleep(3)
    asyncio.run(main())
    assert engine.status == "idle" and not marker.exists()


def test_command_over_time_limit_is_killed(tmp_path, monkeypatch):
    monkeypatch.setattr(computer_use, "COMMAND_TIMEOUT_SEC", 0.5)
    marker = tmp_path / "van_chay.txt"
    with pytest.raises(TimeoutError):
        computer_use.execute_action({"type": "run_command", "command": _writes_later(marker, 2)})
    time.sleep(2.5)
    assert not marker.exists()


def test_command_output_is_unchanged():
    out = computer_use.execute_action({"type": "run_command", "command": "echo xin-chao"})
    assert out.startswith("exit=0") and "xin-chao" in out


def _run_until_approval(engine, wait, **kw):
    events = []

    async def emit(e):
        events.append(e)

    async def main():
        script(engine, [{"mode": "browser_cdp"}, {"action": {"type": "run_command", "command": "echo 1"}}, DONE])
        await engine.start_run(engine.store.create_session()["id"], "x", emit, time_limit_sec=2, autonomy_mode="approve_each", **kw)
        await asyncio.sleep(wait)
        status = engine.status
        if status == "awaiting_approval":
            engine.resolve_approval("allow_once")
            await asyncio.wait_for(engine._current_task, 10)
        await engine.stop()
        return status
    return asyncio.run(main()), events


def test_clock_stops_while_waiting_for_approval(engine):
    status, events = _run_until_approval(engine, 4)
    assert status == "awaiting_approval"
    assert any(e.get("content") == DONE["final_answer"] for e in events)


def test_unattended_schedule_still_times_out(engine):
    status, _events = _run_until_approval(engine, 4, unattended=True)
    assert status == "idle"


def test_clock_stops_while_waiting_for_a_new_key(engine):
    n = []

    async def complete(**_kw):
        n.append(1)
        if len(n) == 1:
            raise QuotaLimitError("groq", "429 per day")
        return "ok", dict(META)
    engine.llm.complete = complete

    async def main():
        engine.status, engine._deadline = "running", time.time() + 5
        before = engine._deadline
        task = asyncio.create_task(engine._call_with_quota_pause("chat", "s", "u", _noemit))
        await asyncio.sleep(0.5)
        engine.resume_after_quota()
        assert (await task)["text"] == "ok"
        return engine._deadline - before
    assert asyncio.run(main()) >= 0.45


@pytest.mark.parametrize("text,sec", [
    ("Please try again in 7m12s.", 432.5),
    ("Please try again in 1h2m3.5s", 3724),
    ("Please retry in 34.07s.", 34.57),
    ("try again in 450ms", 1.0),
    ('"retryDelay": "20s"', 20.5),
    ("Retry-After: 30", 30.5),
    ("try again in 5 minutes", 300.5),
    ("too many requests", 4.0),
])
def test_retry_after_units(text, sec):
    assert _extract_retry_after_sec(text, 4.0) == pytest.approx(sec)


@pytest.fixture
def limited(monkeypatch, clock):  # noqa: F811
    """Key -> thời điểm hết bị nhà cung cấp chặn."""
    until, tried = {}, []

    async def call(provider, api_key, **_kw):
        tried.append((api_key, clock.now))
        left = until.get(api_key, 0) - clock.now
        if left > 0:
            raise QuotaLimitError(provider, f"429 Rate limit reached. Please try again in {left:.1f}s")
        return "ok"
    monkeypatch.setattr(llm_providers, "_call_single_key", call)
    return until, tried


def test_limited_key_hands_over_at_once_and_rests(clock, limited):  # noqa: F811
    until, tried = limited
    llm, start = make(clock), clock.now
    until["Kq1"] = start + 30

    async def main():
        first = await calls(llm, 2)
        spent = clock.now - start
        clock.now = start + 31
        return first + await calls(llm, 1), spent
    metas, spent = asyncio.run(main())
    assert [m["key_id"] for m in metas] == ["g1", "g1", "q1"]
    assert spent < 5
    assert [k for k, _t in tried].count("Kq1") == 2  # không gọi lại key đang nghỉ


def test_all_keys_limited_waits_for_the_soonest(clock, limited):  # noqa: F811
    until, _tried = limited
    llm, start = make(clock), clock.now
    until.update(Kq1=start + 50, Kg1=start + 12, Kg2=start + 40)
    assert asyncio.run(calls(llm, 1))[0]["key_id"] == "g1"
    assert 12 <= clock.now - start < 16


def test_single_key_waits_and_retries(clock, limited):  # noqa: F811
    until, _tried = limited
    llm, start = make(clock, auto_rotate=False), clock.now
    until["Kq1"] = start + 40
    assert asyncio.run(calls(llm, 1))[0]["key_id"] == "q1"
    assert clock.now - start < 45


def test_long_block_reports_quota_instead_of_hanging(clock, limited):  # noqa: F811
    until, _tried = limited
    llm, start = make(clock), clock.now
    until.update({k: start + 3600 for k in ("Kq1", "Kg1", "Kg2")})
    with pytest.raises(QuotaLimitError):
        asyncio.run(calls(llm, 1))
    assert clock.now - start < 60
