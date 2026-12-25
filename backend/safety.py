"""Tầng Đỏ, Tầng Cam và Smart Stop: việc Lumi không được tự làm, việc phải hỏi trước và lúc Lumi phải tự dừng.

Cùng ý với bản Android (agent/RiskGuard.kt, agent/SmartStopMonitor.kt). Khác một chỗ: trên PC chữ "pin" đứng cạnh
chữ khác thường là cục pin ("Pin dự phòng") nên chỉ tính khi rõ là mã PIN.
"""
from __future__ import annotations

import os
import re
import socket
import sys
import unicodedata
from typing import Any, Dict, Optional
from urllib.parse import urlsplit

RED_WORDS = (
    "otp", "mat khau", "password", "xac nhan thanh toan", "chuyen tien", "cvv",
    "the tin dung", "so the", "thanh toan", "pay now", "chuyen khoan", "rut tien", "nap tien",
)
# Mục chỉ để xem, mở ra không mất tiền.
_PAYMENT_INFO = re.compile(r"\b(?:lich su|trang thai|huong dan|chinh sach|bien lai) (?:giao dich )?thanh toan\b")
# Tầng Cam: so khớp khi còn dấu để không nhầm "đang" với "đăng". Cùng danh sách với RiskGuard.kt.
ORANGE_WORDS = (
    "gửi", "đăng", "xóa", "xoá", "đăng bài", "chia sẻ", "gửi email", "đặt hàng", "đặt đơn", "đặt xe", "mua ngay",
    "place order", "post", "send", "delete", "publish", "share", "remove", "submit", "tweet",
    "đặt mua", "xác nhận đơn", "xác nhận đặt", "hoàn tất đơn", "order now", "confirm order", "checkout", "check out",
)
# "Mua" chỉ tính khi đứng đầu một nút ngắn: "Mua", "Mua hàng", "Buy now", chứ không phải "Đơn mua" hay "Cách mua vé".
_BUY = re.compile(r"^\W*(?:mua|buy)(?!\w)(?:\W+\w+){0,2}\W*$")
ORANGE_ACTIONS = {"delete_file", "move_file", "run_command"}
# Tệp Windows có thể tự chạy: tạo mới cũng phải hỏi.
RUNNABLE = {".bat", ".cmd", ".ps1", ".vbs", ".vbe", ".js", ".jse", ".wsf", ".hta", ".exe", ".msi", ".scr", ".com", ".lnk", ".url", ".reg", ".dll", ".py", ".pyw"}

# Gõ xong nhấn Enter ở ô nhắn tin hay bình luận là gửi đi luôn, không qua nút Gửi nào.
_SEARCH_BOX = re.compile(r"(?<!\w)(?:tìm|tra cứu|search|find|từ khóa|từ khoá|địa chỉ|address|url|lọc|filter)(?!\w)")
_TALK_BOX = re.compile(
    r"(?<!\w)(?:nhắn|tin nhắn|bình luận|trả lời|phản hồi|soạn|đang nghĩ gì|viết gì|message|comment|reply|write|chat|caption|on your mind)(?!\w)|^\W*aa\W*$"
)
TALK_APPS = (
    "zalo", "messenger", "telegram", "whatsapp", "viber", "discord", "slack", "microsoft teams", "skype", "outlook", "gmail",
    "thunderbird", "facebook", "instagram", "tiktok", "wechat",
)
BANKS = (
    "vietcombank", "vcb", "techcombank", "mbbank", "vpbank", "bidv", "agribank", "momo", "zalopay", "viettelmoney",
    "shinhan", "vietinbank", "sacombank", "hdbank", "tpbank", "paypal", "acb", "vnpay", "napas",
)
# Ô nhập mà trang web tự khai là mật khẩu, mã OTP hoặc thông tin thẻ.
RED_FIELDS = {
    "password": "ô mật khẩu", "current-password": "ô mật khẩu", "new-password": "ô mật khẩu", "one-time-code": "ô mã OTP",
    "cc-number": "ô số thẻ", "cc-csc": "ô mã bảo mật thẻ", "cc-exp": "ô hạn thẻ",
}
TOUCH = {"click", "double_click", "right_click", "drag", "type_text", "press_key", "hotkey", "cdp_click", "cdp_type"}
TYPING = {"type_text", "cdp_type"}

_PIN_CODE = re.compile(r"^\W*pin\W*$|\b(?:ma|nhap|xac nhan|enter|confirm|your) (?:\w+ )?pin\b|\bpin (?:code|so)\b")

CAPTCHA_WORDS = (
    "xác minh bảo mật", "xác minh bạn là người", "tôi không phải là robot", "tôi không phải là người máy", "i'm not a robot",
    "verify you are human", "kéo thanh trượt để xác minh", "security check", "unusual traffic", "lưu lượng truy cập bất thường",
)
# Dòng ghi chú cuối trang của rất nhiều trang web, không phải ô xác minh.
_CAPTCHA_NOTE = re.compile(r"(?:protected by|bảo vệ bởi|bảo vệ bằng) (?:google )?recaptcha")
SHORT_PAGE = 1500

LOW_BATTERY = 20


def normalize(text: str) -> str:
    """Chữ thường, bỏ dấu."""
    flat = unicodedata.normalize("NFD", text.lower())
    return "".join(c for c in flat if not unicodedata.combining(c)).replace("đ", "d")


def _has(text: str, word: str) -> bool:
    return re.search(rf"(?<!\w){re.escape(word)}(?!\w)", text) is not None


def card_number(text: str) -> bool:
    """13 đến 19 chữ số qua được phép thử Luhn thì gần như chắc là số thẻ."""
    for run in re.findall(r"\d(?:[ -]?\d){12,18}", text):
        digits = [int(c) for c in run if c.isdigit()]
        doubled = [d if i % 2 == 0 else d * 2 - 9 * (d > 4) for i, d in enumerate(reversed(digits))]
        if sum(doubled) % 10 == 0 and any(digits):
            return True
    return False


def bank_of(host_or_title: str) -> str:
    """Tên ngân hàng hoặc ví trong tên miền hay tiêu đề cửa sổ."""
    flat = normalize(host_or_title)
    return next((b for b in BANKS if _has(flat, b) or (len(b) > 4 and b in flat)), "")


def red_reason(action: Dict[str, Any], *, label: str = "", field: str = "", url: str = "", window: str = "") -> str:
    """Lý do thao tác bị khóa cứng; chuỗi rỗng nếu không thuộc Tầng Đỏ.

    `label` là chữ trên nút hoặc ô sắp chạm, `field` là loại ô nhập do trang web khai.
    """
    atype = action.get("type")
    if atype not in TOUCH:
        return ""
    if field in RED_FIELDS:
        return RED_FIELDS[field]
    if atype in TYPING and card_number(str(action.get("text") or "")):
        return "số thẻ"
    bank = bank_of(urlsplit(url).hostname or "") or bank_of(window)
    if bank:
        return f"trang hoặc ứng dụng tiền bạc ({bank})"
    flat = _PAYMENT_INFO.sub(" ", normalize(label))
    if _PIN_CODE.search(flat) or any(_has(flat, w) for w in RED_WORDS):
        return f"“{label.strip()[:60]}”"
    return ""


def _presses_enter(action: Dict[str, Any]) -> bool:
    atype = action.get("type")
    if atype in TYPING:
        return bool(action.get("press_enter", atype == "cdp_type"))  # cdp_type mặc định có nhấn Enter
    keys = [action.get("key")] if atype == "press_key" else action.get("keys") or [] if atype == "hotkey" else []
    return any(str(k).lower() in ("enter", "return") for k in keys)


def sends_by_enter(action: Dict[str, Any], *, label: str = "", element: Optional[Dict[str, Any]] = None, window: str = "") -> bool:
    """Phím Enter ở bước này có gửi tin, bình luận hoặc bài viết đi không.

    `element` là ô trên trang web (Chrome), `window` là tiêu đề cửa sổ đang mở (nhìn màn hình).
    """
    if not _presses_enter(action):
        return False
    box = element or {}
    low = unicodedata.normalize("NFC", label.lower())
    if box.get("inputType") in ("search", "url", "email", "tel", "number", "date", "time") or _SEARCH_BOX.search(low):
        return False
    title = unicodedata.normalize("NFC", window.lower())
    return bool(_TALK_BOX.search(low)) or box.get("tag") == "textarea" or any(_has(title, app) for app in TALK_APPS) or title.strip() == "line"


_SEND_BUTTON = re.compile(r"^\W*(?:gửi|đăng(?!\W+(?:nhập|ký|kí|xuất))|post|send|publish|submit|tweet)(?:\W+\w+){0,2}\W*$")
_SEND_TOOL = re.compile(r"(?:^|_)(?:send|post|publish|reply|tweet|submit)(?:_|$)")


def sends(label: str) -> bool:
    """Nút đưa nội dung vừa soạn đi: Gửi hoặc Đăng, chứ không phải dòng "Bạn: đã gửi ảnh". Xóa, mua, chia sẻ không tính ở đây."""
    return bool(_SEND_BUTTON.match(unicodedata.normalize("NFC", label.lower()).strip()))


def tool_sends(name: str) -> bool:
    """Công cụ MCP gửi hoặc đăng nội dung đi, đọc theo tên."""
    return bool(_SEND_TOOL.search(re.sub(r"(?<=[a-z0-9])(?=[A-Z])|[^A-Za-z0-9]+", "_", name).lower()))


def composes(action: Dict[str, Any], *, label: str = "", element: Optional[Dict[str, Any]] = None) -> bool:
    """Chữ sắp nhập là nội dung soạn ra, không phải từ khóa tìm kiếm, địa chỉ web hay mật khẩu."""
    if action.get("type") not in TYPING:
        return False
    box, text = element or {}, str(action.get("text") or "").strip()
    if box.get("inputType") in ("search", "url", "password") or box.get("field") == "password" or _SEARCH_BOX.search(unicodedata.normalize("NFC", label.lower())):
        return False
    return bool(text) and not re.fullmatch(r"(?:https?://)?[\w-]+(?:\.[\w-]+)+(?:/\S*)?", text)


def _writes_over(action: Dict[str, Any]) -> bool:
    """Ghi đè tệp đang có, hoặc tạo tệp mà Windows có thể tự chạy."""
    path = os.path.expanduser(os.path.expandvars(str(action.get("path") or "")))
    name = re.split(r"[\\/]", path)[-1].rstrip(". ").lower()  # Windows bỏ dấu chấm và khoảng trắng ở cuối tên tệp
    return os.path.splitext(name)[1] in RUNNABLE or os.path.exists(path)


def needs_approval(action: Dict[str, Any], *, label: str = "", element: Optional[Dict[str, Any]] = None, window: str = "") -> bool:
    """Thao tác thuộc Tầng Cam: gửi, đăng, xóa, đặt mua, ghi đè, chuyển tệp hoặc chạy lệnh.

    `label` là chữ trên nút hoặc ô sắp chạm; `element`, `window`: xem sends_by_enter.
    """
    atype = action.get("type")
    if atype in ORANGE_ACTIONS:
        return True
    if atype == "write_file":
        return _writes_over(action)
    if atype == "mcp_call":  # nơi gọi biết rõ công cụ thì dùng McpRegistry.tier, kỹ hơn
        from mcp.safety_adapter import tier_of_call
        return tier_of_call({"name": action.get("tool")}, action.get("arguments")) != "green"
    if atype not in TOUCH:
        return False
    low = unicodedata.normalize("NFC", label.lower())
    return any(_has(low, w) for w in ORANGE_WORDS) or bool(_BUY.match(low)) or sends_by_enter(action, label=label, element=element, window=window)


def is_captcha(text: str, title: str = "") -> bool:
    low = _CAPTCHA_NOTE.sub(" ", unicodedata.normalize("NFC", f"{title}\n{text}".lower()))
    if any(w in low for w in CAPTCHA_WORDS):
        return True
    # Bài viết dài có nhắc tới captcha thì không phải trang đang chặn.
    return "captcha" in low and len(text) < SHORT_PAGE


def battery_low() -> bool:
    try:
        import psutil
        b = psutil.sensors_battery()
    except Exception:  # máy bàn hoặc hệ điều hành không cho biết
        return False
    return bool(b and not b.power_plugged and b.percent < LOW_BATTERY)


def offline() -> bool:
    """Máy không còn đường ra mạng. Chỉ hỏi bảng định tuyến, không gửi gói nào."""
    for family, host in ((socket.AF_INET, "1.1.1.1"), (socket.AF_INET6, "2606:4700:4700::1111")):
        try:
            with socket.socket(family, socket.SOCK_DGRAM) as s:
                s.connect((host, 53))
                return False
        except OSError:
            continue
    return True


def idle_seconds() -> float:
    """Số giây kể từ lần cuối có ai chạm chuột hoặc bàn phím (chỉ Windows, nơi khác coi như đã lâu)."""
    if sys.platform != "win32":
        return 3600.0
    import ctypes

    class LastInput(ctypes.Structure):
        _fields_ = [("size", ctypes.c_uint), ("tick", ctypes.c_uint)]

    info = LastInput(ctypes.sizeof(LastInput), 0)
    if not ctypes.windll.user32.GetLastInputInfo(ctypes.byref(info)):
        return 3600.0
    return ((ctypes.windll.kernel32.GetTickCount() - info.tick) & 0xFFFFFFFF) / 1000.0


def front_window() -> str:
    """Tiêu đề cửa sổ đang ở trên cùng (chỉ Windows)."""
    if sys.platform != "win32":
        return ""
    import ctypes
    user32 = ctypes.windll.user32
    buf = ctypes.create_unicode_buffer(300)
    user32.GetWindowTextW(user32.GetForegroundWindow(), buf, len(buf))
    return buf.value


def label_of(element: Dict[str, Any]) -> str:
    """Chữ trên nút hoặc ô. Liên kết dài trên trang thường là tựa bài viết, không phải nút bấm."""
    text = str(element.get("text") or "")
    return "" if element.get("tag") == "a" and len(text) > 40 else text


def element_of(snapshot: Optional[Dict[str, Any]], action: Dict[str, Any]) -> Dict[str, Any]:
    """Nút hoặc ô trên trang mà thao tác nhắm tới."""
    wanted = str(action.get("element_id"))
    return next((e for e in (snapshot or {}).get("elements", []) if str(e.get("id")) == wanted), {})
