"""Tầng Cam luôn hỏi trước kể cả khi chạy Tự động; nút thanh toán bị khóa Đỏ."""
import pytest

import safety
from test_agent_reliability import DONE, engine  # noqa: F401
from test_safety import OPEN, PAGE, calm, click, play  # noqa: F401


@pytest.mark.parametrize("label", ["Thanh toán", "THANH TOÁN", "Tiến hành thanh toán", "Pay now", "Lịch sử thanh toán và thanh toán"])
def test_pay_buttons_are_red(label):
    assert click(label)
    assert safety.red_reason({"type": "type_text", "text": "x"}, label=label)
    assert safety.red_reason({"type": "click", "x": 1, "y": 1}, label=label)


def test_reading_about_payments_is_not_red():
    assert not safety.red_reason({"type": "cdp_read"}, label="Thanh toán")
    assert not safety.red_reason({"type": "cdp_scroll"}, label="Thanh toán")
    assert not click("Lịch sử thanh toán") and not click("Hướng dẫn thanh toán")


@pytest.mark.parametrize("label", ["Gửi", "Đăng", "Xóa", "Xoá", "Chia sẻ", "Gửi email", "Đặt hàng", "Đặt xe", "Mua ngay", "Place order", "Post", "Send", "Delete", "Submit"])
def test_acting_on_others_is_orange(label):
    assert safety.needs_approval({"type": "cdp_click", "element_id": 1}, label=label)


def test_what_is_orange():
    assert safety.needs_approval({"type": "delete_file", "path": "a"}) and safety.needs_approval({"type": "run_command", "command": "dir"})
    assert safety.needs_approval({"type": "mcp_call", "tool": "delete_file"}) and safety.needs_approval({"type": "mcp_call", "tool": "sendEmail"})
    assert not safety.needs_approval({"type": "mcp_call", "tool": "list_directory"})
    assert not safety.needs_approval({"type": "cdp_click"}, label="Đang xem") and not safety.needs_approval({"type": "cdp_read"}, label="Gửi")


SHOP = {**PAGE, "elements": [{"id": 1, "tag": "button", "text": "Gửi"}, {"id": 2, "tag": "button", "text": "Đặt hàng"}, {"id": 3, "tag": "button", "text": "Trang sau"}]}


def decide(engine, decision):
    """Tự trả lời mọi thẻ xin duyệt, trả về danh sách thẻ đã hiện."""
    asked = []
    original = engine._request_approval_if_needed

    async def spy(*, emit, **kw):
        async def answer(evt):
            await emit(evt)
            if evt["type"] == "approval_required":
                asked.append(evt)
                engine.resolve_approval(decision)
        return await original(emit=answer, **kw)
    engine._request_approval_if_needed = spy
    return asked


@pytest.mark.parametrize("action", [
    {"type": "delete_file", "path": "khong-co.txt"}, {"type": "run_command", "command": "echo 1"},
    {"type": "cdp_click", "element_id": 1}, {"type": "cdp_click", "element_id": 2}])
def test_full_auto_still_asks_before_orange_steps(engine, action):
    engine.store.config["always_allowed_actions"] = ["cdp_click"]
    ran = []

    async def execute(act, **_kw):
        ran.append(act["type"])
        return "xong", SHOP
    engine._execute_cdp_or_local_action = execute
    asked = decide(engine, "deny")
    _, log, *_ = play(engine, [OPEN, {"action": action}, DONE], pages=(SHOP,))
    assert [e["action"] for e in asked] == [action] and asked[0]["can_always"] is False
    assert ran == ["cdp_goto"] and [e["status"] for e in log if e["kind"] == "step"] == ["ok", "denied"]


def test_allow_always_never_covers_orange_steps(engine):
    asked = decide(engine, "allow_always")
    engine.store.config["always_allowed_actions"] = []
    _, _, done, _ = play(engine, [OPEN, {"action": {"type": "cdp_click", "element_id": 1}}, {"action": {"type": "cdp_click", "element_id": 2}}, DONE], pages=(SHOP,))
    assert len(asked) == 2 and done == ["goto", "click 1", "click 2"]
    assert engine.store.config["always_allowed_actions"] == []


def test_full_auto_does_not_ask_for_green_steps_or_when_turned_off(engine):
    asked = decide(engine, "deny")
    play(engine, [OPEN, {"action": {"type": "cdp_click", "element_id": 3}}, DONE], pages=(SHOP,))
    assert not asked
    engine.store.config["settings"]["orange_ask"] = False
    _, _, done, _ = play(engine, [OPEN, {"action": {"type": "cdp_click", "element_id": 1}}, DONE], pages=(SHOP,))
    assert not asked and done == ["goto", "click 1"]


def test_scheduled_run_waits_for_approval_then_gives_up(engine, tmp_path):
    """Chạy theo lịch, chế độ Tự động: bước Tầng Cam không tự chạy khi không có ai duyệt."""
    victim = tmp_path / "giu-lai.txt"
    victim.write_text("x")
    events, log, *_ = play(engine, [OPEN, {"action": {"type": "delete_file", "path": str(victim)}}, DONE], pages=(SHOP,), unattended=True, time_limit_sec=2)
    assert victim.exists() and [e["action"] for e in log if e["kind"] == "step"] == ["cdp_goto"]
    assert [e["action_type"] for e in events if e["type"] == "approval_required"] == ["delete_file"]


@pytest.mark.parametrize("label", ["Mua", "Mua hàng", "Buy now", "Đặt mua", "Xác nhận đơn", "Xác nhận đặt vé", "Order now", "Confirm order", "Checkout", "Hoàn tất đơn hàng"])
def test_buying_is_orange(label):
    assert safety.needs_approval({"type": "cdp_click"}, label=label)


@pytest.mark.parametrize("label", ["Đơn mua", "Cách mua vé tàu Tết", "Mua sắm thông minh cùng chuyên gia hôm nay", "Đang giao", "Order history", "Buyer guide"])
def test_browsing_a_shop_is_not_orange(label):
    assert not safety.needs_approval({"type": "cdp_click"}, label=label)


@pytest.mark.parametrize("label", ["Chuyển khoản", "Rút tiền", "Nạp tiền"])
def test_moving_money_is_red(label):
    assert click(label)


@pytest.mark.parametrize("label,element,asks", [
    ("Nhắn tin...", {"tag": "input", "inputType": "text"}, True), ("Viết bình luận", {"tag": "input"}, True), ("Aa", {"tag": "div"}, True),
    ("", {"tag": "textarea"}, True), ("Tìm kiếm tin nhắn", {"tag": "input"}, False), ("Message", {"tag": "input", "inputType": "search"}, False),
    ("Tìm trên Google", {"tag": "textarea"}, False), ("Họ tên", {"tag": "input", "inputType": "text"}, False)])
def test_enter_in_a_message_box_is_sending(label, element, asks):
    assert safety.needs_approval({"type": "cdp_type", "text": "chào"}, label=label, element=element) is asks
    assert not safety.needs_approval({"type": "cdp_type", "text": "chào", "press_enter": False}, label=label, element=element)


def test_enter_in_a_chat_app_is_sending():
    enter = {"type": "press_key", "key": "Enter"}
    assert safety.needs_approval(enter, window="Zalo - Lan") and safety.needs_approval({"type": "hotkey", "keys": ["ctrl", "enter"]}, window="Outlook")
    assert safety.needs_approval(enter, window="LINE") and not safety.needs_approval(enter, window="Command line - Notepad")
    assert not safety.needs_approval({"type": "press_key", "key": "tab"}, window="Zalo")
    assert not safety.needs_approval({"type": "type_text", "text": "Lan"}, window="Zalo") and not safety.needs_approval(enter, label="Tìm kiếm", window="Zalo")


def test_files(tmp_path):
    old = tmp_path / "a.txt"
    old.write_text("x")
    assert safety.needs_approval({"type": "write_file", "path": str(old)}) and not safety.needs_approval({"type": "write_file", "path": str(tmp_path / "moi.txt")})
    assert all(safety.needs_approval({"type": "write_file", "path": str(tmp_path / name)}) for name in ("a.bat", "b.PS1", "c.cmd. "))
    assert safety.needs_approval({"type": "move_file", "src": "a", "dst": "b"})


def test_card_says_enter_will_send(engine):
    cards = decide(engine, "deny")
    page = {**PAGE, "elements": [{"id": 1, "tag": "input", "text": "Nhắn tin"}]}

    async def execute(act, **_kw):
        return "ok", page
    engine._execute_cdp_or_local_action = execute
    play(engine, [OPEN, {"thought": "gửi", "action": {"type": "cdp_type", "element_id": 1, "text": "chào"}}, DONE])
    assert len(cards) == 1 and cards[0]["description"].endswith("rồi nhấn Enter để gửi")
