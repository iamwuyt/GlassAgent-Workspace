"""Nhóm 16: đỡ mỏi mắt, tập trung và chỗ làm việc."""
from __future__ import annotations

import threading
from typing import Optional

from . import clock, windows
from .registry import Context, Reply, action
from .router import Match

WALLPAPERS = {"white": "trắng", "black": "đen"}
_awake: Optional[windows.Awake] = None
_lock = threading.Lock()


@action("151")
def night_light(m: Match, _ctx: Context) -> str:
    windows.open_target("ms-settings:nightlight")
    return f"Windows không cho ứng dụng tự gạt công tắc này. Mình đã mở trang Ánh sáng đêm, bạn bấm {'Bật' if m.op == 'on' else 'Tắt'} ngay ở đầu trang nhé."


@action("152")
def magnifier(m: Match, ctx: Context) -> str:
    on, off = ("win", "+"), ("win", "esc")
    windows.press(*(on if m.op == "on" else off))
    ctx.on_undo("Bật tắt kính lúp", lambda: windows.press(*(off if m.op == "on" else on)))
    return "Đã bật kính lúp. Bấm Windows và Esc để tắt." if m.op == "on" else "Đã tắt kính lúp."


@action("154")
def gray_screen(m: Match, ctx: Context) -> str:
    want = m.op == "on"
    now, by_key = windows.color_filter()
    if now == want:
        return "Màn hình đang đen trắng rồi." if want else "Màn hình đang có màu bình thường."
    if by_key:
        windows.press("win", "ctrl", "c")
        ctx.on_undo("Màn hình đen trắng", lambda: windows.press("win", "ctrl", "c"))
        return "Đã chuyển màn hình sang đen trắng." if want else "Đã trả lại màu cho màn hình."
    windows.open_target("ms-settings:easeofaccess-colorfilter")
    return ("Mình đã mở trang Bộ lọc màu. " + ("Bạn bật Bộ lọc màu, chọn Thang độ xám" if want else "Bạn tắt Bộ lọc màu")
            + " và bật cả dòng Phím tắt cho bộ lọc màu. Từ lần sau mình tự bật tắt giúp bạn.")


@action("155")
def noise(m: Match, _ctx: Context) -> Reply:
    name = {"rain": "tiếng mưa", "white": "tiếng ồn trắng"}.get(m.op, "")
    return Reply(f"Đang phát {name}. Nói \"tắt {name}\" để dừng." if name else "Đã tắt tiếng nền.", show={"what": "noise", "kind": m.op})


@action("156")
def chime(_m: Match, _ctx: Context) -> Reply:
    return Reply("Đã rung một tiếng chuông pha lê.", show={"what": "chime"})


def _let_go() -> bool:
    global _awake
    with _lock:
        held, _awake = _awake, None
    if held:
        held.done.set()
    return bool(held and held.is_alive())


@action("157")
def keep_awake(m: Match, ctx: Context) -> str:
    global _awake
    held = _let_go()
    if m.op == "off":
        return "Màn hình sẽ tự tắt như bình thường." if held else "Hiện mình không giữ màn hình sáng."
    seconds = int(m.args["sec"])
    awake = windows.Awake(seconds)
    awake.begin()
    with _lock:
        _awake = awake
    ctx.on_undo("Giữ màn hình sáng", _let_go)
    return f"Mình giữ màn hình sáng trong {clock.spoken_length(seconds)}, sau đó Windows tự tắt màn hình như thường."


@action("158")
def wallpaper(m: Match, ctx: Context) -> str:
    settings = ctx.store.config["settings"]
    before = {key: settings.get(key) for key in ("lumi_wallpaper", "lumi_wallpaper_auto")}
    ctx.store.update_settings({"lumi_wallpaper": m.op, "lumi_wallpaper_auto": "off"})  # đang tự đổi theo giờ thì màu vừa chọn sẽ mất ngay
    ctx.on_undo("Đổi hình nền", lambda: ctx.store.update_settings(before))
    return f"Đã đổi hình nền GlassAgent sang màu {WALLPAPERS[m.op]}."


@action("159")
def desktop_icons(m: Match, ctx: Context) -> str:
    show = m.op == "show"
    if windows.desktop_icons(show) == show:
        return "Biểu tượng ngoài màn hình nền đang " + ("hiện" if show else "ẩn") + " rồi."
    ctx.on_undo("Ẩn hiện biểu tượng", lambda: windows.desktop_icons(not show))
    return "Đã hiện lại biểu tượng ngoài màn hình nền." if show else "Đã ẩn biểu tượng ngoài màn hình nền. Nói \"hiện lại biểu tượng ngoài desktop\" khi xong nhé."


@action("160")
def big_clock(_m: Match, _ctx: Context) -> Reply:
    return Reply("Đã mở đồng hồ toàn màn hình. Bấm Esc hoặc bấm vào màn hình để đóng.", show={"what": "clock"})
