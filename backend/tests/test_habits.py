"""Lumi học thói quen nói: nhớ lựa chọn trên thẻ hỏi lại, nhớ câu để AI, xóa và hoàn tác, và không bao giờ vượt Tầng Cam, Tầng Đỏ."""
import asyncio
import dataclasses
import datetime as dt
import json
from pathlib import Path

import pytest

from local_actions import router
from local_actions.habits_store import MOST, HabitStore
from test_local_actions import DATA, PLATFORMS, FakeSpeaker, pc  # noqa: F401  (pc là fixture)
from test_local_confirm import talk

NOW = dt.datetime.fromisoformat(DATA["now"])


@pytest.fixture
def habits(tmp_path):
    return HabitStore(tmp_path / "habits.json")


def pick(habits, text, i=0):
    g = router.guess(text, "pc", NOW)
    return habits.learn(text, (g.best, *g.others)[i])


# ---------- kho ----------
@pytest.mark.parametrize("case", DATA["habits"], ids=lambda c: f"{c['say']}-{c['pick']}")
def test_learning_is_the_same_everywhere(case, tmp_path):
    """Ba app cùng học theo bảng này."""
    for platform in PLATFORMS:
        store, g = HabitStore(tmp_path / f"{platform}.json", platform), router.guess(case["say"], platform, NOW)
        choices = {"ai": None, **dict(zip(("run", "1", "2"), (g.best, *g.others) if g else ()))}
        got = None
        if case["pick"] in choices and store.learn(case["say"], choices[case["pick"]]):
            habit, after = store.find(case["say"]), router.guess(case["say"], platform, NOW, habits=store)
            got = [habit.to, habit.op, habit.say]
            if after:
                assert after.learned and after.confidence == 100
                got += [router.label(after.best, NOW), int(after.must_ask("auto")), int(after.must_ask("always"))]
        assert got == case[platform], platform


def test_said_a_little_differently_is_still_the_same_phrase(habits):
    pick(habits, "tat wifi")
    assert habits.find("Tat  WIFI!") and not habits.find("tat wifi di")


def test_counts_and_survives_a_restart(habits):
    pick(habits, "tat wifi")
    pick(habits, "tat wifi")
    habits.used("tat wifi")
    again = HabitStore(habits._path)
    assert again.find("tat wifi").count == 3 and again.find("tat wifi").last > 0


def test_a_new_choice_replaces_the_old_one(habits):
    pick(habits, "bat bluetooth")
    pick(habits, "bat bluetooth", 1)
    row, = habits.rows()
    assert (row["name"], row["count"]) == ("Tắt Bluetooth", 1)
    habits.learn("bat bluetooth", None)
    assert habits.rows()[0]["name"] == "Hỏi AI" and router.guess("bat bluetooth", "pc", NOW, habits=habits) is None


def test_forget_undo_and_clear(habits):
    pick(habits, "tat wifi")
    habits.learn("khóa máy tính", None)
    row = next(r for r in habits.rows() if r["said"] == "tat wifi")
    habits.forget("tat wifi")
    assert [r["said"] for r in habits.rows()] == ["khóa máy tính"] and router.guess("tat wifi", "pc", NOW, habits=habits).must_ask("auto")
    assert habits.restore(row) and habits.find("tat wifi").count == row["count"]
    habits.clear()
    assert habits.rows() == HabitStore(habits._path).rows() == []


def test_keeps_the_most_recent_ones(habits):
    for i in range(MOST + 3):
        habits.learn(f"câu số {i}", None)
    assert len(habits.rows()) == MOST and not habits.find("câu số 0") and habits.find(f"câu số {MOST + 2}")


@pytest.mark.parametrize("content", ["", "{", "{}", '[1]', '[{"said": "a"}]', '[{"said": "tat wifi", "to": "9999"}]', '[{"said": "", "to": "05"}]'])
def test_broken_file_is_ignored(tmp_path, content):
    path = tmp_path / "habits.json"
    path.write_text(content, encoding="utf-8")
    assert HabitStore(path).rows() == []


def test_command_dropped_by_an_update_is_ignored(habits):
    assert habits.restore({"said": "tat wifi", "to": "05", "op": "không còn"})
    assert router.guess("tat wifi", "pc", NOW, habits=habits) == router.guess("tat wifi", "pc", NOW)


# ---------- không vượt Tầng Cam, Tầng Đỏ ----------
def test_orange_still_asks_after_learning(habits):
    assert pick(habits, "don sach thung rac")
    g = router.guess("don sach thung rac", "pc", NOW, habits=habits)
    assert g.learned and g.best.tier == "orange"
    assert g.must_ask("auto", orange_asks=False) and g.must_ask("always", orange_asks=False)  # đã tắt thẻ duyệt thì Lumi vẫn hỏi


def test_red_is_never_learned(habits):
    red = dataclasses.replace(router.match("tắt wifi"), tier="red")
    assert not habits.learn("tắt wifi", red) and habits.rows() == []


def test_a_forged_file_cannot_lower_the_tier(tmp_path):
    """Tầng luôn đọc từ rules.json, tệp thói quen không có chỗ nào để khai."""
    path = tmp_path / "habits.json"
    path.write_text(json.dumps([{"said": "dọn giúp cái thùng", "to": "27", "say": "dọn sạch thùng rác", "tier": "green"}]), encoding="utf-8")
    assert router.guess("dọn giúp cái thùng", "pc", NOW, habits=HabitStore(path)).best.tier == "orange"


def test_orange_card_still_shows_on_the_pc(pc, monkeypatch):  # noqa: F811
    from local_actions import windows
    monkeypatch.setattr(windows, "recycle_bin", lambda: (3, 2048))
    monkeypatch.setattr(windows, "empty_recycle_bin", lambda: pc.done.append("emptied"))
    pick(pc._local.habits, "don sach thung rac")
    pc.store.config["settings"]["local_confirm"] = "auto"
    sid = pc.store.create_session()["id"]

    async def main():
        await pc.start_run(sid, "don sach thung rac", pc.emit)
        asked, = [e for e in pc.events if e["type"] == "approval_required"]
        assert "others" not in asked  # thẻ duyệt Tầng Cam, không phải thẻ Lumi hỏi lại
        assert "emptied" not in pc.done
        pc.resolve_approval("deny", sid)
        for _ in range(100):
            await asyncio.sleep(0.01)
            if pc.events[-1]["type"] == "run_finished":
                break
    asyncio.run(main())
    assert "emptied" not in pc.done


# ---------- học từ thẻ hỏi lại ----------
def learned(pc):  # noqa: F811
    return {r["said"]: r["name"] for r in pc._local.habits.rows()}


def test_run_now_is_learned_then_runs_at_once(pc):  # noqa: F811
    talk(pc, "tang am luong len 80%", "allow_once")
    assert learned(pc) == {"tang am luong len 80%": "Tăng âm lượng lên 80%"}
    FakeSpeaker.box.level = 50
    pc.events.clear()
    asked, _ = talk(pc, "tang am luong len 80%")
    assert asked is None and FakeSpeaker.box.level == 80
    assert pc._local.habits.rows()[0]["count"] == 2


def test_second_choice_is_learned(pc):  # noqa: F811
    talk(pc, "hẹn giờ", "other_1")
    pc.events.clear()
    asked, _ = talk(pc, "hẹn giờ")
    assert asked is None and [t["total"] for t in pc.timers.state()["items"]] == [600, 600]


def test_ask_ai_is_learned(pc, monkeypatch):  # noqa: F811
    sent = []

    async def to_ai(session_id, prompt, emit, chat_mode, options):
        sent.append(prompt)
        await emit({"type": "run_finished", "session_id": session_id})
        return True
    monkeypatch.setattr(pc, "_start_ai", to_ai)
    talk(pc, "khóa máy tính", "ai")
    pc.events.clear()
    asked, _ = talk(pc, "khóa máy tính")
    assert asked is None and sent == ["khóa máy tính"] * 2 and pc.done == [] and learned(pc) == {"khóa máy tính": "Hỏi AI"}


@pytest.mark.parametrize("text,answer,mode", [
    ("khóa máy tính", "deny", "auto"),  # bấm Hủy
    ("tăng âm lượng lên 80%", "allow_once", "always"),  # câu vốn đã rõ
    ("đặt báo thức 6 giờ", "allow_once", "auto"),  # sáng hay chiều tùy lúc nói
])
def test_nothing_to_learn(pc, text, answer, mode):  # noqa: F811
    talk(pc, text, answer, mode)
    assert learned(pc) == {}


def test_temporary_session_leaves_no_trace(pc, monkeypatch):  # noqa: F811
    make = pc.store.create_session
    monkeypatch.setattr(pc.store, "create_session", lambda: make(temp=True))
    talk(pc, "khóa máy tính", "allow_once")
    assert pc.done == ["lock"] and learned(pc) == {}


def test_always_mode_still_asks(pc):  # noqa: F811
    talk(pc, "khóa máy tính", "allow_once")
    pc.events.clear()
    pc.done.clear()
    asked, _ = talk(pc, "khóa máy tính", "deny", "always")
    assert asked and pc.done == []


def test_confirmed_elsewhere_ignores_habits(pc):  # noqa: F811
    """Máy kia đã hỏi người dùng rồi thì làm đúng câu đó, dù ở máy này câu đó được để cho AI."""
    pc._local.habits.learn("khóa máy tính", None)
    asked, _ = talk(pc, "khóa máy tính", sure=True)
    assert asked is None and pc.done == ["lock"]


def test_api():
    from fastapi.testclient import TestClient

    import main
    with TestClient(main.app, headers={"X-Glass-Token": main.AUTH_TOKEN}) as client:
        client.delete("/api/habits")
        main.local_runner.habits.learn("tat wifi", None)
        row, = client.get("/api/habits").json()["habits"]
        assert (row["said"], row["name"]) == ("tat wifi", "Hỏi AI")
        assert client.post("/api/habits/forget", json={"said": "tat wifi"}).json()["habits"] == []
        assert client.post("/api/habits/restore", json=row).json()["habits"] == [row]
        assert client.post("/api/habits/restore", json={"said": "a", "to": "9999"}).status_code == 400
        assert client.delete("/api/habits").json()["habits"] == []


# ---------- hướng dẫn ----------
GUIDE = json.loads((Path(__file__).parents[2] / "desktop/src/lumi/guide.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize("platform,text", [(p, t) for s in GUIDE for b in s["blocks"] for p in b.get("on", PLATFORMS) for t in b.get("say", ())])
def test_every_example_in_the_guide_works(platform, text):
    assert router.match(text, platform)
