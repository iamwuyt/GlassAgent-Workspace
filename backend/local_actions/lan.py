"""Nhóm 8: việc làm trên nhiều máy qua cầu nối LAN.

Máy khác nhận một câu lệnh ngắn kèm cờ `local` và tự chạy bằng bộ lệnh tại chỗ của nó, không bao giờ chuyển cho AI.
"""
from __future__ import annotations

import time
from typing import Any, List

from . import system
from .registry import Context, LocalError, action
from .router import Match

LOOK_PHRASES = {"light": "chuyển giao diện sáng", "liquid": "chuyển giao diện kính lỏng", "dark": "chuyển giao diện tối"}
MAX_CLIP = 100_000


def _phones(ctx: Context) -> List[Any]:
    bridge = ctx.bridge()
    return list(bridge.clients.values()) if bridge else []


def _need_phones(ctx: Context) -> List[Any]:
    found = _phones(ctx)
    if not found:
        raise LocalError("Chưa có điện thoại nào đang nối với máy tính này. Mở Cài đặt, Thiết bị để quét mã QR nhé.")
    return found


def tell(ctx: Context, phrase: str) -> int:
    """Nhờ mọi điện thoại đang nối chạy một lệnh tại chỗ. Trả về số máy đã nhận."""
    return ctx.wait(ctx.bridge().send("agent_dispatch", {"prompt": phrase, "local": True})) if _phones(ctx) else 0


def _also(count: int) -> str:
    return f" Đã nhờ {count} điện thoại làm cùng." if count else " Chưa có điện thoại nào đang nối nên chỉ đổi trên máy này."


@action("71")
def send_clipboard(_m: Match, ctx: Context) -> str:
    copied = ctx.clips.read()
    _need_phones(ctx)
    if len(copied) > MAX_CLIP:
        raise LocalError("Đoạn vừa copy dài quá nên không gửi qua clipboard được.")
    count = ctx.wait(ctx.bridge().send("clipboard_sync", {"text": copied, "timestamp": int(time.time() * 1000)}))
    if not count:
        raise LocalError("Không gửi được, điện thoại vừa mất kết nối.")
    return f"Đã gửi đoạn vừa copy sang {count} điện thoại."


def latency(ctx: Context) -> str:
    """Độ trễ tới từng điện thoại, chuỗi rỗng nếu chưa có máy nào."""
    if not _phones(ctx):
        return ""
    ctx.wait(ctx.bridge().send("ping", {"ts": int(time.time() * 1000)}))
    time.sleep(0.6)
    return "\n".join(f"{c.device_name}: " + (f"{c.latency_ms} ms" if c.latency_ms is not None else "chưa trả lời") for c in _phones(ctx))


@action("76")
def ping(_m: Match, ctx: Context) -> str:
    _need_phones(ctx)
    return "Độ trễ trong mạng nhà:\n" + (latency(ctx) or "Điện thoại vừa mất kết nối.")


@action("77")
def find(m: Match, ctx: Context) -> str:
    if m.op == "here":
        ctx.timers.add("alarm", "Tìm máy tính này")
        return "Đang đổ chuông. Bấm Tắt chuông khi đã tìm thấy."
    _need_phones(ctx)
    count = tell(ctx, "đổ chuông máy này")
    if not count:
        raise LocalError("Điện thoại đang nối dùng bản cũ, hãy cập nhật app GlassAgent trên điện thoại.")
    return f"Đang đổ chuông trên {count} điện thoại. Bấm Tắt chuông trên điện thoại khi đã tìm thấy."


@action("78")
def quiet_everywhere(m: Match, ctx: Context) -> str:
    return system.do_not_disturb(m, ctx) + _also(tell(ctx, "bật không làm phiền" if m.op == "on" else "tắt không làm phiền"))


@action("80")
def look_everywhere(m: Match, ctx: Context) -> str:
    before = ctx.store.config["settings"].get("lumi_look", "light")
    done = system.look(m, ctx)
    count = tell(ctx, LOOK_PHRASES[m.op])
    if count and before in LOOK_PHRASES:
        ctx.undos.pop()

        def back() -> None:
            ctx.store.update_settings({"lumi_look": before})
            tell(ctx, LOOK_PHRASES[before])
        ctx.on_undo("Đổi giao diện trên mọi máy", back)
    return done + _also(count)
