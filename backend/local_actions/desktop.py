"""Nhóm 2: cửa sổ và bàn làm việc Windows."""
from __future__ import annotations

import subprocess
import time
from collections import Counter

from . import calc, windows
from .registry import Context, LocalError, Plan, action, careful
from .router import Match


def _top() -> windows.Window:
    """Cửa sổ người dùng đang làm việc, không tính GlassAgent."""
    found = windows.app_windows()
    if not found:
        raise LocalError("Không thấy cửa sổ ứng dụng nào đang mở.")
    return found[0]


def _name(window: windows.Window) -> str:
    return window.title if len(window.title) <= 60 else window.title[:59] + "…"


@action("11")
def split_screen(_m: Match, ctx: Context) -> str:
    found = windows.app_windows()
    if len(found) < 2:
        raise LocalError("Cần có ít nhất hai cửa sổ đang mở để chia đôi màn hình.")
    left, right = found[:2]
    ctx.on_undo("Chia đôi hai cửa sổ", windows.side_by_side(left, right))
    return f"Đã xếp \"{_name(left)}\" bên trái và \"{_name(right)}\" bên phải."


@action("12")
def show_desktop(_m: Match, ctx: Context) -> str:
    windows.press("win", "d")
    ctx.on_undo("Về màn hình nền", lambda: windows.press("win", "d"))
    return "Đã về màn hình nền."


@action("13")
def pin(m: Match, ctx: Context) -> str:
    window, on = _top(), m.op == "on"
    windows.keep_on_top(window, on)
    ctx.on_undo("Ghim cửa sổ", lambda: windows.keep_on_top(window, not on))
    return f"Đã ghim \"{_name(window)}\" luôn nằm trên cùng." if on else f"Đã bỏ ghim \"{_name(window)}\"."


@action("14")
def taskbar(m: Match, ctx: Context) -> str:
    before = windows.hide_taskbar(m.op == "hide")
    ctx.on_undo("Ẩn hiện thanh tác vụ", lambda: windows.hide_taskbar(before))
    return "Thanh tác vụ sẽ tự ẩn, đưa chuột xuống mép màn hình để hiện lại." if m.op == "hide" else "Thanh tác vụ đã luôn hiện."


@action("15")
def virtual_desktop(m: Match, ctx: Context) -> str:
    if m.op == "new":
        windows.press("win", "ctrl", "d")
        return "Đã tạo một màn hình ảo mới."
    there, back = ("left", "right") if m.op == "prev" else ("right", "left")
    windows.press("win", "ctrl", there)
    ctx.on_undo("Chuyển màn hình ảo", lambda: windows.press("win", "ctrl", back))
    return f"Đã chuyển sang màn hình ảo bên {'trái' if m.op == 'prev' else 'phải'}, nếu có."


@action("16")
def resize(m: Match, ctx: Context) -> str:
    window = _top()
    windows.show_window(window, m.op)
    ctx.on_undo("Phóng to hoặc trả cỡ cửa sổ", lambda: windows.show_window(window, "restore" if m.op == "max" else "max"))
    return f"Đã phóng to \"{_name(window)}\"." if m.op == "max" else f"Đã trả \"{_name(window)}\" về cỡ cũ."


def heavy_apps(count: int = 5) -> str:
    """Các ứng dụng dùng nhiều RAM nhất, cộng mọi tiến trình cùng tên."""
    import psutil

    memory: Counter = Counter()
    for process in psutil.process_iter(["name", "memory_info"]):
        info = process.info
        if info["memory_info"] and info["name"] and info["name"] not in ("System Idle Process", "Memory Compression"):
            memory[info["name"].removesuffix(".exe")] += info["memory_info"].rss
    return "\n".join(f"{i}. {name}: {calc.pretty(round(size / 1024 ** 3, 1)) + ' GB' if size >= 1024 ** 3 else f'{round(size / 1024 ** 2)} MB'}"
                     for i, (name, size) in enumerate(memory.most_common(count), 1))


@action("17")
def task_manager(m: Match, _ctx: Context) -> str:
    if m.op == "open":
        windows.open_target("taskmgr.exe")
        return "Đã mở Task Manager."
    return "Ứng dụng đang dùng nhiều RAM nhất:\n" + heavy_apps()


@action("18")
def screen_off(_m: Match, _ctx: Context) -> str:
    windows.screen_off()
    return "Đã tắt màn hình, máy và Agent vẫn chạy. Chạm chuột hoặc bàn phím để sáng lại."


@careful("19")
def restart_explorer(_m: Match, _ctx: Context) -> Plan:
    windows.need_windows()

    def do() -> str:
        try:
            windows.restart_explorer()
        except subprocess.SubprocessError as exc:
            raise LocalError(f"Không khởi động lại được Explorer: {exc}") from exc
        return "Đã khởi động lại Windows Explorer."
    return Plan("Khởi động lại Windows Explorer. Thanh tác vụ sẽ biến mất vài giây và các cửa sổ thư mục đang mở sẽ đóng lại.", do)


@action("20")
def only_this(_m: Match, ctx: Context) -> str:
    found = windows.app_windows()
    if len(found) < 2:
        return "Chỉ có một cửa sổ đang mở nên không cần thu gọn gì."
    keep, others = found[0], found[1:]
    for window in others:
        windows.show_window(window, "min")

    def back() -> None:
        for window in reversed(others):
            windows.show_window(window, "restore")
        time.sleep(0.2)
        windows.focus(keep)
    ctx.on_undo("Thu nhỏ các cửa sổ khác", back)
    return f"Đã giữ lại \"{_name(keep)}\" và thu nhỏ {len(others)} cửa sổ khác."
