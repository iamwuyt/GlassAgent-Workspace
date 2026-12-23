"""Nhóm 6: trình duyệt và tab.

Chrome chỉ cho đọc danh sách tab ở cửa sổ do GlassAgent mở, nên việc cần danh sách tab chỉ làm ở đó.
Việc trên trang đang xem thì bấm phím tắt vào cửa sổ trình duyệt dùng gần nhất.
"""
from __future__ import annotations

import re
import subprocess
import time
from typing import Any, Dict, List, Tuple

import httpx

import chrome_cdp

from . import files, text, windows
from .registry import Context, LocalError, action
from .router import Match

EXES = {"chrome.exe": "Chrome", "msedge.exe": "Edge", "brave.exe": "Brave", "firefox.exe": "Firefox", "opera.exe": "Opera", "vivaldi.exe": "Vivaldi",
        "browser.exe": "Cốc Cốc"}
DAILY = (("Gmail", "https://mail.google.com"), ("Drive", "https://drive.google.com"), ("YouTube", "https://www.youtube.com"),
         ("Maps", "https://www.google.com/maps"))
BLANK = re.compile(r"^(?:about:blank|(?:chrome|edge)://(?:newtab|new-tab-page).*)$")


def _focus() -> str:
    window = next((w for w in windows.app_windows() if w.exe in EXES), None)
    if not window:
        raise LocalError("Không thấy cửa sổ trình duyệt nào đang mở.")
    windows.focus(window)
    return EXES[window.exe]


def tabs(ctx: Context) -> Tuple[str, List[Dict[str, Any]]]:
    """Địa chỉ điều khiển và các tab của Chrome do GlassAgent mở."""
    client = chrome_cdp.ChromeCDPClient()
    found = ctx.wait(client._find_existing_cdp())
    if not found:
        raise LocalError("Trình duyệt chỉ cho mình xem danh sách tab ở cửa sổ Chrome do GlassAgent mở, mà cửa sổ đó đang đóng.")
    return client.base_url, found


def close_tabs(ctx: Context, extra: List[Dict[str, Any]], base: str, label: str) -> int:
    """Đóng các tab đã chọn, hoàn tác thì mở lại đúng địa chỉ."""
    closed = []
    with httpx.Client(timeout=5, trust_env=False) as client:
        for tab in extra:
            if client.get(f"{base}/json/close/{tab['id']}").status_code == 200:
                closed.append(tab["url"])

    def back() -> None:
        with httpx.Client(timeout=5, trust_env=False) as client:
            for url in closed:
                client.put(f"{base}/json/new?{url}")
    if closed:
        ctx.on_undo(label, back)
    return len(closed)


def spare(found: List[Dict[str, Any]], blank: bool = False) -> List[Dict[str, Any]]:
    """Các tab trùng địa chỉ, thêm tab trống nếu `blank`. Luôn chừa lại ít nhất một tab."""
    seen, extra = set(), []
    for tab in found:
        if tab["url"] in seen or (blank and BLANK.match(tab["url"])):
            extra.append(tab)
        seen.add(tab["url"])
    return extra[1:] if len(extra) == len(found) else extra


def save_tabs(ctx: Context, found: List[Dict[str, Any]]) -> str:
    kept = [t for t in found if t["url"].startswith("http")]
    if not kept:
        raise LocalError("Không có trang web nào đang mở để lưu.")
    path = files.free_name(files.home() / f"Tab {files.stamp()}.md")
    lines = [f"- [{re.sub(r'[][]', ' ', t.get('title') or t['url']).strip()}]({t['url']})" for t in kept]
    path.write_text(f"# Tab đang mở {time.strftime('%d/%m/%Y %H:%M')}\n\n" + "\n".join(lines) + "\n", encoding="utf-8")
    ctx.on_undo("Lưu danh sách tab", path.unlink)
    return f"Đã lưu {len(kept)} trang vào {path}"


@action("51")
def daily(_m: Match, _ctx: Context) -> str:
    for _, url in DAILY:
        windows.open_target(url)
    return "Đã mở " + ", ".join(name for name, _ in DAILY[:-1]) + f" và {DAILY[-1][0]}."


@action("52")
def reopen(_m: Match, _ctx: Context) -> str:
    name = _focus()
    windows.press("ctrl", "shift", "t")
    return f"Đã mở lại tab vừa đóng trên {name}."


@action("53")
def close_same(_m: Match, ctx: Context) -> str:
    base, found = tabs(ctx)
    count = close_tabs(ctx, spare(found), base, "Đóng tab trùng")
    return f"Đã đóng {count} tab trùng." if count else "Không có tab nào trùng nhau."


@action("54")
def mute(m: Match, ctx: Context) -> str:
    on = m.op == "on"
    hit = windows.mute_apps(EXES, on)
    if not hit:
        raise LocalError("Không có trình duyệt nào đang phát tiếng.")
    ctx.on_undo("Tắt tiếng tab", lambda: windows.mute_apps(EXES, not on))
    names = " và ".join(sorted({EXES[exe] for exe in hit}))
    return f"Đã tắt tiếng mọi tab của {names}, tiếng của app khác vẫn còn." if on else f"Đã bật tiếng lại cho {names}."


@action("55")
def save(_m: Match, ctx: Context) -> str:
    return save_tabs(ctx, tabs(ctx)[1])


@action("56")
def private(_m: Match, _ctx: Context) -> str:
    exe = chrome_cdp._find_browser_exe()
    if not exe:
        raise LocalError("Không tìm thấy Chrome hoặc Edge trên máy.")
    subprocess.Popen([exe, "--inprivate" if "msedge" in exe.lower() else "--incognito"])
    return "Đã mở cửa sổ ẩn danh."


@action("57")
def zoom(_m: Match, _ctx: Context) -> str:
    name = _focus()
    windows.press("ctrl", "0")
    return f"Đã đưa trang trên {name} về 100%."


@action("58")
def copy_link(_m: Match, ctx: Context) -> str:
    old = windows.read_clipboard()
    name = _focus()
    windows.write_clipboard("")
    windows.press("ctrl", "l")
    time.sleep(0.15)
    windows.press("ctrl", "c")
    copied = ""
    for _ in range(10):
        time.sleep(0.05)
        copied = windows.read_clipboard()
        if copied:
            break
    windows.press("esc")
    windows.press("esc")
    if not text.only_link(copied):
        windows.write_clipboard(old)
        raise LocalError(f"Trang đang mở trên {name} không có link để chép.")
    ctx.clips.add(copied)
    if old:
        ctx.on_undo("Chép link trang đang xem", lambda: windows.write_clipboard(old))
    return f"Đã chép {copied}"


@action("59")
def open_link(m: Match, ctx: Context) -> str:
    url = m.args.get("url") or next(iter(text.links(ctx.clips.read())), "")
    if not re.match(r"https?://", url, re.I):  # không bao giờ mở tệp hay lệnh từ clipboard
        raise LocalError("Đoạn vừa copy không có link nào.")
    windows.open_target(url)
    return f"Đã mở {url}"


@action("60")
def reload(_m: Match, _ctx: Context) -> str:
    name = _focus()
    windows.press("ctrl", "shift", "r")
    return f"Đã tải lại trang trên {name}, bỏ qua bộ nhớ đệm."
