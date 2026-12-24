"""Lumi hỏi lại trước khi chạy lệnh nhanh dễ nhầm: chấm điểm, ba chế độ, chọn lệnh gần nghĩa, chuyển cho AI, hủy."""
import asyncio
import datetime as dt

import pytest

from local_actions import registry, router
from test_local_actions import DATA, PLATFORMS, FakeSpeaker, pc  # noqa: F401  (pc là fixture)

NOW = dt.datetime.fromisoformat(DATA["now"])


# ---------- chấm điểm ----------
@pytest.mark.parametrize("case", DATA["guess"], ids=lambda c: c["say"])
def test_guess_is_the_same_everywhere(case):
    """Ba app cùng chấm theo bảng này, nên cùng một câu thì hỏi giống nhau."""
    for platform in PLATFORMS:
        g = router.guess(case["say"], platform, NOW)
        got = [g.confidence, int(g.exact), *(router.label(m, NOW) for m in (g.best, *g.others))] if g else None
        assert got == case[platform], platform
        assert not g or len({router.label(m, NOW) for m in (g.best, *g.others)}) == 1 + len(g.others) <= 3


@pytest.mark.parametrize("said,kind", DATA["answers"])
def test_answers(said, kind):
    assert router.answer(said) == kind


def test_every_risky_group_is_marked():
    """Nhóm đổi trạng thái máy, dọn xóa và điều khiển máy khác luôn được hỏi ở chế độ mặc định."""
    risk = {text: router.guess(text, "pc", NOW).best.risk for text in ("tắt wifi", "bật bluetooth", "khóa máy tính", "xóa sạch clipboard", "tắt đèn pin điện thoại") if router.guess(text, "pc", NOW)}
    assert risk["tắt wifi"] == risk["bật bluetooth"] == risk["khóa máy tính"] == "state"
    assert risk["xóa sạch clipboard"] == "wipe"
    lan = [r for a in router.RULES["actions"] for r in a["rules"] if r.get("risk") == "lan"]
    assert lan and all(r.get("risk") in (None, "state", "wipe", "lan") for a in router.RULES["actions"] for r in a["rules"])


@pytest.mark.parametrize("text", [c["say"] for c in DATA["say"] if "pc" in c.get("on", PLATFORMS)])
def test_every_known_phrase_has_a_name_to_ask_with(text):
    g = router.guess(text, "pc", NOW)
    assert g.exact and "{time}" not in router.question(g.best, NOW)


@pytest.mark.parametrize("text,mode,asks", [
    ("tăng âm lượng lên 80%", "auto", False), ("tăng âm lượng lên 80%", "always", True), ("tăng âm lượng lên 80%", "off", False),
    ("tang am luong len 80%", "auto", True), ("tang am luong len 80%", "off", False),
    ("tắt wifi", "auto", True), ("tắt wifi", "always", True), ("tắt wifi", "off", False),
    ("đặt báo thức 6 giờ", "auto", True), ("đặt báo thức 6 giờ sáng", "auto", False),
])
def test_three_modes(text, mode, asks):
    assert router.guess(text, "pc", NOW).must_ask(mode) is asks


def test_orange_is_not_asked_twice():
    """Tầng Cam đã có thẻ duyệt riêng, Lumi chỉ hỏi thêm khi câu dễ nhầm. Tắt thẻ duyệt đó thì Lumi vẫn hỏi."""
    clear, vague = router.guess("dọn sạch thùng rác", "pc", NOW), router.guess("don sach thung rac", "pc", NOW)
    assert clear.best.tier == "orange"
    assert not clear.must_ask("always") and clear.must_ask("auto", orange_asks=False)
    assert vague.must_ask("auto")


def test_a_guess_is_never_run_unasked():
    assert all(router.guess("hẹn giờ", "pc", NOW).must_ask(mode) for mode in router.MODES)


# ---------- hỏi rồi mới chạy ----------
def talk(pc, text, decision=None, mode="auto", **options):  # noqa: F811
    """Ra lệnh rồi trả lời Lumi. Trả về (sự kiện hỏi hoặc None, các tin trong phiên)."""
    pc.store.config["settings"]["local_confirm"] = mode
    sid = pc.store.create_session()["id"]

    async def main():
        assert await pc.start_run(sid, text, pc.emit, **options)
        asked = next((e for e in pc.events if e["type"] == "approval_required"), None)
        if asked:
            assert pc.get_state()["status"] == "awaiting_approval"
            assert pc.get_state()["runs"][0]["approval"]["others"] == asked["others"]
            assert not pc.done and FakeSpeaker.box.level == 50 and not pc.timers.state()["items"]  # chưa làm gì
            pc.resolve_approval(decision, sid)
        for _ in range(200):
            await asyncio.sleep(0.01)
            if pc.events[-1]["type"] == "run_finished":
                break
        return asked
    return asyncio.run(main()), pc.store.get_session(sid)["messages"]


def test_clear_command_runs_at_once(pc):  # noqa: F811
    asked, _ = talk(pc, "tăng âm lượng lên 80%")
    assert asked is None and FakeSpeaker.box.level == 80


def test_yes_runs_it(pc):  # noqa: F811
    asked, messages = talk(pc, "tang am luong len 80%", "allow_once")
    assert asked["description"] == "Ý bạn là tăng âm lượng lên 80% phải không?" and asked["can_always"] is False
    assert FakeSpeaker.box.level == 80
    assert [m["role"] for m in messages] == ["user", "assistant"]  # câu nói chỉ ghi một lần


def test_picks_the_other_one(pc):  # noqa: F811
    asked, _ = talk(pc, "đặt báo thức 6 giờ", "other_1")
    assert len(asked["others"]) <= 2
    item, = pc.timers.state()["items"]
    assert f"{dt.datetime.fromtimestamp(item['at'] / 1000):%H:%M}" in asked["others"][0]
    assert f"{dt.datetime.fromtimestamp(item['at'] / 1000):%H:%M}" not in asked["description"]


def test_missing_length_offers_some(pc):  # noqa: F811
    asked, _ = talk(pc, "hẹn giờ", "other_2")
    assert asked["others"] == ["hẹn giờ 10 phút", "hẹn giờ 30 phút"]
    assert pc.timers.state()["items"][0]["total"] == 1800


def test_no_does_nothing(pc):  # noqa: F811
    asked, messages = talk(pc, "khóa máy tính", "deny")
    assert asked and pc.done == [] and "chưa làm gì" in messages[-1]["content"]


def test_unknown_answer_does_nothing(pc):  # noqa: F811
    talk(pc, "khóa máy tính", "other_2")
    assert pc.done == []


def test_ask_ai_hands_over_without_running(pc, monkeypatch):  # noqa: F811
    sent = []

    async def to_ai(session_id, prompt, emit, chat_mode, options):
        sent.append((prompt, [m["role"] for m in pc.store.get_session(session_id)["messages"]]))
        await emit({"type": "run_finished", "session_id": session_id})
        return True
    monkeypatch.setattr(pc, "_start_ai", to_ai)
    talk(pc, "khóa máy tính", "ai")
    assert pc.done == [] and sent == [("khóa máy tính", [])]  # AI tự ghi lại câu nói


@pytest.mark.parametrize("options", [{"mode": "off"}, {"sure": True}, {"unattended": True}])
def test_not_asked(pc, options):  # noqa: F811
    """Chạy ngay lệnh an toàn; điện thoại đã hỏi rồi; việc chạy theo lịch lúc không có ai."""
    asked, _ = talk(pc, "khóa máy tính", **options)
    assert asked is None and pc.done == ["lock"]


def test_run_now_mode_leaves_half_said_commands_to_ai(pc, monkeypatch):  # noqa: F811
    sent = []

    async def to_ai(_sid, prompt, emit, _mode, _options):
        sent.append(prompt)
        await emit({"type": "run_finished"})
        return True
    monkeypatch.setattr(pc, "_start_ai", to_ai)
    asked, _ = talk(pc, "hẹn giờ", mode="off")
    assert asked is None and sent == ["hẹn giờ"]


def test_setting_is_checked_by_the_api():
    from fastapi.testclient import TestClient

    import main
    assert main.store.config["settings"]["local_confirm"] == "auto"  # mặc định: chỉ hỏi khi dễ nhầm
    with TestClient(main.app, headers={"X-Glass-Token": main.AUTH_TOKEN}) as client:
        assert client.put("/api/settings", json={"local_confirm": "bậy"}).status_code == 422
        assert client.put("/api/settings", json={"local_confirm": "always"}).json()["config"]["settings"]["local_confirm"] == "always"
        client.put("/api/settings", json={"local_confirm": "auto"})
