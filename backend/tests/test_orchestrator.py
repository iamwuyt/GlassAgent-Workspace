"""Bộ não đọc câu trả lời của AI, giữ điều AI không được tự quyết, và gói cuộc trò chuyện cho gọn."""
import json

import pytest

import agent_engine
import context_packer as cp
import orchestrator
import safety
from job_brief import StopRule
from orchestrator import UiTask
from test_agent_reliability import DONE, engine, script  # noqa: F401
from test_job_brief import chat
from test_safety import calm  # noqa: F401


def task(said, before=(), card=None, **fields):
    calls, _ = orchestrator.parse({"calls": [{"tool": "run_ui_task", **fields}]})
    return orchestrator.settle(calls[0], said, before, card)


@pytest.mark.parametrize("said,stop,want", [
    ("lướt TikTok và thả tim giống người thật, chạy trong 10 phút", {"minutes": 10}, StopRule(600)),
    ("nghe nhạc nửa tiếng", {"minutes": 30}, StopRule(1800)),
    ("đọc báo tới 9 giờ thì thôi", {"minutes": "45"}, StopRule(2700)),
    ("xóa mười ảnh mờ gần nhất", {"count": 10, "unit": "ảnh"}, StopRule(0, 10, "ảnh")),
    ("lướt 5 phút hoặc đủ 8 bài thì dừng", {"minutes": 5, "count": 8, "unit": "bài"}, StopRule(300, 8, "bài")),
    ("tìm quán phở rồi gửi địa chỉ cho Nam", {"minutes": 0, "count": 0, "unit": ""}, StopRule()),
    ("mở lịch", None, StopRule()),
])
def test_different_kinds_of_jobs(said, stop, want):
    assert task(said, stop_condition=stop).rule == want


def test_ai_cannot_invent_limits():
    four = {"goal": "Lướt tiếp", "stop_condition": {"minutes": 4}}
    assert task("lướt tiếp đi", **four).rule == StopRule()
    assert task("làm tiếp đi", [{"role": "user", "content": "lướt 10 phút"}], **four).rule.seconds == 240
    assert task("làm tiếp đi", card={"stop": {"minutes": 10}}, **four).rule.seconds == 240


def test_only_the_user_can_order_a_send():
    send, card = {"text": "Chào Nam", "to": "Nam", "send": True}, {"draft": "Chào"}
    for said in ("gửi đi", "ok gửi luôn nhé", "Đăng đi", "gui di", "send it"):
        assert task(said, card=card, **send).send, said
    for said in ("ok", "đừng gửi", "khoan hãy gửi", "chưa cần gửi vội", "gửi chưa?", "đã gửi chưa", "đang làm gì đó"):
        assert not task(said, card=card, **send).send, said
    assert not task("gửi đi", **send).send and not task("gửi đi", card=card, send=True).send
    assert not orchestrator.unattended(task("gửi đi", card=card, **send)).send


def test_not_sending_is_kept_even_when_ai_forgets():
    for said in ("soạn tin cho mẹ nhưng đừng gửi", "viết bài chưa đăng vội", "soan tin cho Nam, chua gui"):
        assert task(said).hold, said
    assert task("xem tin rồi soạn câu trả lời", constraints=["không được gửi tin"]).hold
    for said in ("gửi tin cho mẹ", "đang rảnh, mở nhạc đi", "không mở được Zalo, thử lại"):
        assert not task(said).hold, said


def test_answers_from_many_models_are_read():
    def tools(data):
        return [c["tool"] for c in orchestrator.parse(data)[0]]
    assert tools({"tool": "search_web", "query": "giá vàng"}) == ["search_web"]
    assert tools({"mode": "direct", "direct_reply": "Chào"}) == ["reply_chat"]
    assert tools({"mode": "browser_cdp", "plan": ["x"]}) == ["run_ui_task"]
    assert tools({"calls": [{"tool": "run_ui_task"}, {"tool": "ask_user", "question": "Gửi ai?"}]}) == ["ask_user"]
    assert orchestrator.parse({"calls": [{"tool": "reply_chat", "message": "a"}], "memo": "a\nb\n\nc\nd"})[1] == "a\nb\nc"
    for bad in (None, [], "x", {"calls": []}, {"calls": [{"tool": "xóa máy"}, "x"]}, {"calls": [{"tool": "reply_chat", "message": " "}]}):
        assert tools(bad) == [], bad


def test_the_job_keeps_the_users_words_and_the_agreed_text():
    assert UiTask().prompt("mở Zalo") == "mở Zalo"
    assert UiTask(goal="Gửi tin cho Nam", limits=("không gọi điện",), until="đã gửi", text="Mai  10h\nhọp nhé", to="Nam").prompt("gửi đi") == (
        "gửi đi\nHiểu theo cuộc trò chuyện: Gửi tin cho Nam\nXong khi: đã gửi\nKhông được làm: không gọi điện\n"
        "Nội dung phải nhập đúng nguyên văn, gửi tới Nam:\nMai  10h\nhọp nhé")
    assert "không bấm Gửi" in UiTask(hold=True).prompt("soạn tin")


def test_the_brain_looks_things_up_then_answers(engine):
    async def found(query, _n):
        return f"[Nguồn 1] {query}: 90 triệu"
    engine._search_web = found
    asked, said, _ = chat(engine, [("giá vàng hôm nay", {"calls": [{"tool": "search_web", "query": "giá vàng SJC"}]}, {"calls": [{"tool": "reply_chat", "message": "Khoảng 90 triệu."}]})])
    assert "[Nguồn 1] giá vàng SJC: 90 triệu" in asked[1]["user_prompt"] and said == ["Khoảng 90 triệu."]


def test_the_brain_cannot_look_things_up_forever(engine):
    async def nothing(*_a):
        return ""
    engine._search_web = nothing
    asked, said, _ = chat(engine, [("giá vàng", {"calls": [{"tool": "search_web", "query": "giá vàng"}]})])
    assert len(asked) == 3 and "không tra thêm" in asked[-1]["user_prompt"] and "đã tra 3 lần" in said[-1]


def test_a_spoken_line_and_a_job_can_come_together(engine):
    _, said, _ = chat(engine, [("mở báo", {"calls": [{"tool": "reply_chat", "message": "Lumi mở nhé."}, {"tool": "run_ui_task", "mode": "browser_cdp"}]}, DONE)])
    assert said == ["Lumi mở nhé.", DONE["final_answer"]]


def test_a_broken_answer_is_still_done_as_a_job(engine):
    asked, said, _ = chat(engine, [("mở báo", {"calls": []}, DONE)])
    assert "Chrome CDP" in asked[1]["system_prompt"] and said == [DONE["final_answer"]]


def test_the_answer_to_a_question_is_not_a_local_command(engine):
    import asyncio
    from local_actions.runner import LocalRunner
    from run_pool import RunPool
    script(engine, [{"calls": [{"tool": "ask_user", "question": "Bạn muốn mở gì?"}]}, {"calls": [{"tool": "reply_chat", "message": "Hiểu rồi."}]}])
    pool = RunPool(lambda: engine, LocalRunner(engine.store, None))
    sid = engine.store.create_session()["id"]

    async def emit(_evt):
        pass

    async def say(text):
        assert await pool.start_run(sid, text, emit)
        await asyncio.wait_for(engine._current_task, 5)

    async def main():
        assert pool.local_match("mở máy tính")
        await say("mở giúp tôi cái đó với nhé Lumi ơi")
        await say("mở máy tính")
    asyncio.run(main())
    assert engine.store.get_session(sid)["messages"][-1]["content"] == "Hiểu rồi."


def test_old_talk_is_summed_up_inside_an_answer_that_is_needed_anyway(engine):
    def answer(n, memo=None):
        return {"calls": [{"tool": "reply_chat", "message": f"đáp {n}"}], **({"memo": memo} if memo else {})}
    turns = [(f"câu {n}", answer(n, "Đang hẹn Nam họp" if n == 6 else None)) for n in range(1, 8)]
    asked, *_ = chat(engine, turns)
    assert ["\"memo\"" in a["user_prompt"] for a in asked] == [False] * 5 + [True, False]
    last = asked[-1]["user_prompt"]
    assert "Đang hẹn Nam họp" in last and "câu 6" in last and "câu 1" not in last


def test_the_fixed_part_comes_first_and_stays_small():
    system = agent_engine.COORDINATOR_SYSTEM_PROMPT
    assert system.startswith(cp.LUMI_CORE) and "Bây giờ:" not in system
    assert cp.estimate_tokens(system) < 2000


def test_step_prompts_put_what_changes_last_and_carry_no_chat(engine):
    talk = ("hôm qua mình đi Đà Lạt", {"calls": [{"tool": "reply_chat", "message": "Vui quá."}]})
    asked, *_ = chat(engine, [talk, ("lướt video trong 2 giây", {"calls": [{"tool": "run_ui_task", "mode": "browser_cdp", "stop_condition": {"minutes": 2 / 60}}]},
                                     {"action": {"type": "cdp_scroll"}})])
    step = asked[-1]["user_prompt"]
    order = ["lướt video trong 2 giây", "Việc này có hẹn giờ", "Quy trình dự kiến", "Lịch sử các bước", "Bây giờ:", "Trạng thái: giờ", "TRẠNG THÁI CHROME"]
    assert [step.index(x) for x in order] == sorted(step.index(x) for x in order)
    assert "Đà Lạt" not in step and "/0:02; bước" in step


@pytest.mark.parametrize("label", ["Gửi", "Gửi tin nhắn", "GỬI", "Đăng", "Đăng bài", "Send", "Post", " Gửi "])
def test_send_buttons(label):
    assert safety.sends(label)


@pytest.mark.parametrize("label", ["Bạn: đã gửi một ảnh", "Bài đăng", "Đăng nhập", "Đăng ký", "Xóa", "Đang gửi", ""])
def test_not_send_buttons(label):
    assert not safety.sends(label)


def test_tools_that_send():
    assert all(map(safety.tool_sends, ("send_message", "sendEmail", "reply", "create-post", "gmail.send")))
    assert not any(map(safety.tool_sends, ("create_draft", "search", "list_posts", "resend_code")))


def test_card_text_is_json():
    assert json.loads(orchestrator.card_text({"goal": "x"})) == {"goal": "x"} and orchestrator.card_text({}) == ""
