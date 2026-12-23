"""Nhóm 27 và 28: tab, trang web đang xem và email.

Như browser.py: việc cần danh sách tab hay nội dung trang chỉ làm ở cửa sổ Chrome do GlassAgent mở.
"""
from __future__ import annotations

import base64
import re
import time
from pathlib import Path
from typing import Any, Dict, List, Optional
from urllib.parse import urlsplit

import httpx

import chrome_cdp

from . import calc, clocks, files, text, windows
from .browser import _focus, close_tabs, tabs
from .calc import fold
from .clipboard import _short
from .folders import clean_name
from .registry import Context, LocalError, Plan, action, careful
from .router import Match

MAX_TABS = 60
ATTACHED = re.compile(r"\b(?:dinh kem|kem theo|gui kem|file dinh|tep dinh|attached|attachment|enclosed|xem file|xem tep)\b")


def _cdp(ctx: Context, tab: Dict[str, Any], method: str, params: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    return ctx.wait(chrome_cdp.ChromeCDPClient()._cdp_call(tab["webSocketDebuggerUrl"], method, params, timeout=18))


def _js(ctx: Context, tab: Dict[str, Any], code: str) -> Any:
    return ctx.wait(chrome_cdp.ChromeCDPClient()._eval_js(tab["webSocketDebuggerUrl"], code))


def _seen(ctx: Context, found: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Tab đang hiện trong cửa sổ Chrome của GlassAgent."""
    for tab in found:
        try:
            if _js(ctx, tab, "document.visibilityState") == "visible":
                return tab
        except (OSError, RuntimeError):  # tab đang tải hoặc đang hỏi gì đó
            continue
    raise LocalError("Cửa sổ Chrome của GlassAgent đang thu nhỏ hoặc bị che. Bạn mở nó lên rồi ra lệnh lại nhé.")


def page(ctx: Context) -> Dict[str, Any]:
    tab = _seen(ctx, tabs(ctx)[1])
    if not tab["url"].startswith("http"):
        raise LocalError("Tab đang xem không phải trang web.")
    return tab


def _activate(base: str, tab: Dict[str, Any]) -> None:
    with httpx.Client(timeout=5, trust_env=False) as client:
        client.get(f"{base}/json/activate/{tab['id']}")


@action("261")
def close_right(_m: Match, ctx: Context) -> str:
    # Chrome không cho biết thứ tự tab. Ctrl+9 luôn nhảy tới tab cuối, nên cứ đóng tab cuối cho tới khi gặp lại tab ban đầu.
    base, found = tabs(ctx)
    here, extra = _seen(ctx, found), []
    _activate(base, here)
    window = next((w for w in windows.app_windows() if w.exe in ("chrome.exe", "msedge.exe") and here.get("title", "")[:40] in w.title), None)
    if not window:
        raise LocalError("Không thấy cửa sổ Chrome của GlassAgent.")
    count = 0
    while count < MAX_TABS:
        windows.focus(window)
        windows.press("ctrl", "9")
        time.sleep(0.25)
        last = _seen(ctx, found)
        if last["id"] == here["id"]:
            break
        extra.append(last["url"])
        close_tabs(ctx, [last], base, "Đóng tab bên phải")
        ctx.undos.pop()
        found = [t for t in found if t["id"] != last["id"]]
        count += 1
        _activate(base, here)
        time.sleep(0.15)
    if not extra:
        return "Bên phải tab này không còn tab nào."

    def back() -> None:
        with httpx.Client(timeout=5, trust_env=False) as client:
            for url in reversed(extra):
                client.put(f"{base}/json/new?{url}")
    ctx.on_undo("Đóng tab bên phải", back)
    return f"Đã đóng {len(extra)} tab bên phải."


@action("263")
def own_window(_m: Match, ctx: Context) -> str:
    base, _ = tabs(ctx)
    tab = page(ctx)
    _cdp(ctx, tab, "Target.createTarget", {"url": tab["url"], "newWindow": True})
    with httpx.Client(timeout=5, trust_env=False) as client:
        client.get(f"{base}/json/close/{tab['id']}")
    return f"Đã mở \"{_short(tab.get('title') or tab['url'], 60)}\" trong cửa sổ riêng. Trang được tải lại, chữ đang gõ dở trên đó không mang theo được."


@action("264")
def heavy_tabs(_m: Match, ctx: Context) -> str:
    found, weights = tabs(ctx)[1], []
    for tab in found[:MAX_TABS]:
        try:
            weights.append((int(_js(ctx, tab, "performance.memory ? performance.memory.usedJSHeapSize : 0") or 0), tab.get("title") or tab["url"]))
        except (OSError, RuntimeError):
            continue
    top = sorted((w for w in weights if w[0]), reverse=True)[:3]
    listed = "\n".join(f"{i}. {files.size(size)}: {_short(name, 70)}" for i, (size, name) in enumerate(top, 1))
    return f"Chrome của GlassAgent đang mở {len(found)} tab." + (f" Tốn bộ nhớ nhất, tính riêng phần mã của trang:\n{listed}" if top else "")


def _page_file(tab: Dict[str, Any], suffix: str) -> Path:
    return files.free_name(files.home() / f"{clean_name(tab.get('title') or '') or 'Trang web'}{suffix}")


@action("265")
def page_pdf(_m: Match, ctx: Context) -> str:
    tab = page(ctx)
    data = _cdp(ctx, tab, "Page.printToPDF", {"printBackground": True, "preferCSSPageSize": True})["data"]
    path = _page_file(tab, ".pdf")
    path.write_bytes(base64.b64decode(data))
    ctx.on_undo("Lưu trang thành PDF", lambda: files.discard(path))
    return f"Đã lưu trang thành {path} ({files.size(path.stat().st_size)})."


@action("266")
def page_shot(_m: Match, ctx: Context) -> str:
    tab = page(ctx)
    size = _cdp(ctx, tab, "Page.getLayoutMetrics")["cssContentSize"]
    high = min(size["height"], 16000)  # Chrome không vẽ được ảnh cao hơn
    data = _cdp(ctx, tab, "Page.captureScreenshot", {
        "format": "png", "captureBeyondViewport": True, "clip": {"x": 0, "y": 0, "width": size["width"], "height": high, "scale": 1}})["data"]
    path = _page_file(tab, ".png")
    path.write_bytes(base64.b64decode(data))
    ctx.on_undo("Chụp trang web", lambda: files.discard(path))
    return f"Đã chụp trọn trang vào {path}." + (" Trang dài quá nên mình lấy phần đầu." if size["height"] > high else "")


@action("267")
def bookmarks(_m: Match, ctx: Context) -> str:
    name = _focus()
    windows.press("ctrl", "shift", "b")
    ctx.on_undo("Ẩn hiện thanh dấu trang", lambda: (_focus(), windows.press("ctrl", "shift", "b")))
    return f"Đã đổi trạng thái thanh dấu trang trên {name}."


def _bare(address: str) -> str:
    return re.sub(r"[^a-z0-9]", "", address.lower())


@action("268")
def find_tab(m: Match, ctx: Context) -> str:
    want = fold(m.args["text"])
    base, found = tabs(ctx)
    hit = next((t for t in found if want in fold(t.get("title", ""))), None) or next((t for t in found if _bare(want) in _bare(t["url"])), None)
    if not hit:
        raise LocalError(f"Không có tab nào tên \"{m.args['text']}\" trong {len(found)} tab đang mở.")
    _activate(base, hit)
    return f"Đã chuyển tới tab \"{_short(hit.get('title') or hit['url'], 80)}\"."


@action("269")
def title_and_link(_m: Match, ctx: Context) -> str:
    tab = page(ctx)
    title = re.sub(r"[\[\]\s]+", " ", tab.get("title") or tab["url"]).strip()
    ctx.clips.write(f"[{title}]({tab['url']})", ctx, "Chép tiêu đề và link")
    return f"Đã chép tiêu đề kèm link của \"{_short(title, 80)}\"."


@careful("270")
def forget_site(_m: Match, ctx: Context) -> Plan:
    tab = page(ctx)
    site = urlsplit(tab["url"])
    host, origin = site.hostname or "", f"{site.scheme}://{site.netloc}"

    def do() -> str:
        cookies = _cdp(ctx, tab, "Network.getCookies", {"urls": [tab["url"]]}).get("cookies", [])
        for cookie in cookies:
            _cdp(ctx, tab, "Network.deleteCookies", {"name": cookie["name"], "domain": cookie["domain"], "path": cookie["path"]})
        _cdp(ctx, tab, "Storage.clearDataForOrigin", {"origin": origin, "storageTypes": "all"})
        _cdp(ctx, tab, "Page.reload", {"ignoreCache": True})
        return f"Đã xóa {len(cookies)} cookie và dữ liệu tạm của {host}, trang đang tải lại."
    return Plan(f"Xóa cookie và dữ liệu {host} đã lưu trong Chrome của GlassAgent. Bạn sẽ bị đăng xuất khỏi trang này, việc này không hoàn tác được.", do)


# ---------- email ----------
@action("277")
def greeting(_m: Match, ctx: Context) -> str:
    hour = clocks._now().hour
    part = "buổi sáng" if hour < 11 else "buổi trưa" if hour < 13 else "buổi chiều" if hour < 18 else "buổi tối"
    ctx.clips.write(f"Chào {part} anh/chị,\n\n", ctx, "Chép lời chào")
    return f"Đã chép \"Chào {part} anh/chị,\", sẵn sàng để dán vào email."


@action("278")
def forgot_file(_m: Match, ctx: Context) -> str:
    said = fold(ctx.clips.read())
    if not ATTACHED.search(said):
        return "Email vừa copy không nhắc tới tệp nào."
    return "Email vừa copy có nhắc tới tệp đính kèm. Bạn xem lại đã gắn tệp chưa rồi hãy bấm gửi, mình chỉ đọc được phần chữ bạn copy."


@action("279")
def unique_people(_m: Match, ctx: Context) -> str:
    old = ctx.clips.read()
    found = text.EMAIL.findall(old)
    if not found:
        raise LocalError("Đoạn vừa copy không có địa chỉ email nào.")
    kept = text.emails(old).split("\n")
    ctx.clips.write(", ".join(kept), ctx, "Lọc email trùng")
    same = len(found) - len(kept)
    return f"Còn {calc.plain(len(kept))} địa chỉ" + (f", đã bỏ {same} địa chỉ trùng" if same else ", không có địa chỉ nào trùng") + ". Sẵn sàng để dán vào dòng người nhận."
