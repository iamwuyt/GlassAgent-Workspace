"""Đọc từng nút của cửa sổ Windows: chọn đúng phần tử, xét an toàn theo tên thật, và chạy thử với cửa sổ thật trên Windows."""
import asyncio
import json
import subprocess
import sys
import time

import pytest

import agent_engine
import context_packer
import ui_tree
from test_agent_reliability import DONE, engine, script  # noqa: F401
from test_orange import decide
from test_safety import calm  # noqa: F401


def item(i, role, name, rect, **kw):
    return {"id": i, "role": role, "name": name, "auto_id": "", "rect": rect, "password": False, "focused": False, **kw}


VIEW = {"hwnd": 7, "window": "Soạn thư", "program": "app.exe", "rect": [0, 0, 1000, 800], "elements": [
    item(1, "dòng", "Thư của Lan: nhờ anh chuyển tiền giúp em trước thứ Sáu nhé", [0, 0, 600, 400]),
    item(2, "nút", "Lưu", [100, 100, 80, 30]), item(3, "nút", "Thanh toán", [300, 100, 80, 30]), item(4, "ô nhập", "Mật khẩu", [100, 200, 200, 30], password=True),
    item(5, "ô nhập", "", [100, 300, 200, 30], auto_id="txtNote", focused=True), item(6, "nút", "Gửi", [500, 100, 80, 30]), item(7, "nút", "Lưu", [700, 100, 80, 30]),
]}


def test_aims_at_the_middle_and_knows_what_it_touches():
    action, target = ui_tree.aim({"type": "click", "element_id": 2, "px": [1, 1]}, VIEW, (1000, 800))
    assert action["px"] == [140, 115] and target["name"] == "Lưu" and (action["x"], action["y"]) == (140, 144)
    assert ui_tree.aim({"type": "click", "x": 340, "y": 140}, VIEW, (1000, 800))[1]["name"] == "Thanh toán"
    assert ui_tree.aim({"type": "type_text", "text": "a"}, VIEW, (1000, 800))[1]["id"] == 5
    assert "px" not in ui_tree.aim({"type": "click", "x": 1, "y": 1, "px": [9, 9]}, VIEW, (1000, 800))[0]
    assert ui_tree.aim({"type": "press_key", "key": "tab"}, VIEW, (1000, 800))[1] is None
    with pytest.raises(LookupError):
        ui_tree.aim({"type": "click", "element_id": 99}, VIEW, (1000, 800))
    assert ui_tree.aim({"type": "click", "x": 5, "y": 5}, None, (1000, 800))[1] is None


def test_finds_the_same_button_after_the_window_moves():
    second = VIEW["elements"][6]
    mark = ui_tree.anchor(VIEW, second)
    assert mark == {"role": "nút", "name": "Lưu", "nth": 1}
    moved = {**VIEW, "elements": [{**e, "rect": [e["rect"][0] + 50, *e["rect"][1:]]} for e in VIEW["elements"]]}
    assert ui_tree.find(moved, mark)["rect"][0] == 750
    assert ui_tree.find(moved, {"role": "ô nhập", "name": "Tên mới", "auto_id": "txtNote"})["id"] == 5
    assert ui_tree.find(moved, {"role": "nút", "name": "Xóa"}) is None


def test_drops_what_nobody_can_click():
    front = {"handles": [1], "rect": [0, 0, 500, 500], "covered": [[0, 0, 50, 50]]}
    raw = [{k: v for k, v in item(0, role, name, rect).items() if k != "id"} for role, name, rect in (
        ("nút", "Bị GlassAgent che", [10, 10, 20, 20]), ("nút", "Ngoài khung", [900, 10, 20, 20]), ("nút", "", [100, 100, 20, 20]),
        ("ô nhập", "", [200, 100, 20, 20]), ("nút", "OK", [300, 100, 20, 20]), ("nút", "OK", [300, 100, 20, 20]), ("nút", "Dẹt", [300, 100, 20, 1]))]
    assert [(e["id"], e["role"], e["name"]) for e in ui_tree._tidy(raw, front)] == [(1, "ô nhập", ""), (2, "nút", "OK")]


def test_a_frozen_app_does_not_freeze_lumi():
    started = time.monotonic()
    with pytest.raises(TimeoutError):
        ui_tree._limited(lambda: time.sleep(5), 0.1)
    assert time.monotonic() - started < 1


def test_long_windows_fit_and_keep_what_matters():
    many = {**VIEW, "elements": [item(i, "mục", f"Tệp số {i} có tên khá là dài để tốn chỗ", [0, i, 10, 10]) for i in range(1, 300)]
            + [item(300, "ô nhập", "Tìm", [0, 0, 10, 10]), item(301, "nút", "Xuất báo cáo", [0, 0, 10, 10])]}
    text = context_packer.window_block(many, 900, "xuất báo cáo tháng")
    assert context_packer.estimate_tokens(text) <= 900 and '[300] ô nhập "Tìm"' in text and '[301] nút "Xuất báo cáo"' in text and "đã lược" in text
    assert "dùng tọa độ" in context_packer.window_block(None, 900)


def play(engine, monkeypatch, replies, views=(VIEW,), prompt="việc", heal=None):
    done, left = [], list(views)
    monkeypatch.setattr(agent_engine, "capture_screen_base64", lambda: ("", 1000, 800))
    monkeypatch.setattr(ui_tree, "read_window", lambda: left.pop(0) if len(left) > 1 else left[0])
    monkeypatch.setattr(agent_engine, "execute_action", lambda action, _cancel=None: done.append(action) or "ok")
    asked = script(engine, [{"mode": "desktop_vision", "plan": ["x"]}, *replies] if replies else heal)

    async def main():
        async def emit(_evt):
            pass
        await engine.start_run(engine.store.create_session()["id"], prompt, emit, autonomy_mode="full_auto")
        await asyncio.wait_for(engine._current_task, 20)
    asyncio.run(main())
    return done, json.dumps(asked, ensure_ascii=False, default=str)


def do(**action):
    return {"thought": "làm", "action": action}


def test_agent_clicks_by_number(engine, monkeypatch):
    moved = {**VIEW, "elements": [{**VIEW["elements"][1], "rect": [400, 400, 80, 30]}]}
    done, prompts = play(engine, monkeypatch, [do(type="click", element_id=2), DONE], [VIEW, moved])
    assert done[0]["px"] == [440, 415] and done[0]["label"] == "Lưu"  # cửa sổ vừa dời chỗ thì bấm chỗ mới
    assert '[2] nút \\"Lưu\\"' in prompts.replace("\\\\", "\\") and "(mật khẩu)" in prompts


def test_a_button_that_vanished_is_not_clicked(engine, monkeypatch):
    done, prompts = play(engine, monkeypatch, [do(type="click", element_id=2), do(type="click", element_id=50), DONE], [VIEW, {**VIEW, "elements": []}])
    assert not done and "không còn thấy nút “Lưu”" in prompts and "Không có phần tử số 50" in prompts


@pytest.mark.parametrize("action", [
    {"type": "click", "element_id": 3}, {"type": "click", "x": 340, "y": 140, "label": "Tiếp tục"}, {"type": "type_text", "element_id": 4, "text": "abc"},
])
def test_red_goes_by_the_real_name(engine, monkeypatch, action):
    held = []

    async def hold(_emit, kind, _title, body, **_kw):
        held.append(kind)
        return False
    engine._hold = hold
    done, _ = play(engine, monkeypatch, [do(**action), DONE])
    assert held == ["red"] and not done


def test_orange_goes_by_the_real_name(engine, monkeypatch):
    cards = decide(engine, "deny")
    done, _ = play(engine, monkeypatch, [do(type="click", x=540, y=140, label="biểu tượng máy bay giấy"), do(type="click", x=10, y=10, label="mở thư"), DONE])
    assert len(cards) == 1 and [a["label"] for a in done] == ["mở thư"]  # tên dài của lá thư không bị coi là nút bấm


def by_text(engine, monkeypatch, replies, **key):
    """Vai nhìn màn hình dùng key Gemini; ghi lại từng lượt hỏi là loại việc gì và có kèm ảnh không."""
    config = engine.store.config
    config["model_roles"]["vision"] = {"provider": "gemini", "model": "gemini-auto"}
    config["providers"]["gemini"]["keys"] = [{"id": "g1", "label": "g1", "key": "K", "enabled": True, "status": "ok", **key}]
    asked, real = [], engine._ask_json

    async def spy(**kw):
        if kw["role"] == "vision":
            asked.append((kw["kind"], kw["image_base64"] is not None))
        return await real(**kw)
    engine._ask_json = spy
    done, _ = play(engine, monkeypatch, replies)
    return asked, done


def test_buttons_are_picked_from_text_and_the_end_is_checked_on_a_picture(engine, monkeypatch):
    asked, done = by_text(engine, monkeypatch, [do(type="click", element_id=2), DONE, DONE])
    assert asked == [("tap", False), ("tap", False), ("step", True)] and len(done) == 1


def test_text_step_asks_for_a_picture_when_unsure(engine, monkeypatch):
    asked, done = by_text(engine, monkeypatch, [do(type="look"), do(type="click", x=140, y=144, label="Lưu"), do(type="click", x=1, y=1), do(type="click", element_id=2), DONE, DONE])
    assert asked == [("tap", False), ("step", True)] * 3 and [a["label"] for a in done] == ["Lưu", "Lưu"]


def test_a_repeated_click_calls_a_strong_model_with_a_picture(engine, monkeypatch):
    asked, _ = by_text(engine, monkeypatch, [do(type="click", element_id=2), do(type="click", element_id=2), do(type="wait", seconds=0), DONE, DONE])
    assert asked[:3] == [("tap", False), ("tap", False), ("plan", True)]


def test_paid_keys_always_look_at_the_screen(engine, monkeypatch):
    asked, _ = by_text(engine, monkeypatch, [do(type="click", element_id=2), DONE], billing_tier="paid")
    assert asked == [("step", True)] * 2


def test_groq_looks_first_then_the_planner_replans(engine, monkeypatch):
    config = engine.store.config
    config["model_roles"]["coordinator"] = {"provider": "groq", "model": "groq-auto"}
    config["providers"]["groq"]["keys"] = [{"id": "q1", "label": "q1", "key": "K", "enabled": True, "status": "ok"}]
    looked = []

    async def complete(**kw):
        looked.append((kw["role"], kw["kind"], kw["image_base64"]))
        return "Có hộp thoại xin quyền đang che nút Lưu.", {}
    monkeypatch.setattr(engine.llm, "complete", complete)
    monkeypatch.setattr(agent_engine, "capture_screen_base64", lambda: ("ANH", 1000, 800))
    asked = script(engine, [{"new_mode": "desktop_vision", "reason_vi": "đóng hộp thoại", "new_plan": ["Đóng hộp thoại"]}])

    async def main():
        async def emit(_evt):
            pass
        return await engine._replan_from_obstacle(
            session_id=engine.store.create_session()["id"], user_prompt="Lưu tệp", current_mode="desktop_vision",
            obstacle_reason="bấm 3 lần không đổi", history_lines=[], coord_tag="x", emit=emit)
    assert asyncio.run(main())["new_plan"] == ["Đóng hộp thoại"]
    assert looked == [("vision", "step", "ANH")] and asked[0]["kind"] == "plan" and asked[0]["image_base64"] is None
    assert "hộp thoại xin quyền" in asked[0]["user_prompt"]


FORM = r"""
Add-Type -AssemblyName System.Windows.Forms, System.Drawing
$f = New-Object Windows.Forms.Form; $f.Text = 'GlassAgent thu nut'; $f.StartPosition = 'Manual'; $f.Location = '80,80'; $f.Size = '520,320'; $f.TopMost = $true
$t = New-Object Windows.Forms.TextBox; $t.Name = 'txtName'; $t.AccessibleName = [string]::Concat('H', [char]0x1ECD, ' t', [char]0x00EA, 'n'); $t.Location = '20,20'; $t.Width = 200; $f.Controls.Add($t)
$p = New-Object Windows.Forms.TextBox; $p.Name = 'txtPass'; $p.UseSystemPasswordChar = $true; $p.Location = '20,60'; $p.Width = 200; $f.Controls.Add($p)
$c = New-Object Windows.Forms.CheckBox; $c.Text = 'Nho toi'; $c.Location = '20,100'; $f.Controls.Add($c)
$b = New-Object Windows.Forms.Button; $b.Name = 'btnSave'; $b.Text = 'Luu lai'; $b.Location = '20,140'; $b.Add_Click({ $f.Text = 'Da luu ' + $t.Text }); $f.Controls.Add($b)
$d = New-Object Windows.Forms.Button; $d.Text = 'Bi mo'; $d.Enabled = $false; $d.Location = '140,140'; $f.Controls.Add($d)
$f.Add_Shown({ $f.Activate() }); [void]$f.ShowDialog()
"""


@pytest.mark.skipif(sys.platform != "win32", reason="chỉ có cửa sổ thật trên Windows")
def test_reads_and_clicks_a_real_window(tmp_path):
    import computer_use
    form = tmp_path / "form.ps1"
    form.write_text(FORM, encoding="utf-8-sig")
    proc = subprocess.Popen(["powershell", "-NoProfile", "-STA", "-ExecutionPolicy", "Bypass", "-File", str(form)])

    def wait_for(ready, what):
        view = None
        for _ in range(80):
            view = ui_tree.read_window()
            if view and ready(view):
                return view
            time.sleep(0.5)
        raise AssertionError(f"không thấy {what}: {view and (view['window'], view['elements'][:20])}")
    try:
        view = wait_for(lambda v: v["window"] == "GlassAgent thu nut" and len(v["elements"]) >= 4, "cửa sổ mẫu")
        names = {(e["role"], e["name"] or e["auto_id"]): e for e in view["elements"]}
        assert ("nút", "Luu lai") in names and ("ô đánh dấu", "Nho toi") in names and ("ô nhập", "Họ tên") in names and ("nút", "Bi mo") not in names, list(names)
        assert [e["auto_id"] for e in view["elements"] if e["password"]] == ["txtPass"]
        screen = computer_use.get_screen_size()
        write, _ = ui_tree.aim({"type": "type_text", "element_id": names[("ô nhập", "Họ tên")]["id"], "text": "Lan"}, view, screen)
        computer_use.execute_action(write)
        save, target = ui_tree.aim({"type": "click", "element_id": names[("nút", "Luu lai")]["id"]}, view, screen)
        assert ui_tree.anchor(view, target) == {"role": "nút", "name": "Luu lai", "auto_id": "btnSave"}
        computer_use.execute_action(save)
        wait_for(lambda v: v["window"] == "Da luu Lan", "tên mới sau khi bấm")
    finally:
        proc.kill()
