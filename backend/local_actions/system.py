"""Nhóm 1: âm thanh, màn hình, kết nối."""
from __future__ import annotations

import time
from pathlib import Path
from typing import Any, Optional

from . import files, windows
from .registry import Context, LocalError, action
from .router import Match

STEP = 10
LOOKS = {"light": "Sáng", "liquid": "Kính lỏng", "dark": "Tối"}


def _remember(ctx: Context, label: str, key: str) -> None:
    before = ctx.store.config["settings"].get(key)
    ctx.on_undo(label, lambda: ctx.store.update_settings({key: before}))


@action("01")
def volume(m: Match, ctx: Context) -> str:
    with windows.Speaker() as speaker:
        before = speaker.level, speaker.muted
        amount = round(float(m.args.get("n", STEP)))
        level = amount if m.op == "set" else speaker.level + (amount if m.op == "up" else -amount)
        level = max(0, min(100, level))
        speaker.level = level
        if level and m.op != "down":
            speaker.muted = False
    ctx.on_undo("Chỉnh âm lượng", lambda: _set_speaker(*before))
    return f"Âm lượng đang ở {level}%."


def _set_speaker(level: Optional[int], muted: bool) -> None:
    with windows.Speaker() as speaker:
        if level is not None:
            speaker.level = level
        speaker.muted = muted


@action("02")
def mute(m: Match, ctx: Context) -> str:
    with windows.Speaker() as speaker:
        before, speaker.muted = speaker.muted, m.op == "on"
        ctx.on_undo("Tắt hoặc bật tiếng", lambda: _set_speaker(None, before))
        return "Đã tắt tiếng máy tính." if m.op == "on" else f"Đã bật tiếng lại, âm lượng {speaker.level}%."


@action("03")
def brightness(m: Match, ctx: Context) -> str:
    amount = round(float(m.args.get("n", STEP)))
    before, level = windows.set_brightness(amount) if m.op == "set" else windows.set_brightness(None, amount if m.op == "up" else -amount)
    ctx.on_undo("Chỉnh độ sáng màn hình", lambda: windows.set_brightness(before))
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
    _remember(ctx, "Đổi giao diện", "lumi_look")
    ctx.store.update_settings({"lumi_look": m.op})
    return f"Đã chuyển sang giao diện {LOOKS[m.op]}."


def keep_shot(ctx: Context, shot: Any, name: str) -> Path:
    """Lưu một ảnh mss vừa chụp vào Ảnh/GlassAgent, theo định dạng người dùng đã chọn."""
    from PIL import Image

    folder = windows.folder("pictures") / "GlassAgent"
    folder.mkdir(parents=True, exist_ok=True)
    kind = "jpg" if ctx.store.config["settings"].get("shot_format") == "jpg" else "png"
    path = files.free_name(folder / time.strftime(f"{name} %Y-%m-%d %H%M%S.{kind}"))
    Image.frombytes("RGB", shot.size, shot.rgb).save(path, **({"quality": 92} if kind == "jpg" else {}))
    ctx.on_undo("Chụp màn hình", lambda: files.discard(path))
    return path


@action("09")
def screenshot(_m: Match, ctx: Context) -> str:
    import mss

    try:
        with mss.mss() as screen:
            return f"Đã lưu ảnh màn hình vào {keep_shot(ctx, screen.grab(screen.monitors[0]), 'Màn hình')}"
    except Exception as exc:
        raise LocalError(f"Không chụp được màn hình: {exc}")


@action("10")
def battery_saver(m: Match, ctx: Context) -> str:
    _remember(ctx, "Tiết kiệm pin", "lumi_saver")
    ctx.store.update_settings({"lumi_saver": m.op == "on"})
    windows.open_target("ms-settings:batterysaver")
    if m.op == "on":
        return "Lumi đã giảm chuyển động xuống 24 khung hình mỗi giây. Mình mở sẵn trang Pin để bạn bật Tiết kiệm pin của Windows."
    return "Lumi đã chuyển động bình thường lại. Mình mở sẵn trang Pin để bạn tắt Tiết kiệm pin của Windows."
