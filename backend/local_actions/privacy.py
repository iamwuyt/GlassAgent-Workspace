"""Nhóm 42: riêng tư. Che, khóa và xóa dấu vết ngay trên máy này."""
from __future__ import annotations

import re
import time
from typing import Any, Dict, List, Tuple

import run_log

from . import files, media, windows
from .images import _keep, _one_image, _read
from .registry import Context, LocalError, Plan, Reply, action, careful, slow
from .router import Match

# Số tiền có dấu ngăn nghìn hoặc đơn vị, số điện thoại Việt Nam, số tài khoản và số thẻ.
PRIVATE = re.compile(
    r"(?<![\w.,])[-+]?[0-9]{1,3}(?:[.,\s][0-9]{3})+(?:[.,][0-9]{1,2})?(?:\s?(?:đ|₫|d|vnđ|vnd|usd|\$))?(?!\w)"
    r"|(?<![\w.,])[-+]?[0-9]+(?:[.,][0-9]+)?\s?(?:đ|₫|vnđ|vnd|k|tr|triệu|trieu|tỷ|ty|usd|\$)(?!\w)"
    r"|(?<!\w)(?:\+?84|0)(?:[\s.-]?[0-9]){8,10}(?!\w)"
    r"|(?<!\w)[0-9](?:[\s-]?[0-9]){7,18}(?!\w)", re.I)


@action("411")
def clear_clipboard(_m: Match, ctx: Context) -> str:
    old = windows.read_clipboard()
    windows.write_clipboard("")
    ctx.clips.forget(old)
    return "Đã xóa trắng clipboard." if old else "Clipboard không còn chữ, mình đã dọn lại cho chắc."


@action("413")
def eyes_and_ears(_m: Match, ctx: Context) -> str:
    media.set_microphone(True)
    ctx.on_undo("Tắt micro", lambda: media.set_microphone(False))
    windows.open_target("ms-settings:privacy-webcam")
    return "Đã tắt micro toàn máy. Windows không cho ứng dụng khác tắt camera, nên mình mở sẵn trang Quyền camera, bạn gạt tắt \"Truy cập camera\" nhé."


@action("414")
def veil(m: Match, _ctx: Context) -> Reply:
    on = m.op == "on"
    return Reply("Đã che cửa sổ. Bấm vào màn che hoặc Ctrl+Shift+H để hiện lại." if on else "Đã hiện lại cửa sổ.", show={"what": "veil", "on": on})


@action("415")
def app_lock(m: Match, ctx: Context) -> str:
    on = m.op == "on"
    if bool(ctx.store.config["settings"].get("app_lock")) == on:
        return "GlassAgent đang được khóa bằng Windows Hello rồi." if on else "GlassAgent đang không khóa."
    if on and not windows.hello_ready():
        windows.open_target("ms-settings:signinoptions")
        raise LocalError("Máy này chưa cài Windows Hello. Mình đã mở trang Tùy chọn đăng nhập, bạn cài vân tay, khuôn mặt hoặc mã PIN rồi thử lại nhé.")
    if not windows.hello("Bật khóa GlassAgent" if on else "Tắt khóa GlassAgent"):
        raise LocalError("Windows Hello chưa xác nhận được bạn nên mình giữ nguyên.")
    ctx.store.update_settings({"app_lock": on})  # không ghi đường hoàn tác: gỡ khóa phải qua Windows Hello
    return ("Từ lần mở app sau, GlassAgent hỏi Windows Hello trước khi hiện nội dung. Khóa này che giao diện, không mã hóa tệp trên máy."
            if on else "Đã bỏ khóa GlassAgent.")


@careful("416")
def forget_commands(_m: Match, ctx: Context) -> Plan:
    logs = run_log.saved()

    def do() -> str:
        for path in logs:
            path.unlink(missing_ok=True)
        ctx.clips.forget()
        ctx.undos.clear()
        return f"Đã xóa nhật ký lệnh của {len(logs)} cuộc trò chuyện và danh sách clipboard."
    return Plan(f"Xóa nhật ký lệnh của {len(logs)} cuộc trò chuyện, 10 đoạn clipboard gần nhất và danh sách hoàn tác. "
                "Tin nhắn trong các cuộc trò chuyện vẫn còn. Việc này không hoàn tác được.", do)


@action("417")
def fleeting(m: Match, _ctx: Context) -> Reply:
    if m.op == "on":
        return Reply("Đã mở phiên tạm. Tin nhắn và nhật ký của phiên này bị xóa khi bạn đóng app.", show={"what": "temp", "on": True})
    return Reply("Đã xóa phiên tạm.", show={"what": "temp", "on": False})


@action("418")
def who_listens(_m: Match, _ctx: Context) -> str:
    found = windows.camera_users()
    names = {"webcam": "Camera", "microphone": "Micro"}
    return "\n".join(f"{names[device]}: " + (", ".join(sorted(set(apps))) if apps else "không ứng dụng nào đang dùng") for device, apps in found.items())


def secrets_in(lines: List[List[Dict[str, Any]]]) -> List[Tuple[int, int, int, int]]:
    """Khung của các chữ chứa số tiền, số điện thoại hoặc số tài khoản: trái, trên, phải, dưới."""
    boxes = []
    for words in lines:
        said, spans = "", []
        for word in words:
            spans.append((len(said), len(said) + len(word["t"]), word))
            said += word["t"] + " "
        for hit in PRIVATE.finditer(said):
            part = [word for start, end, word in spans if start < hit.end() and end > hit.start()]
            boxes.append((int(min(w["x"] for w in part)), int(min(w["y"] for w in part)),
                          int(max(w["x"] + w["w"] for w in part)) + 1, int(max(w["y"] + w["h"] for w in part)) + 1))
    return boxes


@slow("419", "Đang tìm số cần che trong ảnh…")
def redact(_m: Match, ctx: Context) -> str:
    from PIL import ImageDraw

    from . import system

    path = _one_image()
    if time.time() - path.stat().st_mtime > 600:  # ảnh cũ thì chắc là muốn chụp mới
        system.screenshot(_m, ctx)
        ctx.undos.pop()
        path = _one_image()
    image, icc = _read(path)
    boxes = secrets_in(windows.read_picture(path))
    if not boxes:
        return f"Không thấy số tiền, số điện thoại hay số tài khoản nào trong \"{path.name}\". Bạn vẫn nên xem lại trước khi gửi."
    image = image.convert("RGBA" if "A" in image.getbands() else "RGB")
    pen = ImageDraw.Draw(image)
    for left, top, right, bottom in boxes:
        edge = max(2, (bottom - top) // 5)
        pen.rectangle((left - edge, top - edge, right + edge, bottom + edge), fill=(60, 64, 72))  # tô đặc, không làm mờ, để không đọc ngược lại được
    target = _keep(ctx, "Che số riêng tư", image, icc, files.free_name(path.with_name(f"{path.stem} đã che{path.suffix}")))
    return f"Đã che {len(boxes)} chỗ, lưu thành {target}. Máy đọc chữ có thể sót nên bạn xem lại trước khi gửi nhé."
