"""Thẻ do máy tự viết từ nhật ký, không cần AI, cùng cấu trúc với Android."""
import job_brief
import orchestrator
import run_card
from job_brief import StopRule


def step(n, action, title, status="ok", result=""):
    return {"kind": "step", "n": n, "ts": n * 1000, "action": action, "title": title, "status": status, "result": result}


RUN = [
    {"kind": "run", "ts": 1000, "title": "lướt TikTok"},
    step(1, "open_url", "Mở TikTok"), step(2, "scroll", "Cuộn"), step(3, "scroll", "Cuộn"),
    step(4, "click", "Bấm Thích", "error", "màn hình không đổi"), step(5, "click", "Bấm Thích", "error", "màn hình không đổi"),
    step(6, "click", "Bấm Mua", "denied"), step(7, "", "Lumi không tự làm bước này", "paused"),
    {"kind": "end", "ts": 605_000, "status": "done", "steps": 7},
]


def test_the_card_holds_what_the_next_question_needs():
    items = run_card.items_of({"items": [{"title": " Mèo mở cửa ", "where": "TikTok, kênh A", "note": "Vui"}, {"title": ""}, "x"]})
    card = run_card.build(RUN, "lướt TikTok 10 phút", StopRule(600, 20, "video"), counted=7, end="time_up", paused=5.4, items=items, draft="Chào Nam")
    assert card.pop("started_at").count(":") == 1
    assert card == {
        "goal": "lướt TikTok 10 phút", "stop": {"minutes": 10, "count": 20, "unit": "video"}, "ran_sec": 604, "paused_sec": 5,
        "steps_ok": 3, "steps_failed": 3, "counted": 7, "did": [{"action": "cuộn", "times": 2}, {"action": "mở trang web", "times": 1}],
        "errors": [{"step": 6, "what": "Bấm Mua", "why": "người dùng từ chối", "times": 1}, {"step": 5, "what": "Bấm Thích", "why": "màn hình không đổi", "times": 2}],
        "end": "time_up", "items": [{"n": 1, "title": "Mèo mở cửa", "where": "TikTok, kênh A", "note": "Vui"}], "draft": "Chào Nam",
    }
    assert run_card.draft(card) == "Chào Nam" and run_card.draft({}) == ""


def test_a_plain_job_has_a_short_card():
    card = run_card.build(RUN[:2], "mở đèn", StopRule())
    assert card["end"] == "running" and not {"stop", "counted", "items", "draft", "paused_sec"} & set(card)
    assert run_card.build([], "soạn tin", StopRule(), end="held", draft="Chào")["steps_ok"] == 0


def test_items_are_listed_when_ai_cannot_write_the_report():
    assert run_card.listed([{"title": "Bài 1", "where": "Báo Mới", "note": "Ý chính"}, {"title": "Bài 2", "where": "", "note": ""}]) == "1. Bài 1. Ý chính (Báo Mới)\n2. Bài 2"


def test_the_status_line_is_short_and_rules_come_only_when_needed():
    assert job_brief.line(StopRule(), 65, 0, 0, 4) == "Trạng thái: giờ 1:05; bước 4; lỗi liền 0"
    assert job_brief.line(StopRule(600, 20, "video"), 250, 350, 7, 52, 2) == "Trạng thái: giờ 4:10/10:00; bước 52; lỗi liền 2; đếm 7/20 video"
    assert job_brief.line(StopRule(3), 0.01, 2.985, 0, 1) == "Trạng thái: giờ 0:00/0:03; bước 1; lỗi liền 0"
    assert job_brief.pace(StopRule()) == "" and "plus" not in job_brief.pace(StopRule(600)) and "plus" in job_brief.pace(StopRule(0, 5))


def test_a_run_that_was_cut_off_after_the_card_is_not_hidden():
    said = [{"role": "assistant", "ts": 700, "card": {"goal": "cũ"}}]
    assert orchestrator.latest_card(said, RUN) == {"goal": "cũ"}
    assert orchestrator.latest_card(said, [{"kind": "run", "ts": 800_000}]) == {}
    assert orchestrator.latest_card([], RUN) == {}
