"""Nhóm 1: âm thanh, màn hình, kết nối."""
from __future__ import annotations

import time
from pathlib import Path

from . import windows
from .registry import Context, LocalError, action
from .router import Match

STEP = 10
LOOKS = {"light": "Sáng", "liquid": "Kính lỏng", "dark": "Tối"}


@action("01")
def volume(m: Match, _ctx: Context) -> str:
    with windows.Speaker() as speaker:
        amount = round(float(m.args.get("n", STEP)))
        level = amount if m.op == "set" else speaker.level + (amount if m.op == "up" else -amount)
        level = max(0, min(100, level))
        speaker.level = level
        if level and m.op != "down":
            speaker.muted = False
    return f"Âm lượng đang ở {level}%."


@action("02")
def mute(m: Match, _ctx: Context) -> str:
    with windows.Speaker() as speaker:
        speaker.muted = m.op == "on"
        return "Đã tắt tiếng máy tính." if m.op == "on" else f"Đã bật tiếng lại, âm lượng {speaker.level}%."


@action("03")
def brightness(m: Match, _ctx: Context) -> str:
    amount = round(float(m.args.get("n", STEP)))
    level = windows.set_brightness(amount) if m.op == "set" else windows.set_brightness(None, amount if m.op == "up" else -amount)
    return f"Độ sáng màn hình đang ở {level}%."


@action("04")
def do_not_disturb(m: Match, _ctx: Context) -> str:
    windows.open_target("ms-settings:notifications")
    return ("Windows không cho ứng dụng tự gạt công tắc này. Mình đã mở trang Thông báo, bạn "
            + ("bật" if m.op == "on" else "tắt") + " Không làm phiền ở dòng đầu tiên nhé.")


@action("05")
def radio(m: Match, _ctx: Context) -> str:
    wifi = m.args.get("what") == "wifi"
    name = "Wi-Fi" if wifi else "Bluetooth"
    windows.open_target("ms-settings:network-wifi" if wifi else "ms-settings:bluetooth")
    if m.op == "open":
        return f"Đã mở cài đặt {name}."
    return f"Mình đã mở cài đặt {name}, bạn gạt công tắc để {'bật' if m.op == 'on' else 'tắt'} nhé."


@action("06")
def lock(_m: Match, _ctx: Context) -> str:
    windows.lock()
    return "Đã khóa màn hình."


@action("08")
def look(m: Match, ctx: Context) -> str:
    ctx.store.update_settings({"lumi_look": m.op})
    return f"Đã chuyển sang giao diện {LOOKS[m.op]}."


@action("09")
def screenshot(_m: Match, _ctx: Context) -> str:
    import mss
    import mss.tools

    folder = Path.home() / "Pictures" / "GlassAgent"
    try:
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / time.strftime("Màn hình %Y-%m-%d %H%M%S.png")
        with mss.mss() as screen:
            shot = screen.grab(screen.monitors[0])
            mss.tools.to_png(shot.rgb, shot.size, output=str(path))
    except Exception as exc:
        raise LocalError(f"Không chụp được màn hình: {exc}")
    return f"Đã lưu ảnh màn hình vào {path}"


@action("10")
def battery_saver(m: Match, ctx: Context) -> str:
    ctx.store.update_settings({"lumi_saver": m.op == "on"})
    windows.open_target("ms-settings:batterysaver")
    if m.op == "on":
        return "Lumi đã giảm chuyển động xuống 24 khung hình mỗi giây. Mình mở sẵn trang Pin để bạn bật Tiết kiệm pin của Windows."
    return "Lumi đã chuyển động bình thường lại. Mình mở sẵn trang Pin để bạn tắt Tiết kiệm pin của Windows."
