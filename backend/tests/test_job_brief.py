"""Agent PC hiểu lời giao: hỏi việc vừa làm thì trả lời, hẹn giờ thì đủ giờ mới dừng, đếm lần thì đủ lần là dừng."""
import asyncio
import json
import time

import pytest

import job_brief
import run_log
from job_brief import StopRule
from test_agent_reliability import DONE, engine  # noqa: F401
from test_safety import PAGE, calm  # noqa: F401

SCROLL = {"thought": "cuộn tiếp", "action": {"type": "cdp_scroll", "direction": "down", "pixels": 800}}


def chat(engine, turns, *, still=False, **options):
    """Mỗi lượt là (tin nhắn, câu trả lời của Điều phối, câu trả lời của từng bước; bước cuối được lặp lại). Trả về các câu đã hỏi AI và tin Lumi nhắn."""
    asked, events, seen, left = [], [], [0], []

    async def fake(**kw):
        asked.append(kw)
        await asyncio.sleep(0.02)
        reply = left.pop(0) if len(left) > 1 else left[0]
        return {"text": reply if isinstance(reply, str) else json.dumps(reply), "meta": {"provider": "groq", "model": "m"}}

    async def snapshot(*_a):
        seen[0] += 0 if still else 1
        return {**PAGE, "text": f"Video số {seen[0]}"}
    engine._call_with_quota_pause = fake
    engine.cdp.get_snapshot = engine.cdp.goto = engine.cdp.click = engine.cdp.scroll = snapshot

    async def emit(evt):
        events.append(evt)

    async def main():
        sid = engine.store.create_session()["id"]
        for said, plan, *steps in turns:
            left[:] = [plan, *steps]
            await engine.start_run(sid, said, emit, autonomy_mode="full_auto", **options)
            await asyncio.wait_for(engine._current_task, 25)
        return sid
    sid = asyncio.run(main())
    return asked, [e["content"] for e in events if e.get("type") == "agent_message" and e.get("target") == "Bạn"], run_log.read(sid)


def test_a_timed_job_runs_until_the_time_is_up(engine):
    """Quá số bước tối đa và cuộn lặp mãi vẫn chạy, đủ giờ là xong chứ không phải bị dừng."""
    engine.store.config["settings"]["max_steps"] = 2
    began = time.time()
    _, said, log = chat(engine, [("lướt video trong 3 giây", {"mode": "browser_cdp", "minutes": 0.05}, SCROLL)])
    assert 2 <= time.time() - began < 8
    assert log[-1]["status"] == "done" and log[-1]["steps"] > 2 and not engine.was_stopped
    assert said[-1].startswith("Đã đủ 3 giây.") and "cuộn" in said[-1]


def test_words_win_over_the_time_box(engine):
    _, said, log = chat(engine, [("lướt video trong 4 giây", {"mode": "browser_cdp", "minutes": 4 / 60}, SCROLL)], time_limit_sec=2)
    assert said[-1].startswith("Đã đủ 4 giây.") and log[-1]["status"] == "done"


def test_early_done_is_told_to_go_on(engine):
    asked, said, _ = chat(engine, [("lướt video trong 3 giây", {"mode": "browser_cdp", "minutes": 0.05}, DONE, SCROLL)])
    assert "Báo xong nhưng chưa hết giờ" in asked[2]["user_prompt"] and said[-1].startswith("Đã đủ 3 giây.")


def test_ai_that_answers_late_does_not_hold_the_end(engine):
    async def slow(**_kw):
        await asyncio.sleep(20)

    async def main():
        engine._start_clock(StopRule(seconds=60))
        engine.llm.complete = slow
        asyncio.get_running_loop().call_later(0.2, engine._stop_event.set)
        return await engine._call_with_quota_pause("coordinator", "x", "y", lambda _e: asyncio.sleep(0))
    began = time.time()
    assert asyncio.run(main()) is None and time.time() - began < 3


def test_a_long_wait_ends_with_the_clock(engine):
    rest = {"thought": "để video phát", "action": {"type": "wait", "seconds": 60}}
    asked, said, _ = chat(engine, [("mở nhạc 3 giây", {"mode": "browser_cdp", "minutes": 0.05}, rest)])
    assert len(asked) == 2 and said[-1].startswith("Đã đủ 3 giây.")


def test_a_counted_job_stops_at_the_count(engine):
    like = {"thought": "đã thích", "plus": 1, "action": {"type": "cdp_click", "element_id": 9}}
    asked, said, log = chat(engine, [("thích 4 video", {"mode": "browser_cdp", "count": 4, "unit": "video"}, like)])
    assert said[-1].startswith("Đã đủ 4 video.") and log[-1]["steps"] == 4 and log[-1]["status"] == "done"
    assert "Đã đếm được 3/4 video" in asked[-1]["user_prompt"]


def test_a_counted_job_that_is_really_stuck_still_changes_plan(engine):
    asked, *_ = chat(engine, [("thích 4 video", {"mode": "browser_cdp", "count": 4}, SCROLL, SCROLL, SCROLL, SCROLL, {"new_mode": "abort_with_answer", "final_answer": "Trang này không cuộn được nữa, Lumi dừng ở đây."})], still=True)
    assert "TÌNH HUỐNG BẤT NGỜ" in asked[-1]["system_prompt"]


def test_running_out_of_steps_says_so(engine):
    engine.store.config["settings"]["max_steps"] = 2
    steps = [{"action": {"type": "cdp_goto", "url": f"https://shop.vn/{i}"}} for i in range(2)]
    _, said, _ = chat(engine, [("tìm giá loa", {"mode": "browser_cdp"}, *steps, "Tìm được loa giá 500 nghìn đồng.")])
    assert "tối đa 2 bước" in said[-1] and "500 nghìn" in said[-1] and "làm tiếp" in said[-1]


def test_the_time_box_says_why_it_stopped(engine):
    _, said, log = chat(engine, [("tìm giá loa", {"mode": "browser_cdp"}, {"action": {"type": "wait", "seconds": 15}})], time_limit_sec=2)
    assert "hết 2 giây" in said[-1] and "làm tiếp" in said[-1] and log[-1]["status"] == "stopped"


def test_a_question_about_the_last_job_is_answered_from_the_log(engine):
    first = ("thích 2 video", {"mode": "browser_cdp", "count": 2, "unit": "video"}, {"thought": "đã thích video mèo", "plus": 1, "action": {"type": "cdp_click", "element_id": 9}})
    asked, said, log = chat(engine, [first, ("nãy bạn làm được gì rồi?", {"mode": "direct", "direct_reply": "Lumi đã thích 2 video."})])
    seen = asked[-1]["user_prompt"]
    assert "NHẬT KÝ VIỆC GẦN NHẤT" in seen and "đã thích video mèo" in seen and "Người dùng: thích 2 video" in seen
    assert said[-1] == "Lumi đã thích 2 video." and len([e for e in log if e["kind"] == "run"]) == 1


def test_go_on_carries_the_whole_job(engine):
    first = ("tìm giá loa JBL", {"mode": "browser_cdp"}, DONE)
    asked, *_ = chat(engine, [first, ("làm tiếp đi", {"mode": "browser_cdp", "goal": "Tìm tiếp giá loa JBL ở trang khác"}, DONE)])
    assert "làm tiếp đi\nHiểu theo cuộc trò chuyện: Tìm tiếp giá loa JBL ở trang khác" in asked[-1]["user_prompt"]


def test_scheduled_runs_do_not_look_back(engine):
    first = ("tìm giá loa", {"mode": "browser_cdp"}, SCROLL, DONE)
    asked, *_ = chat(engine, [first, first], unattended=True)
    assert not any("HỘI THOẠI TRƯỚC ĐÓ (" in a["user_prompt"] or "NHẬT KÝ VIỆC GẦN NHẤT (" in a["user_prompt"] for a in asked)


@pytest.mark.parametrize("plan,said,rule", [
    ({"minutes": 10}, "lướt TikTok 10 phút", StopRule(seconds=600)),
    ({"minutes": "30"}, "nghe nhạc nửa tiếng", StopRule(seconds=1800)),
    ({"minutes": 600}, "chạy 10 tiếng", StopRule(seconds=7200)),
    ({"count": 20, "unit": "video"}, "xem hai mươi video", StopRule(count=20, unit="video")),
    ({"minutes": 10, "count": 5}, "mở TikTok lên", StopRule()),  # AI tự nghĩ ra con số
    ({"minutes": None, "count": "x"}, "mua 2 cái áo", StopRule()),
    ({"count": 1}, "mở 1 trang", StopRule()),
    ({"minutes": float("nan"), "count": -3}, "chạy 3 lần", StopRule()),
])
def test_reading_the_limits(plan, said, rule):
    assert job_brief.read(plan, said) == ("", rule)


def test_remaining_limit_comes_with_the_rewritten_job():
    goal, rule = job_brief.read({"goal": "Lướt TikTok tiếp", "minutes": 4}, "làm tiếp")
    assert goal and rule.seconds == 240
    assert job_brief.read({"goal": "Mở lịch"}, "mở lịch")[0] == ""


def test_report_of_a_run_that_was_cut_off():
    run = [{"kind": "run", "ts": 0, "title": "cũ"}, {"kind": "run", "ts": 1000, "title": "mới"},
           {"kind": "step", "n": 1, "ts": 66_000, "action": "scroll", "status": "error", "title": "Cuộn màn hình", "result": "kẹt"}]
    text = job_brief.report(job_brief.last_run(run))
    assert "Việc: mới" in text and "1 phút 5 giây" in text and "không rõ" in text and "kẹt" in text
    assert job_brief.report([]) == "" and job_brief.last_run([]) == []
