"""Kĩ Năng Lumi đã học: lưu, tách chỗ thay đổi, chạy lại không tốn token, tự tìm lại nút, chặn Tầng Đỏ, luôn hỏi Tầng Cam."""
import asyncio
import json
import time

import pytest
from fastapi.testclient import TestClient

import agent_engine
import computer_use
import run_log
import skill_sync
import ui_tree
from skills import skill_compiler, skill_runner, skill_store
from skills.skill_store import SkillStore, example_ask, read_phrase
from test_agent_reliability import DONE, engine, script  # noqa: F401
from test_orange import decide
from test_safety import calm, play as play_web  # noqa: F401
from test_ui_tree import VIEW, do, item, play as play_window


@pytest.fixture(autouse=True)
def fresh(tmp_path, monkeypatch):
    monkeypatch.setenv("GLASS_HOME", str(tmp_path / "home"))
    monkeypatch.setattr(skill_runner, "FIND_SEC", 0.5)
    monkeypatch.setattr(skill_runner, "POLL_SEC", 0.02)
    monkeypatch.setattr(skill_runner, "get_screen_size", lambda: (1000, 800))
    monkeypatch.setattr(skill_runner, "capture_screen_base64", lambda: ("", 1000, 800))
    return SkillStore()


def web(tag, text, i=1, **kw):
    return {"id": i, "tag": tag, "text": text, **kw}


SHOP = {"title": "Shop", "url": "https://shop.vn/", "text": "x", "elements": [web("input", "Tìm sản phẩm", 1, inputType="text"), web("button", "Lọc giá", 2), web("button", "Xóa lọc", 3)]}


def trace(*actions, page=SHOP):
    return [skill_compiler.note(a, page=page) for a in actions]


GOTO = {"type": "cdp_goto", "url": "https://shop.vn/"}
TYPE = {"type": "cdp_type", "element_id": 1, "text": "tai nghe", "press_enter": True}
FILTER = {"type": "cdp_click", "element_id": 2}
ASK = "Lumi ơi, tìm tai nghe trên shop rồi lọc giá giúp mình"


def saved(store, prompt=ASK, steps=(GOTO, TYPE, FILTER), **kw):
    skill = store.draft(skill_compiler.build(prompt, trace(*steps), tokens=9000, **kw))
    return store.update(skill["id"], keep=True)


# ---------------- đóng gói ----------------

def test_what_changes_becomes_a_slot(fresh):
    skill = saved(fresh)
    assert skill["phrase"] == "tìm {{từ khóa}} trên shop rồi lọc giá" and skill["params"] == [{"name": "từ khóa", "example": "tai nghe"}]
    assert skill["steps"][1]["text"] == "{{từ khóa}}" and skill["steps"][2]["mark"] == {"tag": "button", "text": "Lọc giá"}
    assert example_ask(skill) == "tìm tai nghe trên shop rồi lọc giá"
    assert (fresh.folder / f"{skill['id']}.json").exists()


def test_only_the_steps_that_mattered_are_kept():
    built = skill_compiler.build(ASK, trace(
        {"type": "cdp_goto", "url": "https://sai.vn/"}, GOTO, {"type": "cdp_read"}, {"type": "wait", "seconds": 2}, {"type": "cdp_click", "element_id": 3}, {"type": "cdp_back"},
        {**TYPE, "text": "tai", "press_enter": False}, TYPE, {"type": "cdp_scroll"}, FILTER))
    assert [s["type"] for s in built["steps"]] == ["cdp_goto", "cdp_type", "cdp_click"] and built["steps"][0]["url"] == "https://shop.vn/"


def test_a_page_already_open_is_opened_again_next_time():
    built = skill_compiler.build(ASK, trace(TYPE, FILTER, FILTER))
    assert built["steps"][0] == {"type": "cdp_goto", "url": "https://shop.vn/"}


def test_words_inside_an_address_are_slots_too():
    go = {"type": "cdp_goto", "url": "https://shop.vn/tim?q=tai+nghe+kh%C3%B4ng+d%C3%A2y&sort=gia"}
    built = skill_compiler.build("Tìm tai nghe không dây trên shop", trace(go, FILTER, FILTER))
    assert built["steps"][0]["url"] == "https://shop.vn/tim?q={{từ khóa}}&sort=gia"
    assert skill_compiler.fill(built["steps"][0], {"từ khóa": "bàn & ghế"})["url"] == "https://shop.vn/tim?q=b%C3%A0n%20%26%20gh%E1%BA%BF&sort=gia"


@pytest.mark.parametrize("steps", [
    (GOTO, FILTER),  # quá ngắn
    (GOTO, TYPE, {"type": "write_file", "path": "a.txt", "content": "x"}, FILTER),  # nội dung do AI soạn
    (GOTO, {**TYPE, "text": "Kính gửi anh chị, " * 10}, FILTER),
    (GOTO, {"type": "cdp_switch_tab", "index": 1}, TYPE, FILTER),
])
def test_what_cannot_be_repeated_is_not_offered(steps):
    assert skill_compiler.build(ASK, trace(*steps)) is None


@pytest.mark.parametrize("page,action", [
    ({**SHOP, "elements": [web("input", "Mật khẩu", 1, inputType="password", field="password")]}, {"type": "cdp_type", "element_id": 1, "text": "a"}),
    ({**SHOP, "elements": [web("button", "Thanh toán", 1)]}, {"type": "cdp_click", "element_id": 1}),
    ({**SHOP, "url": "https://ebank.vietcombank.com.vn/", "elements": [web("button", "Tiếp tục", 1)]}, {"type": "cdp_click", "element_id": 1}),
])
def test_red_work_is_never_saved(page, action):
    assert skill_compiler.build(ASK, [*trace(GOTO, TYPE, FILTER), *trace(action, page=page)]) is None


def test_red_tools_are_never_saved():
    call = {"type": "mcp_call", "server": "x", "tool": "y", "arguments": {}}
    assert skill_compiler.build(ASK, trace(GOTO, TYPE, call)) and skill_compiler.build(ASK, trace(GOTO, TYPE, call), mcp_tier=lambda _a: "red") is None


# ---------------- câu gọi ----------------

@pytest.mark.parametrize("said,value", [
    ("tìm loa kéo trên shop rồi lọc giá", "loa kéo"), ("Lumi ơi tìm “Loa JBL” trên shop, rồi lọc giá với nhé", "Loa JBL"), ("tim ban phim tren shop roi loc gia", "ban phim"),
])
def test_understands_the_same_ask_with_other_words(said, value):
    assert read_phrase("tìm {{từ khóa}} trên shop rồi lọc giá", said) == {"từ khóa": value}


@pytest.mark.parametrize("said", ["tìm loa kéo trên shop", "tìm trên shop rồi lọc giá", "tìm loa trên chợ rồi lọc giá", "tím loa trên shop rồi lọc giá", "loa"])
def test_other_asks_do_not_run_it(said):
    assert read_phrase("tìm {{từ khóa}} trên shop rồi lọc giá", said) is None


def test_keeps_the_marks_people_typed():
    assert read_phrase("nhắn cho Lan là {{nội dung}}", "Nhắn cho Lan là chúc ngủ ngon, mai gặp!") == {"nội dung": "chúc ngủ ngon, mai gặp!"}


def test_editing_the_ask(fresh):
    skill = saved(fresh)
    assert fresh.update(skill["id"], phrase="kiếm  {{ từ khóa }}  ở shop quen")["phrase"] == "kiếm {{từ khóa}} ở shop quen"
    assert fresh.match("kiếm loa ở shop quen")[1] == {"từ khóa": "loa"}
    for bad in ("kiếm {{tên lạ}} ở shop", "{{từ khóa}} nhé", "{{từ khóa}} {{từ khóa}} ở shop quen", "tăng âm lượng"):
        with pytest.raises(ValueError):
            fresh.update(skill["id"], phrase=bad)
    assert fresh.update(skill["id"], phrase="xem hàng ở shop quen") and fresh.match("xem hàng ở shop quen")[1] == {}


def test_off_deleted_restored_and_drafts(fresh):
    skill = saved(fresh)
    fresh.update(skill["id"], enabled=False)
    assert not fresh.match(ASK) and fresh.list()
    fresh.update(skill["id"], enabled=True)
    fresh.delete(skill["id"])
    assert not fresh.match(ASK) and not fresh.list() and fresh.restore(skill["id"]) and fresh.match(ASK)
    draft = fresh.draft(skill_compiler.build("mở shop xem hàng mới", trace(GOTO, TYPE, FILTER)))
    assert not fresh.match("mở shop xem hàng mới") and fresh.get(draft["id"]) and len(fresh.list()) == 1
    old = json.loads((fresh.folder / f"{draft['id']}.json").read_text(encoding="utf-8"))
    (fresh.folder / f"{draft['id']}.json").write_text(json.dumps({**old, "created_at": time.time() - 9 * 86400}), encoding="utf-8")
    assert fresh.get(draft["id"]) is None
    (fresh.folder / "hong.json").write_text("{", encoding="utf-8")
    (fresh.folder / "la.json").write_text(json.dumps({**skill, "id": "la", "steps": [{"type": "cdp_type", "text": "{{chưa khai}}"}]}), encoding="utf-8")
    assert len(fresh.list()) == 1
    again = saved(fresh)  # học lại đúng câu cũ thì thay bản cũ
    assert [s["id"] for s in fresh.list()] == [again["id"]]


# ---------------- học rồi chạy lại ----------------

OPEN = {"thought": "mở", "action": GOTO}


def learn(engine, prompt="tìm tai nghe trên shop rồi lọc giá", replies=None):
    """Để AI (giả) làm một lần, rồi đồng ý lưu Kĩ Năng Lumi đề nghị."""
    events, *_ = play_web(engine, replies or [OPEN, {"action": TYPE}, {"action": FILTER}, DONE], pages=(SHOP,), prompt=prompt)
    offered = [e["skill_offer"] for e in events if e.get("skill_offer")]
    assert len(offered) == 1
    return engine.skills.update(offered[0], keep=True)


def test_the_second_time_costs_no_token(engine):
    skill = learn(engine)
    events, log, done, asked = play_web(engine, [], pages=(SHOP,), prompt="Tìm loa kéo trên shop rồi lọc giá")
    assert not asked and done == ["goto", "type 1", "click 2"]
    assert [(e["tier"], e["status"]) for e in log if e["kind"] == "step"] == [("green", "ok")] * 3
    last = [e for e in events if e["type"] == "agent_message"][-1]
    assert last["model"] == "0 token" and "Kĩ Năng" in last["content"] and "skill_offer" not in last
    now = engine.skills.get(skill["id"])
    assert now["runs"] == 1 and now["tokens_saved"] == skill["tokens"] > 1000


def test_typed_words_follow_the_new_ask(engine):
    learn(engine)
    typed = []

    def watch():
        async def type_text(_n, text, _enter):
            typed.append(text)
            return SHOP
        engine.cdp.type_text = type_text
    play_web(engine, [], pages=(SHOP,), prompt="Tìm loa kéo trên shop rồi lọc giá", before=watch)
    assert typed == ["loa kéo"]


def test_a_renamed_button_costs_one_question_and_is_remembered(engine):
    skill = learn(engine)
    new = {**SHOP, "elements": [SHOP["elements"][0], web("button", "Khoảng giá", 7), SHOP["elements"][2]]}
    _, _, done, asked = play_web(engine, [], pages=(new,), prompt="tìm loa trên shop rồi lọc giá", heal=[{"found": True, "element_id": 7}])
    assert done == ["goto", "type 1", "click 7"] and len(asked) == 1 and "Lọc giá" in asked[0]["user_prompt"]
    assert engine.skills.get(skill["id"])["steps"][2]["mark"]["text"] == "Khoảng giá"
    _, _, done, asked = play_web(engine, [], pages=(new,), prompt="tìm loa trên shop rồi lọc giá")
    assert done[-1] == "click 7" and not asked


def test_when_the_button_is_gone_ai_finishes_the_job(engine):
    learn(engine)
    gone = {**SHOP, "elements": SHOP["elements"][:1]}
    events, _, done, asked = play_web(engine, [], pages=(gone,), prompt="tìm loa trên shop rồi lọc giá", heal=[{"found": False}, DONE])
    assert done == ["goto", "type 1"] and len(asked) == 2 and "bị kẹt" in asked[1]["user_prompt"]
    assert any("làm nốt bằng AI" in str(e.get("content")) for e in events)
    assert engine.skills.list()[0]["runs"] == 0


def test_sending_always_asks_even_when_asking_is_off(engine):
    engine.store.config["settings"]["orange_ask"] = False
    learn(engine, "lọc rồi xóa bộ lọc ở shop quen", [OPEN, {"action": FILTER}, {"action": {"type": "cdp_click", "element_id": 3}}, DONE])
    cards = decide(engine, "deny")
    events, _, done, asked = play_web(engine, [], pages=(SHOP,), prompt="lọc rồi xóa bộ lọc ở shop quen")
    assert len(cards) == 1 and "Xóa lọc" in cards[0]["description"] and cards[0]["can_always"] is False
    assert done == ["goto", "click 2"] and not asked and any("không cho phép" in str(e.get("content")) for e in events)


def test_red_screens_stop_a_saved_skill(engine):
    skill = learn(engine)
    file = engine.skills.folder / f"{skill['id']}.json"
    data = json.loads(file.read_text(encoding="utf-8"))
    data["steps"][2]["mark"]["text"] = "Thanh toán"  # có người sửa tệp
    file.write_text(json.dumps(data), encoding="utf-8")
    held = []

    async def hold(_emit, kind, *_a, **_kw):
        held.append(kind)
        return False
    engine._hold = hold
    pay = {**SHOP, "elements": [SHOP["elements"][0], web("button", "Thanh toán", 2)]}
    _, _, done, _ = play_web(engine, [], pages=(pay,), prompt="tìm loa trên shop rồi lọc giá")
    assert held == ["red"] and done == ["goto", "type 1"]


@pytest.mark.parametrize("spoil", ["red", "long", "stopped"])
def test_not_offered_when_it_should_not_be(engine, spoil):
    replies = [OPEN, {"action": TYPE}, {"action": FILTER}, DONE]
    if spoil == "long":
        replies[-1] = {"done": True, "final_answer": "Đây là bản tổng hợp rất dài. " * 30}
    if spoil == "red":
        async def hold(*_a, **_kw):
            return True
        engine._hold = hold
        replies.insert(1, {"action": {"type": "cdp_click", "element_id": 4}})
    if spoil == "stopped":
        engine.store.config["settings"]["max_steps"] = 3
        replies.pop()
    page = {**SHOP, "elements": [*SHOP["elements"], web("button", "Thanh toán", 4)]}
    events, *_ = play_web(engine, replies, pages=(page,), prompt="tìm tai nghe trên shop rồi lọc giá")
    assert not [e for e in events if e.get("skill_offer")]


def test_windows_apps_replay_by_button_name(engine, monkeypatch):
    engine.store.config["settings"]["auto_minimize_to_pill"] = False
    ask = "xuất báo cáo bán hàng tháng này"
    monkeypatch.setattr(computer_use, "get_screen_size", lambda: (1000, 800))
    done, _ = play_window(engine, monkeypatch, [do(type="click", element_id=2), do(type="type_text", element_id=5, text="thang nay"), do(type="click", x=500, y=750, label="biểu tượng"), DONE], prompt=ask)
    draft = next(s for s in engine.skills._all() if s.get("draft"))
    assert [s.get("mark") for s in draft["steps"]] == [{"role": "nút", "name": "Lưu"}, {"role": "ô nhập", "auto_id": "txtNote"}, None]
    assert draft["steps"][2]["rel"] == [0.5, 0.75]
    engine.skills.update(draft["id"], keep=True)
    moved = {**VIEW, "rect": [200, 0, 800, 800], "elements": [{**e, "rect": [e["rect"][0] + 200, *e["rect"][1:]]} for e in VIEW["elements"]]}
    monkeypatch.setattr(skill_runner, "execute_action", lambda action, _cancel=None: again.append(action) or "ok")
    again = []
    _, prompts = play_window(engine, monkeypatch, [], [moved], prompt=ask)
    assert prompts == "[]" and [a["px"] for a in again] == [[340, 115], [400, 315], [600, 600]]


def test_a_window_button_that_moved_away_is_found_by_ai(engine, monkeypatch):
    engine.store.config["settings"]["auto_minimize_to_pill"] = False
    ask = "lưu lại rồi ghi chú giúp"
    play_window(engine, monkeypatch, [do(type="click", element_id=2), do(type="click", element_id=5), do(type="click", element_id=2), DONE], prompt=ask)
    skill = next(s for s in engine.skills._all())
    engine.skills.update(skill["id"], keep=True)
    again = []
    monkeypatch.setattr(skill_runner, "execute_action", lambda action, _cancel=None: again.append(action) or "ok")
    new = {**VIEW, "elements": [item(1, "nút", "Lưu thay đổi", [0, 0, 100, 20]), VIEW["elements"][4]]}
    _, prompts = play_window(engine, monkeypatch, [], [new], prompt=ask, heal=[{"found": True, "element_id": 1}])
    assert len(json.loads(prompts)) == 2 and len(again) == 3  # hai bước dùng nút cũ, mỗi bước hỏi một lần
    assert [s["mark"].get("name") for s in engine.skills.get(skill["id"])["steps"]] == ["Lưu thay đổi", None, "Lưu thay đổi"]


# ---------------- giao diện và điện thoại ----------------

def test_api_and_phones(fresh):
    import main
    head = {"X-Glass-Token": main.AUTH_TOKEN}
    client = TestClient(main.app)
    draft = fresh.draft(skill_compiler.build(ASK, trace(GOTO, TYPE, FILTER), tokens=5000))
    url = f"/api/skills/{draft['id']}"
    assert client.get("/api/skills", headers=head).json() == {"skills": []} and client.get(url, headers=head).json()["skill"]["draft"] is True
    view = client.patch(url, headers=head, json={"keep": True}).json()["skills"][0]
    assert view["steps"] == ["Chrome CDP mở trang: https://shop.vn/", "Nhập vào “Tìm sản phẩm” trên trang web: \"{{từ khóa}}\"", "Bấm “Lọc giá” trên trang web"]
    assert client.patch(url, headers=head, json={"phrase": "ngắn"}).status_code == 400
    listed = skill_sync.playbook_list_frame(main.store)["payload"]["playbooks"][0]
    assert listed["id"] == f"skill:{draft['id']}" and skill_sync.run_prompt_for(main.store, playbook_id=listed["id"]) == view["ask"]
    backup = client.get("/api/backup/export", headers=head).json()["backup"]
    assert client.delete(url, headers=head).json() == {"skills": []}
    assert client.post(f"{url}/restore", headers=head).json()["skills"][0]["id"] == draft["id"]
    (fresh.folder / f"{draft['id']}.json").unlink()
    client.post("/api/backup/import", headers=head, json={"data": backup, "merge": True})
    assert [s["id"] for s in fresh.list()] == [draft["id"]]
    assert client.get("/api/skills/khongco", headers=head).json() == {"skill": None}


def test_exact_local_commands_win_over_skills_and_skills_over_guesses(fresh, engine, monkeypatch):
    from run_pool import RunPool
    guessed, ran = [], []

    class Local:
        @staticmethod
        def asked(_sid):
            return False

        @staticmethod
        def match(prompt):
            return "x" if prompt == "chụp màn hình" else None

        @staticmethod
        def guess(prompt, *_a):
            guessed.append(prompt)
    pool = RunPool(lambda: engine, Local())
    monkeypatch.setattr(pool, "_start_ai", lambda *a: asyncio.sleep(0, ran.append(a[1])))
    saved(fresh)
    for prompt in (ASK, "chụp màn hình", "việc khác hẳn"):
        asyncio.run(pool.start_run("s", prompt, None))
    assert guessed == ["chụp màn hình", "việc khác hẳn"] and ran == [ASK, "chụp màn hình", "việc khác hẳn"]
