"""Nhật ký từng bước: đủ để tìm lỗi, không giữ thứ riêng tư, không phình mãi."""
import asyncio

import run_log
from test_agent_reliability import DONE, engine, script  # noqa: F401


def play(engine, actions, decisions, autonomy="approve_each"):
    """Chạy một lượt Agent thật với AI giả; trả về các sự kiện và nhật ký đã lưu."""
    events, answers = [], iter(decisions)
    script(engine, [{"mode": "browser_cdp", "plan": ["x"]}, *[{"thought": "nghĩ", "action": a} for a in actions], DONE])

    async def main():
        sid = engine.store.create_session()["id"]

        async def emit(evt):
            events.append(evt)
            if evt["type"] == "approval_required":
                asyncio.get_running_loop().call_soon(engine.resolve_approval, next(answers))
        await engine.start_run(sid, "Soạn báo cáo", emit, autonomy_mode=autonomy)
        await asyncio.wait_for(engine._current_task, 15)
        return sid
    sid = asyncio.run(main())
    return events, run_log.read(sid), sid


def test_each_step_has_tier_time_and_result(engine, tmp_path):
    note = tmp_path / "a.txt"
    note.write_text("nội dung", encoding="utf-8")
    events, log, _ = play(engine, [
        {"type": "wait", "seconds": 0},
        {"type": "read_file", "path": str(note)},
        {"type": "delete_file", "path": str(note)},
        {"type": "read_file", "path": str(tmp_path / "khong_co.txt")},
    ], ["allow_once", "deny", "allow_once"])
    assert [e["kind"] for e in log] == ["run", "step", "step", "step", "step", "end"]
    assert log[0]["title"] == "Soạn báo cáo"
    steps = log[1:5]
    assert [(s["n"], s["tier"], s["status"]) for s in steps[:3]] == [(1, "green", "ok"), (2, "orange", "ok"), (3, "orange", "denied")]
    assert steps[1]["detail"]["path"] == str(note) and steps[1]["ms"] >= 0 and "nội dung" in steps[1]["result"]
    assert log[-1]["status"] == "done" and log[-1]["steps"] == 4
    assert [x for e in events if e["type"] == "log_added" for x in e["entries"]] == log
    assert note.exists()


def test_run_without_any_step_leaves_no_log(engine):
    script(engine, [{"mode": "direct", "direct_reply": "Chào bạn, mình giúp gì được?", "plan": []}])

    async def main():
        sid = engine.store.create_session()["id"]

        async def emit(_e):
            return None
        await engine.start_run(sid, "chào", emit)
        await asyncio.wait_for(engine._current_task, 15)
        return sid
    assert run_log.read(asyncio.run(main())) == []


def test_typed_text_and_url_tokens_are_not_kept(engine):
    log = run_log.RunLog("s1", "đăng nhập")
    log.step("orange", "ok", action={"type": "cdp_type", "element_id": 7, "text": "MatKhau123"}, thought="gõ MatKhau123", result="đã gõ MatKhau123")
    log.step("green", "ok", action={"type": "cdp_goto", "url": "https://a.vn/x?token=BI_MAT#k"})
    log.step("orange", "ok", action={"type": "click", "x": 500, "y": 123})
    raw = run_log._path("s1").read_text(encoding="utf-8")
    assert "MatKhau123" not in raw and "BI_MAT" not in raw
    entries = run_log.read("s1")
    assert entries[1]["title"] == "Nhập văn bản vào ô #7 (10 ký tự)"
    assert entries[2]["detail"]["url"] == "https://a.vn/x"
    assert entries[3]["detail"] == {"x": 0.5, "y": 0.123}


def test_log_is_trimmed_and_stays_inside_its_folder(engine, monkeypatch):
    monkeypatch.setattr(run_log, "MAX_LINES", 10)
    monkeypatch.setattr(run_log, "KEEP_LINES", 4)
    for _ in range(6):
        log = run_log.RunLog("../../x", "việc")
        log.step("green", "ok", title="một")
        log.end("done")
    assert run_log._path("../../x").parent.name == "run_logs"
    assert len(run_log.read("../../x")) <= 13
    with run_log._path("../../x").open("a", encoding="utf-8") as f:
        f.write('{"kind": "st')  # máy tắt lúc đang ghi
    assert run_log.read("../../x")[-1]["kind"] == "end"
    run_log.delete("../../x")
    assert run_log.read("../../x") == []
