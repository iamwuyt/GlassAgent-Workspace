"""Tác vụ chạy tại máy, không tốn token AI: nhận đúng câu, không bắt nhầm, chạy và ghi nhật ký."""
import asyncio
import datetime as dt
import json
import sys
import time
from pathlib import Path

import pytest

import run_log
from agent_engine import AgentEngine
from config_store import ConfigStore
from llm_providers import MultiProviderLLM
from local_actions import apps, calc, clock, registry, router, windows
from local_actions.runner import LocalRunner
from local_actions.timers import TimerCenter
from mcp.registry import McpRegistry
from run_pool import RunPool

DATA = json.loads((Path(__file__).with_name("local_phrases.json")).read_text(encoding="utf-8"))
PLATFORMS = ("pc", "android", "ios")
WRITTEN = [f"{n:02d}" for n in range(1, 501)]


# ---------- nhận câu ----------
@pytest.mark.parametrize("case", DATA["say"], ids=lambda c: c["say"])
def test_understands(case):
    for platform in case.get("on", PLATFORMS):
        found = router.match(case["say"], platform)
        assert found, platform
        assert (found.id, found.op, found.args) == (case["id"], case.get("op", ""), case.get("args", {}))


@pytest.mark.parametrize("text", DATA["ai"])
def test_leaves_the_rest_to_ai(text):
    assert [router.match(text, p) for p in PLATFORMS] == [None] * 3


def test_enough_sentences_on_every_platform():
    for platform in PLATFORMS:
        assert sum(platform in c.get("on", PLATFORMS) for c in DATA["say"]) >= 40
    assert len(DATA["ai"]) >= 15


def test_a_command_for_another_device_is_not_done_here():
    assert router.match("tắt tiếng điện thoại", "pc") is None
    assert router.match("tắt tiếng máy tính", "android").id == "182"  # nhờ máy tính làm qua LAN
    assert router.match("chụp ảnh màn hình laptop", "android").id != "09"
    assert router.match("bật đèn pin", "pc") is None  # máy tính không có đèn pin


def test_long_or_multi_line_text_goes_to_ai():
    assert router.match("tắt tiếng\nrồi gửi mail") is None
    assert router.match("mở zalo " + "a" * 200) is None


def test_matching_never_hangs():
    for text in ("nhắc tôi " + "a " * 55, "1+" * 59, "không một " * 12, "cho tôi " * 15, "cứ mỗi một hai ba " * 6):
        start = time.perf_counter()
        router.match(text)
        assert time.perf_counter() - start < 0.5


@pytest.mark.parametrize("text,answer", DATA["math"])
def test_math(text, answer):
    assert calc.calculate(text) == answer


@pytest.mark.parametrize("case", DATA["clock"], ids=lambda c: json.dumps(c["args"]))
def test_clock(case):
    now = dt.datetime.fromisoformat(DATA["now"])
    assert clock.when(case["args"], now, guess=case.get("guess", False)) == dt.datetime.fromisoformat(case["at"])


def test_every_chip_runs_without_ai():
    for platform, chips in router.RULES["chips"].items():
        for part in ("morning", "afternoon", "evening"):
            assert len(chips[part]) == 3
            for _label, say in [*chips[part], chips["alone"], chips["linked"]]:
                assert router.match(say, platform), (platform, say)


# ---------- bảng đăng ký ----------
def test_registry_is_complete():
    ids = [a["id"] for a in router.RULES["actions"]]
    assert len(ids) == len(set(ids))
    assert set(WRITTEN) <= set(ids)
    used = set().union(*(registry.acts(a["id"]) for a in registry.catalog()))
    assert used - {"saved"} == set(registry.HANDLERS) - {"saved"}  # không việc nào thiếu hàm, không hàm nào thừa
    tiers = {a["id"]: a["tier"] for a in router.RULES["actions"]}
    assert set(tiers.values()) <= {"green", "orange"}
    assert {i for i, t in tiers.items() if t == "orange"} == {
        "19", "22", "23", "27", "28", "79", "84", "86", "109", "139", "184", "201", "203", "205", "208", "234", "236", "237", "238", "270",
        "395", "416", "420", "430", "433", "434", "440", "465", "470", "471", "500"}
    # Việc Cam nào cũng phải nói rõ sắp làm gì trước khi hỏi.
    assert set(registry.PLANS) == {a["id"] for a in registry.catalog("pc") if a["tier"] == "orange"}


def test_every_action_is_covered_by_a_sentence():
    for platform in PLATFORMS:
        said = {c["id"] for c in DATA["say"] if platform in c.get("on", PLATFORMS)}
        assert {a["id"] for a in registry.catalog(platform)} <= said


def _owners(text, platform):
    """Mọi tác vụ nhận câu này, không tính "mở ứng dụng" vì đó là luật vét cuối bảng."""
    said = router.clean(text)
    plain = calc.fold(said) == said.lower()
    shared = router._shared(plain)
    while True:
        elsewhere = shared[f"other_{platform}"].search(said)  # câu nhắc máy khác chỉ việc liên máy mới nhận
        found = set()
        for action, rule, pattern in router._rules(platform, plain):
            m = pattern.fullmatch(said)
            if m and action["id"] != "171" and (action.get("lan") or not elsewhere):
                groups = {k: v for k, v in m.groupdict().items() if v}
                if router._args(action["id"], rule.get("op", ""), groups, shared) is not None:
                    found.add(action["id"])
        shorter = shared["after"].sub("", shared["before"].sub("", said))
        if found or shorter == said:
            return found
        said = shorter


@pytest.mark.parametrize("platform", PLATFORMS)
def test_sentences_match_only_their_own_action(platform):
    """Không có câu mẫu nào khớp luật của hai tác vụ, nên thứ tự trong rules.json không quyết định kết quả."""
    for case in DATA["say"]:
        if platform in case.get("on", PLATFORMS):
            assert _owners(case["say"], platform) <= {case["id"]}, case["say"]


def test_registering_twice_is_refused():
    with pytest.raises(ValueError):
        registry.action("01")(lambda m, ctx: "")


# ---------- chạy ----------
class FakeSpeaker:
    level, muted = 50, False

    def __enter__(self):
        return type(self).box

    def __exit__(self, *_exc):
        pass


@pytest.fixture
def pc(tmp_path, monkeypatch):
    monkeypatch.setenv("APPDATA", str(tmp_path))
    FakeSpeaker.box = FakeSpeaker()
    done = []
    monkeypatch.setattr(windows, "Speaker", FakeSpeaker)
    monkeypatch.setattr(windows, "open_target", lambda target: done.append(target))
    monkeypatch.setattr(windows, "press", lambda *keys: done.append("+".join(keys)))
    monkeypatch.setattr(windows, "lock", lambda: done.append("lock"))
    monkeypatch.setattr(windows, "set_brightness", lambda target, change=0: done.append((target, change)) or (60, 70))
    monkeypatch.setattr(windows, "shortcuts", lambda: [("Zalo", "zalo.lnk"), ("Word 2021", "word.lnk"), ("Uninstall Zalo PC", "bad.lnk")])
    events = []

    async def broadcast(evt):
        events.append(evt)
    store = ConfigStore()
    store.config["settings"]["local_confirm"] = "off"  # câu Lumi hỏi lại có bài riêng ở test_local_confirm.py
    timers = TimerCenter(tmp_path / "timers.json", broadcast)
    llm = MultiProviderLLM(store)

    async def no_ai(**_kw):
        raise AssertionError("đã gọi AI")
    llm.complete = no_ai
    pool = RunPool(lambda: AgentEngine(store, llm, McpRegistry()), LocalRunner(store, timers))
    pool.store, pool.timers, pool.events, pool.done, pool.emit = store, timers, events, done, broadcast
    return pool


def ask(pc, text, mode="agent", **options):
    sid = pc.store.create_session()["id"]
    assert asyncio.run(pc.start_run(sid, text, pc.emit, chat_mode=mode, **options))
    return pc.store.get_session(sid)


def test_runs_at_once_and_keeps_a_log(pc):
    session = ask(pc, "tăng âm lượng lên 80% giúp mình")
    assert FakeSpeaker.box.level == 80
    question, answer = session["messages"]
    assert question["content"] == "tăng âm lượng lên 80% giúp mình"
    assert (answer["agentName"], answer["model"], answer["content"]) == ("Cục bộ", "0 token", "Âm lượng đang ở 80%.")
    entries = run_log.read(session["id"])
    assert [e["kind"] for e in entries] == ["run", "step", "end"]
    assert entries[1]["tier"] == "green" and entries[1]["title"] == "Chỉnh âm lượng · Cục bộ · 0 token"
    kinds = [e["type"] for e in pc.events]
    assert kinds == ["agent_message", "log_added", "run_finished"] and pc.events[-1]["local"] == "01"


@pytest.mark.parametrize("text,done", [
    ("khóa màn hình", ["lock"]),
    ("bài tiếp theo", ["next"]),
    ("tắt wifi", ["ms-settings:network-wifi"]),
    ("tăng độ sáng", [(None, 10)]),
    ("tìm cây xăng gần nhất", ["https://www.google.com/maps/search/?api=1&query=c%C3%A2y%20x%C4%83ng%20g%E1%BA%A7n%20%C4%91%C3%A2y"]),
    ("mở Zalo", ["zalo.lnk"]),
    ("mở word", ["word.lnk"]),
    ("mở YouTube", ["https://www.youtube.com"]),
])
def test_actions_reach_windows(pc, text, done):
    ask(pc, text, "chat")
    assert pc.done == done


def test_look_changes_and_tells_the_app(pc):
    ask(pc, "chuyển sang nền đen")
    assert pc.store.config["settings"]["lumi_look"] == "dark"
    assert any(e["type"] == "settings_changed" and e["config"]["settings"]["lumi_look"] == "dark" for e in pc.events)


def test_home_address_is_asked_once(pc):
    assert "chưa biết địa chỉ nhà" in ask(pc, "chỉ đường về nhà")["messages"][-1]["content"]
    ask(pc, "địa chỉ nhà là 12 Lý Thường Kiệt")
    ask(pc, "chỉ đường về nhà")
    assert pc.done == ["https://www.google.com/maps/dir/?api=1&destination=12%20L%C3%BD%20Th%C6%B0%E1%BB%9Dng%20Ki%E1%BB%87t"]


def test_failure_is_told_not_hidden(pc, monkeypatch):
    def fail():
        raise OSError("Windows không cho khóa màn hình lúc này.")
    monkeypatch.setattr(windows, "lock", fail)
    session = ask(pc, "khóa máy")
    assert session["messages"][-1]["content"] == "Windows không cho khóa màn hình lúc này."
    assert run_log.read(session["id"])[1]["status"] == "error"
    assert pc.events[-1]["ok"] is False


@pytest.mark.parametrize("text,mode,options", [
    ("mở phần mềm lạ hoắc", "agent", {}),  # không có app này: để AI tìm cách
    ("bật đèn pin", "chat", {}),
    ("tắt tiếng", "image_gen", {}),
    ("xem tình trạng máy", "chat", {"attachment": {"name": "a.txt", "path": ""}}),
])
def test_goes_to_ai_when_not_ours(pc, text, mode, options):
    ran = []

    class Engine:
        status = "idle"

        async def settled(self):
            pass

        async def start_run(self, **kw):
            ran.append(kw["user_prompt"])
    pc._new_engine = Engine
    ask(pc, text, mode, **options)
    assert ran == [text] and not pc.done and not pc.events


def test_works_while_agent_drives_the_computer(pc):
    class Busy:
        status = "running"
    pc._runs["khac"], pc._modes["khac"] = Busy(), "agent"
    ask(pc, "tắt tiếng")
    assert FakeSpeaker.box.muted is True


def test_known_apps_are_openable():
    assert all(calc.fold(name) == name for name in [*apps.KNOWN, *apps.ALIASES])


@pytest.mark.skipif(sys.platform != "win32", reason="gọi thẳng vào Windows")
def test_real_windows_calls():
    """Máy CI không có loa: hoặc chạy được, hoặc báo lỗi hiểu được, không làm sập tiến trình."""
    try:
        with windows.Speaker() as speaker:
            speaker.level = 30
            assert abs(speaker.level - 30) <= 1
    except OSError as exc:
        assert "loa" in str(exc)
    assert windows.shortcuts()
    try:
        assert 5 <= windows.set_brightness(50)[1] <= 100
    except OSError as exc:
        assert "độ sáng" in str(exc)


# ---------- hẹn giờ ----------
@pytest.fixture
def center(tmp_path):
    events, clock_now = [], [1_800_000_000.0]

    async def broadcast(evt):
        events.append(evt)
    timers = TimerCenter(tmp_path / "t.json", broadcast, now=lambda: clock_now[0])
    timers.events, timers.clock, timers.path = events, clock_now, tmp_path / "t.json"
    return timers


def test_timer_rings_then_goes_quiet(center):
    center.add("timer", "Hẹn giờ", seconds=60)
    assert center.due() == []
    center.clock[0] += 61
    assert [f["label"] for f in center.due()] == ["Hẹn giờ"]
    assert center.state()["items"] == [] and len(center.state()["ringing"]) == 1
    assert center.silence() == 1 and center.state()["ringing"] == []


def test_repeating_reminder_comes_back(center):
    center.add("reminder", "Uống nước", seconds=2700, every=2700)
    for _ in range(3):
        center.clock[0] += 2701
        assert len(center.due()) == 1
        assert len(center.state()["items"]) == 1
    assert len(center.state()["ringing"]) == 1


def test_timers_survive_a_restart_and_late_ones_do_not_ring(center):
    center.add("alarm", "Báo thức", seconds=600)

    async def broadcast(_evt):
        pass
    again = TimerCenter(center.path, broadcast, now=lambda: center.clock[0] + 7200)
    fired = again.due()
    assert fired[0]["late"] is True and again.state()["ringing"] == []


def test_broken_file_does_not_stop_the_app(center):
    center.path.write_text("[1, 2", encoding="utf-8")
    assert TimerCenter(center.path, None).state()["items"] == []


def test_loop_tells_the_app(center):
    async def main():
        center.add("timer", "Hẹn giờ", seconds=1)
        center.clock[0] += 2
        center.start()
        await asyncio.sleep(0.05)
        await center.stop()
    asyncio.run(main())
    assert [e["type"] for e in center.events] == ["timer_ring", "timers"]


def test_cancel_by_voice(pc):
    ask(pc, "đặt báo thức 6 giờ 30 sáng mai")
    ask(pc, "hẹn giờ 10 phút")
    assert "Không có báo thức nào vào giờ đó" in ask(pc, "hủy báo thức 7 giờ sáng")["messages"][-1]["content"]
    ask(pc, "hủy báo thức 6 giờ 30 sáng")
    assert [i["kind"] for i in pc.timers.state()["items"]] == ["timer"]
    ask(pc, "dừng hẹn giờ")
    assert pc.timers.state()["items"] == []


# ---------- qua API ----------
def test_api_lists_and_cancels(monkeypatch):
    from fastapi.testclient import TestClient

    import main
    with TestClient(main.app, headers={"X-Glass-Token": main.AUTH_TOKEN}) as client:
        assert len(client.get("/api/local-actions").json()["actions"]) == len(registry.catalog())
        item = main.timers.add("timer", "Hẹn giờ", seconds=600)
        with client.websocket_connect(f"/ws/agent?token={main.AUTH_TOKEN}") as ws:
            assert ws.receive_json()["timers"]["items"][0]["id"] == item["id"]
        assert client.delete(f"/api/timers/{item['id']}").json()["timers"]["items"] == []


def test_phone_command_is_done_at_once(monkeypatch):
    import main
    monkeypatch.setattr(windows, "lock", lambda: None)
    monkeypatch.setitem(main.store.config["settings"], "local_confirm", "off")
    reports = []

    async def on_status(state, text, **_more):
        reports.append((state, text))
    assert asyncio.run(main._start_agent_from_mobile("khóa máy tính", on_status))["ok"]
    assert reports[0][0] == "running" and reports[-1] == ("done", "Đã khóa màn hình.")
