"""Ba kịch bản trong yêu cầu của người dùng, đi từ tin nhắn tới kết quả, với AI giả và trang web giả."""
import asyncio
import json

import pytest

import agent_engine
import run_log
import ui_tree
from test_agent_reliability import DONE, engine  # noqa: F401
from test_job_brief import SCROLL, chat
from test_orange import decide
from test_safety import calm  # noqa: F401


def job(**fields):
    return {"calls": [{"tool": "run_ui_task", "mode": "browser_cdp", **fields}]}


def reply(text):
    return {"calls": [{"tool": "reply_chat", "message": text}]}


def last_card(engine):
    return next(m["card"] for m in reversed(engine.store._sessions[0]["messages"]) if m.get("card"))


# ---------------- 1. Hẹn giờ, báo 0 token, rồi hỏi về lỗi ----------------

def test_a_timed_job_reports_for_free_then_its_errors_are_answered(engine):
    async def refuse(*_a):
        raise RuntimeError("ô này bị khóa")
    engine.cdp.type_text = refuse
    broken = {"thought": "viết bình luận", "action": {"type": "cdp_type", "element_id": 9, "text": "Hay quá"}}
    turns = [
        ("lướt video trong 3 giây", job(stop_condition={"minutes": 0.05}), broken, SCROLL),
        ("vừa rồi gặp lỗi gì", {"calls": [{"tool": "read_run_log", "detail_level": "errors"}]}, reply("Bước 1 không viết được bình luận.")),
    ]
    asked, said, log = chat(engine, turns)
    assert said[0].startswith("Đã đủ 3 giây.") and "1 bước không thành công" in said[0]
    first, second = asked[-2:]
    assert "LẦN NÀY: Agent Chrome CDP" in asked[-3]["system_prompt"], "báo cáo không gọi AI"
    assert '"end": "time_up"' in first["user_prompt"] and '"steps_failed": 1' in first["user_prompt"]
    assert "NHẬT KÝ VIỆC GẦN NHẤT:" in second["user_prompt"] and "bước 1 Nhập văn bản vào ô #9 (7 ký tự) (hỏng): Lỗi Chrome CDP: ô này bị khóa" in second["user_prompt"]
    assert "Hay quá" not in first["user_prompt"] + second["user_prompt"], "thẻ và nhật ký không có chữ gõ hộ"
    assert said[-1] == "Bước 1 không viết được bình luận." and len([e for e in log if e["kind"] == "run"]) == 1, "câu hỏi không mở lượt chạy mới"


def test_waiting_for_approval_does_not_move_the_stop(engine, monkeypatch):
    """Chỉ nút Tạm dừng mới lùi giờ hẹn."""
    delete = {"action": {"type": "delete_file", "path": "khong-co.txt"}}
    _, said, _ = chat(engine, [("dọn tệp trong 2 giây", job(stop_condition={"minutes": 2 / 60}), delete)])
    assert said[-1].startswith("Đã đủ 2 giây.")


def test_only_the_pause_button_moves_the_stop(engine):
    async def main():
        engine.status, engine._active_chat_mode = "running", "agent"
        engine._start_clock(agent_engine.job_brief.StopRule(60))
        end = engine._deadline
        with engine._clock_held_for_user():
            await asyncio.sleep(0.05)
        assert engine._deadline == end
        await engine.pause()
        await asyncio.sleep(0.1)
        await engine.resume_user()
        assert engine._deadline > end and engine._paused_sec > 0
    asyncio.run(main())


# ---------------- 2. Đọc ba mục, kể lại, rồi "cái thứ 2" ----------------

def item(n):
    return {"thought": f"đã đọc bài {n}", "items": [{"title": f"Bài {n}", "where": "Báo Mới, mục Tin nóng", "note": f"Ý chính {n}"}]}


READ = ("đọc và tóm tắt 3 bài báo mới", job(report=True), {**item(1), **{"action": {"type": "cdp_scroll"}}}, {**item(2), "action": {"type": "cdp_scroll", "pixels": 900}}, {**item(3), **DONE})


def test_what_was_read_is_reported_and_the_second_one_can_be_picked_later(engine):
    wrote = []

    async def write(**kw):
        wrote.append(kw["user_prompt"])
        return "1. Bài 1\n2. Bài 2\n3. Bài 3", {"provider": "groq", "model": "m"}
    engine.llm.complete = write
    asked, said, log = chat(engine, [READ, ("quay lại cái thứ 2 lưu lại", job(goal="Mở Báo Mới, mục Tin nóng, tìm Bài 2 rồi lưu lại"), DONE)])
    assert said[0] == "1. Bài 1\n2. Bài 2\n3. Bài 3" and len(wrote) == 1 and '"title": "Bài 3"' in wrote[0]
    assert "Đã ghi lại: 1. Bài 1; 2. Bài 2" in asked[3]["user_prompt"] and '"items"' in asked[1]["user_prompt"]
    assert "Ý chính" not in json.dumps(log, ensure_ascii=False), "nhật ký không có nội dung đọc được"
    brain, step = asked[-2]["user_prompt"], asked[-1]["user_prompt"]
    assert '"n": 2, "title": "Bài 2", "where": "Báo Mới, mục Tin nóng"' in brain
    assert "tìm Bài 2 rồi lưu lại" in step and "đọc và tóm tắt 3 bài" not in step and "Ý chính" not in step


def test_when_the_report_cannot_be_written_the_items_are_still_shown(engine):
    async def broken(**_kw):
        raise RuntimeError("hết lượt")
    engine.llm.complete = broken
    _, said, _ = chat(engine, [READ])
    assert said[-1].startswith("1. Bài 1. Ý chính 1 (Báo Mới, mục Tin nóng)\n2. Bài 2.")


def test_a_report_of_a_job_that_got_stuck_says_so_first(engine):
    async def write(**_kw):
        return "1. Bài 1", {"provider": "groq", "model": "m"}
    engine.llm.complete = write
    stuck = {"new_mode": "abort_with_answer", "final_answer": "Trang báo không mở được nữa."}
    _, said, _ = chat(engine, [("tóm tắt 3 bài báo", job(report=True), {**item(1), **SCROLL}, SCROLL, SCROLL, stuck)], still=True)
    assert said[-1] == "Trang báo không mở được nữa.\n\n1. Bài 1" and last_card(engine)["end"] == "stuck"


# ---------------- 3. Soạn chưa gửi, sửa ý, rồi gửi ----------------

class Chat:
    """Trang nhắn tin với Nam: ô soạn giữ chữ đã nhập, nút Gửi hoặc phím Enter ghi lại chữ đã gửi."""

    def __init__(self, engine):
        self.box, self.sent = "", []
        engine._execute_cdp_or_local_action = self.run
        self.engine = engine

    def page(self):
        return {"title": "Tin nhắn", "url": "https://chat.vn/", "text": "Nam\nTin cũ", "elements": [
            {"id": 1, "tag": "textarea", "text": "Nhắn tin"}, {"id": 2, "tag": "button", "text": "Gửi"}]}

    def send(self):
        self.sent.append(self.box)
        self.box = ""

    async def run(self, action, **_kw):
        if action["type"] == "cdp_type":
            self.box = action["text"]
            if action.get("press_enter", True):
                self.send()
        elif action["type"] == "cdp_click" and action["element_id"] == 2:
            self.send()
        return "xong", self.page()


OPEN = {"action": {"type": "cdp_goto", "url": "https://chat.vn/"}}
SEND = {"action": {"type": "cdp_click", "element_id": 2}}


def write(text, **more):
    return {"action": {"type": "cdp_type", "element_id": 1, "text": text, **more}}


def test_a_draft_is_held_then_edited_then_sent_exactly(engine):
    web, cards = Chat(engine), decide(engine, "deny")
    asked, said, log = chat(engine, [
        ("soạn tin hẹn Nam họp mai, chưa gửi vội", job(draft_only=True, constraints=["chưa gửi"]), OPEN, write("Mai 9h họp nhé"), SEND),
        ("đổi thành 10h", reply("Mai 10h họp nhé")),
        ("ok gửi đi", job(goal="Gửi tin cho Nam", text="Mai 10h họp nhé", to="Nam", send=True), OPEN, write("Mai 10h họp nhé", press_enter=False), SEND, DONE),
    ])
    assert "chưa gửi đi" in said[0] and "Mai 9h họp nhé" in said[0]
    assert any('"draft": "Mai 9h họp nhé"' in a["user_prompt"] for a in asked), "bộ não có nguyên văn bản nháp"
    assert web.sent == ["Mai 10h họp nhé"] and not cards, "gửi luôn đúng bản đã sửa, chỉ một lần"
    assert "Mai 9h" not in json.dumps(log, ensure_ascii=False), "bản nháp không vào nhật ký"
    assert said[-1] == DONE["final_answer"]


def test_sending_with_enter_follows_the_same_rules(engine):
    web, cards = Chat(engine), decide(engine, "deny")
    chat(engine, [
        ("soạn tin cho Nam, đừng gửi", job(), OPEN, write("Chào Nam"), DONE),
        ("gửi đi", job(text="Chào Nam", to="Nam", send=True), OPEN, write("Chào Nam"), DONE),
    ])
    assert web.sent == ["Chào Nam"] and not cards


@pytest.mark.parametrize("said,to", [("gửi đi", "Lan"), ("để tôi nghĩ đã nhé", "Nam")])
def test_the_wrong_person_or_no_order_still_asks(engine, said, to):
    web, cards = Chat(engine), decide(engine, "deny")
    chat(engine, [
        ("soạn tin họp nhưng chưa gửi", job(), OPEN, write("Mai họp nhé"), DONE),
        (said, job(text="Mai họp nhé", to=to, send=True), OPEN, write("Mai họp nhé", press_enter=False), SEND, DONE),
    ])
    assert not web.sent and len(cards) == 1


def test_words_that_differ_are_typed_again_before_sending(engine):
    web, cards = Chat(engine), decide(engine, "deny")
    asked, *_ = chat(engine, [
        ("soạn tin họp nhưng chưa gửi", job(), OPEN, write("Mai 10h họp nhé"), DONE),
        ("gửi luôn đi", job(text="Mai 10h họp nhé", to="Nam", send=True), OPEN, write("Mai họp 10 giờ", press_enter=False), SEND,
         write("Mai 10h họp nhé", press_enter=False), SEND, DONE),
    ])
    assert web.sent == ["Mai 10h họp nhé"] and not cards
    assert any("Nhập lại đúng nguyên văn" in a["user_prompt"] for a in asked)


def test_a_send_order_with_no_draft_in_the_chat_still_asks(engine):
    web, cards = Chat(engine), decide(engine, "allow_once")
    chat(engine, [("gửi cho Nam: Chào Nam", job(text="Chào Nam", to="Nam", send=True), OPEN, write("Chào Nam", press_enter=False), SEND, DONE)])
    assert len(cards) == 1 and web.sent == ["Chào Nam"]


def test_scheduled_runs_never_send_without_asking(engine):
    web, cards = Chat(engine), decide(engine, "deny")
    chat(engine, [("gửi đi", job(text="Chào", to="Nam", send=True), OPEN, write("Chào", press_enter=False), SEND, DONE)], unattended=True)
    assert not web.sent and len(cards) == 1


def test_a_held_job_does_not_use_a_tool_that_sends(engine):
    called = []

    async def call(*a):
        called.append(a)
        return "xong"
    engine.mcp.call, engine.mcp.problem_with, engine.mcp.tier = call, lambda _a: "", lambda _a: "orange"
    mail = {"action": {"type": "mcp_call", "server": "gmail", "tool": "send_message", "arguments": {"to": "nam@x.vn", "body": "Mai họp lúc 9 giờ nhé Nam"}}}
    _, said, _ = chat(engine, [("soạn thư cho Nam, chưa gửi", job(), mail)])
    assert not called and "Mai họp lúc 9 giờ nhé Nam" in said[-1]
    assert last_card(engine)["end"] == "held" and run_log.read(engine.store._sessions[0]["id"]) == []


# ---------------- Cửa sổ Windows ----------------

def window(title, *names):
    return {"window": title, "program": "Zalo.exe", "elements": [
        {"id": 1, "role": "ô nhập", "name": "Nhập tin nhắn", "auto_id": "", "rect": [0, 0, 9, 9], "password": False, "focused": True},
        *({"id": i, "role": "nút", "name": n, "auto_id": "", "rect": [0, 0, 9, 9], "password": False, "focused": False} for i, n in enumerate(names, 2))]}


def test_a_windows_app_is_guarded_too(engine):
    async def ready(task, action, view, target=None):
        engine._task = task
        return (await engine._before_send(action, view=view, target=target))[0]
    zalo = window("Zalo", "Nam", "Gửi")
    box, button = zalo["elements"][0], zalo["elements"][2]
    order = agent_engine.orchestrator.UiTask(text="Chào Nam", to="Nam", send=True)
    typed = {"type": "type_text", "text": "Chào Nam"}

    async def main():
        hold = agent_engine.orchestrator.UiTask(hold=True)
        engine._mark_typed(typed, target=box)
        assert await ready(hold, {"type": "click"}, zalo, button) == "held"
        assert await ready(hold, {"type": "press_key", "key": "enter"}, window("Ứng dụng lạ")) == "held"
        assert await ready(order, {"type": "click"}, window("Zalo", "Lan", "Gửi"), button) == ""
        assert await ready(order, {"type": "click"}, zalo, button) == "go"
        assert await ready(order, {"type": "click"}, zalo, button) == "", "một lệnh chỉ gửi một lần"
        engine._sent = False
        engine._mark_typed(typed, target=box)  # dán thêm lần nữa thì chữ trong ô không còn đúng
        assert await ready(order, {"type": "click"}, zalo, button) == "again"
    asyncio.run(main())
    assert box["role"] in ui_tree.TYPABLE


def test_the_agreed_text_replaces_an_old_draft_in_the_box(engine, monkeypatch):
    done = []
    monkeypatch.setattr(agent_engine, "execute_action", lambda a, _c: done.append((a["type"], a.get("keys"))))
    engine._task = agent_engine.orchestrator.UiTask(text="Chào Nam")
    action = {"type": "type_text", "text": "Chào Nam", "px": 5, "py": 5}
    assert asyncio.run(engine._type_exactly(action)) == {"type": "type_text", "text": "Chào Nam"}
    assert done == [("click", None), ("hotkey", ["ctrl", "a"])]
    assert asyncio.run(engine._type_exactly({**action, "text": "Nam"}))["px"] == 5
