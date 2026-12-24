"""Tầng Đỏ khóa cứng kể cả khi chạy tự động; Smart Stop tự dừng đúng lúc và tự chạy tiếp khi hết lý do."""
import asyncio
import time

import pytest

import agent_engine
import computer_use
import context_packer
import run_log
import safety
from test_agent_reliability import DONE, engine, script  # noqa: F401


def click(label, **kw):
    return safety.red_reason({"type": "cdp_click", "element_id": 1}, label=label, **kw)


@pytest.mark.parametrize("label", ["Chuyển tiền", "Nhập mã OTP", "Mật khẩu", "Password", "Thanh toán ngay", "Mã PIN", "PIN", "Nhập PIN mới", "Số thẻ tín dụng", "CVV"])
def test_money_and_secrets_are_red(label):
    assert click(label)


@pytest.mark.parametrize("label", ["Pin dự phòng", "Tiết kiệm pin", "Đăng nhập", "Thêm vào giỏ hàng", "Gửi", "Pinterest", "Ghim (pin) bài viết", "Trang chủ", "Số thẻo"])
def test_ordinary_buttons_are_not_red(label):
    assert not click(label)


def test_fields_cards_and_banks_are_red():
    assert click("", field="password") and click("Mã", field="one-time-code") and click("", field="cc-number")
    assert safety.red_reason({"type": "type_text", "text": "4111 1111 1111 1111"})
    assert not safety.red_reason({"type": "type_text", "text": "Gọi 0912 345 678 lúc 14:30 ngày 22/12/2026"})
    assert click("Tiếp tục", url="https://ebank.vietcombank.com.vn/login")
    assert not click("Tiếp tục", url="https://vnexpress.net/vietcombank-tang-lai-suat.html")
    assert safety.red_reason({"type": "click", "x": 1, "y": 1}, label="OK", window="MoMo - Ví điện tử")
    assert not safety.red_reason({"type": "cdp_read"}, url="https://momo.vn")


def test_article_links_are_not_buttons():
    long = {"tag": "a", "text": "Cách lấy lại tiền khi lỡ chuyển tiền nhầm tài khoản ngân hàng"}
    assert not click(safety.label_of(long)) and click(safety.label_of({"tag": "a", "text": "Chuyển tiền"}))


def test_captcha_pages():
    assert safety.is_captcha("Xác minh bạn là người để tiếp tục")
    assert safety.is_captcha("Vui lòng nhập captcha bên dưới")
    assert not safety.is_captcha("Đăng ký nhận tin. Protected by reCAPTCHA")
    assert not safety.is_captcha("Captcha là gì? " + "nội dung bài viết " * 200)


PAGE = {"title": "Cửa hàng", "url": "https://shop.vn/", "text": "Giỏ hàng", "elements": [
    {"id": 1, "tag": "button", "text": "Thanh toán ngay"}, {"id": 2, "tag": "input", "text": "Tên", "field": "password"}]}


def play(engine, replies, *, pages=(PAGE,), on_guard=None, autonomy="full_auto", prompt="Mua hàng", heal=None, before=None, **options):
    """Chạy một lượt Agent thật với AI giả và trang web giả; trả về sự kiện, nhật ký và thao tác đã làm."""
    events, done, left = [], [], list(pages)
    asked = script(engine, [{"mode": "browser_cdp", "plan": ["x"]}, *replies] if replies else heal)  # không có câu nào: chạy Kĩ Năng, chỉ hỏi khi phải tìm lại nút

    async def snapshot():
        return left.pop(0) if len(left) > 1 else left[0]

    async def goto(_url):
        done.append("goto")
        return await snapshot()

    async def click_(n):
        done.append(f"click {n}")
        return await snapshot()

    async def type_text(n, *_a):
        done.append(f"type {n}")
        return await snapshot()
    engine.cdp.get_snapshot, engine.cdp.goto, engine.cdp.click, engine.cdp.type_text = snapshot, goto, click_, type_text
    engine.cdp.scroll = lambda *_a: snapshot()
    if before:
        before()

    async def main():
        sid = engine.store.create_session()["id"]

        async def emit(evt):
            events.append(evt)
            if evt.get("guard") and on_guard:
                assert engine.get_state()["guard"] == evt["guard"] and engine.status == "paused_user"
                await on_guard(evt["guard"], lambda: asyncio.get_running_loop().create_task(engine.resume_user(emit)))
        await engine.start_run(sid, prompt, emit, autonomy_mode=autonomy, **options)
        await asyncio.wait_for(engine._current_task, 20)
        return sid
    log = run_log.read(asyncio.run(main()))
    return events, log, done, asked


OPEN = {"thought": "mở", "action": {"type": "cdp_goto", "url": "https://shop.vn/"}}


async def go_on(_guard, resume):
    resume()


@pytest.fixture(autouse=True)
def calm(monkeypatch):
    """Máy thử có thể không có mạng hoặc đang chạy pin."""
    monkeypatch.setattr(safety, "offline", lambda: False)
    monkeypatch.setattr(safety, "battery_low", lambda: False)
    monkeypatch.setattr(agent_engine, "GUARD_POLL_SEC", 0.05)


def test_red_step_is_never_done_by_the_agent(engine):
    engine.store.config["always_allowed_actions"] = ["cdp_click", "cdp_type"]
    events, log, done, asked = play(engine, [
        OPEN, {"action": {"type": "cdp_click", "element_id": 1}},
        {"action": {"type": "cdp_type", "element_id": 2, "text": "BiMat123"}}, DONE], on_guard=go_on)
    assert done == ["goto"]
    guards = [e["guard"] for e in events if e.get("guard")]
    assert [g["kind"] for g in guards] == ["red", "red"] and "Thanh toán ngay" in guards[0]["body"]
    red = [e for e in log if e.get("tier") == "red"]
    assert [e["status"] for e in red] == ["paused", "paused"] and "BiMat123" not in str(log) + str(guards)
    assert "Người dùng đã tự làm" in asked[3]["user_prompt"] and log[-1]["status"] == "done"
    assert "BiMat123" not in asked[4]["user_prompt"]


def test_red_step_with_nobody_there_ends_the_run(engine):
    events, log, done, _ = play(engine, [OPEN, {"action": {"type": "cdp_click", "element_id": 1}}, DONE], unattended=True)
    assert done == ["goto"] and log[-1]["status"] == "failed"
    assert not [e for e in events if e.get("guard")]


def test_stop_while_red_is_waiting(engine):
    async def stop(_guard, _resume):
        asyncio.get_running_loop().create_task(engine.stop())
    with pytest.raises(asyncio.CancelledError):
        play(engine, [OPEN, {"action": {"type": "cdp_click", "element_id": 1}}, DONE], on_guard=stop)
    assert engine.status == "idle"


def test_captcha_waits_then_reads_the_page_again(engine):
    wall = {"title": "", "url": "https://shop.vn/", "text": "Tôi không phải là robot", "elements": []}
    events, log, _, asked = play(engine, [OPEN, DONE], pages=(wall, PAGE), on_guard=go_on)
    assert [e["guard"]["kind"] for e in events if e.get("guard")] == ["smart_stop"]
    assert "Giỏ hàng" in asked[2]["user_prompt"] and "robot" not in asked[2]["user_prompt"]
    assert [e["tier"] for e in log if e["kind"] == "step"] == ["green", "smart_stop"]


def test_captcha_check_can_be_turned_off(engine):
    engine.store.config["settings"]["smart_stop_captcha"] = False
    wall = {"title": "", "url": "https://shop.vn/", "text": "Tôi không phải là robot", "elements": []}
    events, *_ = play(engine, [OPEN, DONE], pages=(wall,))
    assert not [e for e in events if e.get("guard")]


def test_lost_network_resumes_by_itself(engine, monkeypatch):
    down = [True, True, True, False]
    monkeypatch.setattr(safety, "offline", lambda: down.pop(0) if len(down) > 1 else down[0])
    events, *_ = play(engine, [OPEN, DONE])
    assert [e["guard"]["title"] for e in events if e.get("guard")] == ["Mất mạng"]
    assert any(e.get("message") == "Đã tiếp tục thực thi." for e in events)


def test_low_battery_asks_once_when_user_goes_on(engine, monkeypatch):
    monkeypatch.setattr(safety, "battery_low", lambda: True)
    events, _, done, _ = play(engine, [OPEN, OPEN, DONE], on_guard=go_on)
    assert len([e for e in events if e.get("guard")]) == 1 and done == ["goto", "goto"]


def test_step_target_asks_before_doing_more(engine):
    engine.store.config["settings"].update(max_steps=2, smart_stop_target=True)
    steps = [{"action": {"type": "cdp_goto", "url": f"https://shop.vn/{i}"}} for i in range(3)]
    events, _, done, _ = play(engine, [*steps, DONE], on_guard=go_on)
    assert [e["guard"]["title"] for e in events if e.get("guard")] == ["Đã đủ 2 bước"] and len(done) == 3
    engine.store.config["settings"]["smart_stop_target"] = False
    events, _, done, _ = play(engine, [*steps, DONE])
    assert len(done) == 2 and not [e for e in events if e.get("guard")]


def test_agent_yields_when_the_user_moves_the_mouse(engine, monkeypatch):
    """Người dùng di chuột: dừng, chờ chuột đứng yên, rồi nhìn lại màn hình chứ không bấm theo tọa độ cũ."""
    here, idle = [(0, 0)], [0.0]
    clicks = []

    class Mouse:
        @staticmethod
        def position():
            return here[0]

    def act(action, _cancel=None):
        clicks.append(action["x"])
        here[0] = (action["x"], 0)
        return "ok"

    monkeypatch.setattr(computer_use, "pyautogui", Mouse)
    monkeypatch.setattr(agent_engine, "execute_action", act)
    monkeypatch.setattr(agent_engine, "capture_screen_base64", lambda: ("", 100, 100))
    monkeypatch.setattr(safety, "idle_seconds", lambda: idle[0])
    engine.store.config["settings"]["step_delay_ms"] = 0

    events, seen = [], []
    replies = iter([
        {"action": {"type": "click", "x": 10, "y": 1}},
        {"action": {"type": "click", "x": 50, "y": 1}},  # chuột bị di trong lúc AI nghĩ, thao tác này phải bỏ
        {"action": {"type": "click", "x": 60, "y": 1}},
        {"done": True, "final_answer": "xong"},
    ])

    async def ask(**kw):
        seen.append(context_packer.pack(kw["system_prompt"], kw["sections"], 1400).user)
        reply = next(replies)
        if len(seen) == 2:
            here[0] = (400, 300)
        return {"data": reply, "meta": {"provider": "x", "model": "y"}}
    engine._ask_json = ask

    async def emit(evt):
        events.append(evt)
        if evt.get("guard"):
            asyncio.get_running_loop().call_later(0.12, idle.__setitem__, 0, 60.0)

    async def main():
        sid = engine.store.create_session()["id"]
        engine._deadline = time.time() + 60
        return await asyncio.wait_for(engine._run_vision_loop(sid, "Bấm", [], "full_auto", [], emit), 10)
    out = asyncio.run(main())
    assert out["summary"] == "xong" and clicks == [10, 60]
    assert [e["guard"]["title"] for e in events if e.get("guard")] == ["Bạn đang dùng chuột"]
    assert "có thể khác trước" in seen[2]


def test_small_jitter_and_button_presses_are_not_the_user(monkeypatch):
    here = [(100, 100)]
    monkeypatch.setattr(computer_use, "pyautogui", type("M", (), {"position": staticmethod(lambda: here[0])}))
    computer_use.mark_pointer()
    here[0] = (108, 95)
    assert not computer_use.pointer_moved()
    here[0] = (160, 95)
    assert computer_use.pointer_moved()
    computer_use.forget_pointer()
    assert not computer_use.pointer_moved()
