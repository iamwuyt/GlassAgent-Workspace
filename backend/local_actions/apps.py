"""Nhóm 7 và 18: nhạc và mở ứng dụng."""
from __future__ import annotations

import re
import subprocess

from . import windows
from .calc import fold
from .registry import Context, HandOver, action
from .router import Match

# Tên gọi quen miệng và thứ Windows mở được mà Start Menu không có dưới tên đó.
KNOWN = {
    "youtube": "https://www.youtube.com", "gmail": "https://mail.google.com", "facebook": "https://www.facebook.com",
    "messenger": "https://www.messenger.com", "tiktok": "https://www.tiktok.com", "google": "https://www.google.com",
    "chatgpt": "https://chatgpt.com", "google maps": "https://www.google.com/maps", "ban do": "https://www.google.com/maps",
    "google drive": "https://drive.google.com", "drive": "https://drive.google.com", "google dich": "https://translate.google.com",
    "lich": "https://calendar.google.com", "calendar": "https://calendar.google.com", "google calendar": "https://calendar.google.com",
    "may tinh bo tui": "calc.exe", "calculator": "calc.exe", "may tinh tay": "calc.exe", "notepad": "notepad.exe", "ghi chu": "notepad.exe",
    "paint": "mspaint.exe", "explorer": "explorer.exe", "file explorer": "explorer.exe", "this pc": "explorer.exe",
    "cai dat": "ms-settings:", "settings": "ms-settings:", "cai dat windows": "ms-settings:", "task manager": "taskmgr.exe",
    "quan ly tac vu": "taskmgr.exe", "microsoft store": "ms-windows-store:", "camera": "microsoft.windows.camera:",
}
ALIASES = {
    "chrome": "google chrome", "trinh duyet": "google chrome", "edge": "microsoft edge", "vscode": "visual studio code", "vs code": "visual studio code",
    "teams": "microsoft teams", "cap cut": "capcut", "tele": "telegram",
}
NOT_APPS = re.compile(r"\b(uninstall|go cai dat|help|readme|website|documentation|manual)\b")


def _squash(name: str) -> str:
    return re.sub(r"[^a-z0-9]", "", fold(name))


@action("61")
def play_pause(m: Match, _ctx: Context) -> str:
    windows.press("play")
    return "Đã bấm phím Phát/Tạm dừng cho ứng dụng nhạc đang mở."


@action("62")
def change_track(m: Match, _ctx: Context) -> str:
    windows.press(m.op)
    return "Đã chuyển sang bài tiếp theo." if m.op == "next" else "Đã quay lại bài trước."


@action("171")
def open_app(m: Match, _ctx: Context) -> str:
    name = fold(m.args["app"])
    wanted = {_squash(name), _squash(ALIASES.get(name, name))}
    try:
        found = [(title, target) for title, target in windows.shortcuts() if not NOT_APPS.search(fold(title))]
        hit = next((s for s in found if _squash(s[0]) in wanted), None)
        if not hit and len(_squash(name)) >= 3:  # "word" mở được "Word 2021"
            starts = [s for s in found if any(_squash(s[0]).startswith(w) for w in wanted)]
            hit = min(starts, key=lambda s: len(s[0]), default=None)
        if not hit and name in KNOWN:
            hit = (m.args["app"], KNOWN[name])
        if not hit:
            raise HandOver
        windows.open_target(hit[1])
    except (OSError, subprocess.SubprocessError):
        raise HandOver
    return f"Đã mở {hit[0]}."
