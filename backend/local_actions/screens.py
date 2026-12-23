"""Nhóm 21 đến 23: ứng dụng đang chạy, màn hình phụ, trình chiếu, chuột và bàn phím."""
from __future__ import annotations

import datetime as dt
import re
import subprocess
import threading
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

from . import apps, clock, clocks, windows
from .calc import fold
from .common import keep, kept
from .desktop import _name, _top
from .registry import Context, HandOver, LocalError, Plan, Reply, action, careful
from .router import Match

SOCIAL = {
    "zalo.exe": "Zalo", "telegram.exe": "Telegram", "discord.exe": "Discord", "messenger.exe": "Messenger", "whatsapp.exe": "WhatsApp", "viber.exe": "Viber",
    "spotify.exe": "Spotify", "tiktok.exe": "TikTok", "steam.exe": "Steam", "steamwebhelper.exe": "Steam", "facebook.exe": "Facebook", "instagram.exe": "Instagram",
    "epicgameslauncher.exe": "Epic Games", "riotclientux.exe": "Riot", "skype.exe": "Skype",
}
SCROLL_SEC = 1800
SCREENS = {"extend": "mở rộng sang màn hình thứ hai", "clone": "nhân bản ra màn hình thứ hai", "internal": "chỉ hiện trên màn hình chính", "external": "chỉ hiện trên màn hình thứ hai"}
VIETNAMESE = ("unikeynt.exe", "unikey.exe", "evkey64.exe", "evkey32.exe", "evkey.exe", "openkey.exe", "openkey64.exe")
_COMMON = "Ctrl + C chép, Ctrl + V dán, Ctrl + Z hoàn tác, Ctrl + F tìm, Alt + Tab đổi cửa sổ, Windows + V lịch sử clipboard"
_BROWSER = "Ctrl + T tab mới, Ctrl + Shift + T mở lại tab, Ctrl + L tới ô địa chỉ, Ctrl + Tab đổi tab, Ctrl + F tìm trong trang, Ctrl + Shift + N cửa sổ ẩn danh"
SHEETS = {
    "excel.exe": ("Excel", "Ctrl + Shift + L bật bộ lọc, Alt + = cộng nhanh, F4 khóa ô trong công thức, Ctrl + ; chèn ngày, Ctrl + T tạo bảng, Ctrl + 1 định dạng ô, F2 sửa ô"),
    "winword.exe": ("Word", "Ctrl + B in đậm, Ctrl + H thay thế, Ctrl + Enter sang trang mới, Ctrl + Shift + V dán chữ thuần, Shift + F3 đổi hoa thường, Ctrl + 1, 2, 5 giãn dòng"),
    "powerpnt.exe": ("PowerPoint", "F5 chiếu từ đầu, Shift + F5 chiếu từ trang này, Ctrl + M trang mới, Ctrl + D nhân đôi, B bôi đen lúc chiếu, Ctrl + G gộp nhóm"),
    "code.exe": ("VS Code", "Ctrl + P mở tệp, Ctrl + Shift + P bảng lệnh, Ctrl + D chọn từ giống nhau, Alt + ↑ hoặc ↓ chuyển dòng, Ctrl + / ghi chú dòng, Ctrl + ` mở terminal"),
    "photoshop.exe": ("Photoshop", "V di chuyển, B cọ vẽ, Ctrl + J nhân đôi lớp, Ctrl + T biến đổi, Ctrl + Alt + Z lùi nhiều bước, [ và ] đổi cỡ cọ, Ctrl + Shift + S lưu bản khác"),
    "capcut.exe": ("CapCut", "Ctrl + B cắt tại con trỏ, Q xóa bên trái, W xóa bên phải, Dấu cách phát hoặc dừng, Ctrl + E xuất video"),
    "explorer.exe": ("File Explorer", "Ctrl + Shift + N thư mục mới, F2 đổi tên, Alt + ↑ lên thư mục cha, Alt + Enter thuộc tính, Ctrl + L tới ô đường dẫn, Shift + Delete xóa hẳn"),
}
_scroller: Optional[windows.Scroller] = None
_lock = threading.Lock()


# ---------- ứng dụng đang chạy ----------
@careful("201")
def close_hung(_m: Match, _ctx: Context) -> Plan:
    stuck = {windows.owner(w)[0]: w for w in windows.app_windows() if windows.hung(w)}
    if not stuck:
        return Plan("", lambda: "Không có ứng dụng nào đang treo.")

    def do() -> str:
        for pid in stuck:
            windows.kill(pid)
        return f"Đã đóng {len(stuck)} ứng dụng bị treo."
    return Plan(f"Đóng hẳn {len(stuck)} ứng dụng không phản hồi: {', '.join(_name(w) for w in stuck.values())}. Việc chưa lưu trong đó sẽ mất.", do)


@action("202")
def work_set(m: Match, ctx: Context) -> str:
    if m.op == "save":
        names = [n.strip() for n in re.split(r",| và ", m.args["text"]) if n.strip()][:8]
        return keep(ctx, "Lưu bộ ứng dụng", "apps", names, f"Đã nhớ bộ làm việc gồm {len(names)} ứng dụng: {', '.join(names)}.")
    names = kept(ctx, "apps")
    if not names:
        raise LocalError("Bạn chưa chọn bộ ứng dụng. Bạn gõ một lần, ví dụ: \"bộ ứng dụng làm việc gồm Excel, Zalo, Chrome\".")
    opened, missing = [], []
    for name in names:
        try:
            apps.open_app(Match("171", "", "green", "", {"app": name}), ctx)
            opened.append(name)
        except HandOver:
            missing.append(name)
    return (f"Đã mở {', '.join(opened)}." if opened else "") + (f" Không tìm thấy {', '.join(missing)} trên máy." if missing else "")


@careful("203")
def close_social(_m: Match, _ctx: Context) -> Plan:
    found = [w for w in windows.app_windows() if w.exe in SOCIAL]
    if not found:
        return Plan("", lambda: "Không có ứng dụng mạng xã hội hay giải trí nào đang mở.")

    def do() -> str:
        for window in found:
            windows.close_window(window)
        return f"Đã đóng {len(found)} cửa sổ. Ứng dụng có biểu tượng cạnh đồng hồ vẫn nhận tin ở đó."
    return Plan(f"Đóng cửa sổ của {', '.join(sorted({SOCIAL[w.exe] for w in found}))}. Tab trong trình duyệt để nguyên.", do)


@action("204")
def startup(_m: Match, _ctx: Context) -> str:
    try:
        names = windows.startup_apps()
    except (OSError, subprocess.SubprocessError):
        names = []
    windows.open_target("ms-settings:startupapps")
    listed = f"{len(names)} phần mềm khai báo tự chạy cùng máy: {', '.join(names[:15])}." if names else "Mình không đọc được danh sách."
    return f"{listed}\nMình đã mở trang Khởi động, bạn gạt công tắc để tắt thứ không cần."


@careful("205")
def restart_app(_m: Match, _ctx: Context) -> Plan:
    window = _top()
    if window.exe == "explorer.exe":
        raise LocalError("Cửa sổ đang mở là của Windows. Bạn nói \"khởi động lại Explorer\" nhé.")
    path = windows.owner(window)[1]

    def do() -> str:
        windows.close_window(window)
        for _ in range(50):
            time.sleep(0.2)
            if not windows.is_open(window):
                break
        else:
            raise LocalError(f"\"{_name(window)}\" chưa đóng, có thể đang hỏi bạn lưu tệp. Bạn trả lời xong rồi ra lệnh lại nhé.")
        windows.start([path], str(Path(path).parent))
        return f"Đã mở lại {Path(path).stem}."
    return Plan(f"Đóng rồi mở lại ứng dụng của cửa sổ \"{_name(window)}\". Nếu có việc chưa lưu, ứng dụng sẽ hỏi bạn trước.", do)


@action("206")
def bring_up(m: Match, ctx: Context) -> str:
    want = fold(m.args["text"])
    window = next((w for w in windows.app_windows() if want in fold(w.title) or want.replace(" ", "") in w.exe), None)
    if window:
        windows.focus(window)
        return f"Đã đưa \"{_name(window)}\" lên trước."
    return apps.open_app(Match("171", "", "green", "", {"app": m.args["text"]}), ctx)  # mở lại thì app đang ẩn tự hiện cửa sổ của nó


@careful("208")
def sleep(_m: Match, _ctx: Context) -> Plan:
    def do() -> str:
        windows.sleep()
        return "Máy vừa ngủ dậy."
    return Plan("Cho máy tính ngủ. Việc đang làm được giữ nguyên, nhưng Agent, lịch và chuông hẹn giờ sẽ dừng cho tới khi bạn mở máy lại.", do)


@action("210")
def uptime(_m: Match, _ctx: Context) -> str:
    import psutil

    started = psutil.boot_time()
    seconds = int(time.time() - started)
    days, rest = divmod(seconds, 86400)
    length = (f"{days} ngày " if days else "") + clock.spoken_length(rest // 60 * 60 or rest)
    return f"Máy đã bật {length}, từ {time.strftime('%H:%M %d/%m', time.localtime(started))}." + (" Khởi động lại một lần sẽ giúp máy nhẹ hơn." if days >= 7 else "")


# ---------- màn hình ----------
@action("211")
def other_screen(m: Match, ctx: Context) -> str:
    window = _top()
    windows.focus(window)
    there, back = ("left", "right") if m.op == "left" else ("right", "left")
    windows.press("win", "shift", there)
    ctx.on_undo("Chuyển màn hình", lambda: windows.press("win", "shift", back))
    return f"Đã chuyển \"{_name(window)}\" sang màn hình bên {'trái' if m.op == 'left' else 'phải'}, nếu máy đang nối thêm màn hình."


@action("212")
def screens(m: Match, ctx: Context) -> str:
    windows.start(["DisplaySwitch.exe", f"/{m.op}"])
    if m.op != "internal":
        ctx.on_undo("Đổi kiểu màn hình", lambda: windows.start(["DisplaySwitch.exe", "/internal"]))
    return f"Đã chuyển sang {SCREENS[m.op]}. Nếu không thấy hình, bấm Windows + P để chọn lại."


def _slides() -> None:
    window = next((w for w in windows.app_windows() if w.exe == "powerpnt.exe"), None)
    if not window:
        raise LocalError("Không thấy PowerPoint đang mở.")
    windows.focus(window)


@action("214")
def present_here(_m: Match, _ctx: Context) -> str:
    _slides()
    windows.press("shift", "f5")
    return "Đang trình chiếu từ trang hiện tại."


@action("215")
def blackout(_m: Match, _ctx: Context) -> str:
    _slides()
    windows.press("b")
    return "Đã bấm phím B trong PowerPoint: màn chiếu đen đi, bấm lần nữa thì hiện lại."


@action("216")
def center_mouse(_m: Match, _ctx: Context) -> str:
    windows.center_mouse()
    return "Con trỏ đang ở giữa màn hình chính."


@action("218")
def talk_timer(m: Match, ctx: Context) -> Reply:
    seconds = int(m.args["sec"])
    ctx.timers.add("timer", "Thuyết trình", seconds=seconds)
    return Reply(f"Đang đếm ngược {clock.spoken_length(seconds)}, đồng hồ nằm trên Mini-Bar.", pill=True)


@action("220")
def layout(m: Match, ctx: Context) -> str:
    found = windows.app_windows()
    if m.op == "save":
        if not found:
            raise LocalError("Không thấy cửa sổ nào đang mở.")
        places = [{"exe": w.exe, "title": w.title[:120], **windows.where(w)} for w in found[:20]]
        return keep(ctx, "Lưu bố cục cửa sổ", "layout", places, f"Đã nhớ chỗ của {len(places)} cửa sổ. Nói \"khôi phục bố cục cửa sổ\" để xếp lại.")
    saved: List[Dict[str, Any]] = list(kept(ctx, "layout") or [])
    if not saved:
        raise LocalError("Bạn chưa lưu bố cục nào. Xếp cửa sổ cho vừa ý rồi nói \"lưu bố cục cửa sổ\" nhé.")
    before, left = [], list(saved)
    for window in found:  # cùng tên cửa sổ trước, không có thì cùng phần mềm
        spot = next((p for p in left if p["exe"] == window.exe and p["title"] == window.title[:120]), None) or next((p for p in left if p["exe"] == window.exe), None)
        if spot:
            left.remove(spot)
            before.append((window, windows.where(window)))
            windows.put(window, spot)
    if not before:
        raise LocalError("Các ứng dụng trong bố cục đã lưu hiện không mở.")
    ctx.on_undo("Khôi phục bố cục", lambda: [windows.put(w, place) for w, place in before])
    return f"Đã xếp lại {len(before)} cửa sổ." + (f" Còn {len(left)} cửa sổ trong bố cục hiện không mở." if left else "")


# ---------- chuột và bàn phím ----------
def _running() -> List[str]:
    import psutil

    return [(p.info["name"] or "").lower() for p in psutil.process_iter(["name"])]


@action("221")
def input_method(_m: Match, _ctx: Context) -> str:
    if any(name in VIETNAMESE for name in _running()):
        windows.press("ctrl", "shift")
        return "Đã bấm Ctrl + Shift để đổi giữa gõ tiếng Việt và tiếng Anh trong bộ gõ của bạn. Nếu bạn đặt phím khác thì đổi lại phím này trong bộ gõ nhé."
    windows.press("win", "space")
    return "Đã bấm Windows + Dấu cách để đổi sang bàn phím tiếp theo của Windows."


@action("222")
def caps(_m: Match, ctx: Context) -> str:
    from .clipboard import _swap
    return _swap(ctx, "Sửa Caps Lock", str.swapcase, "Đã đảo chữ hoa và chữ thường, sẵn sàng để dán:", "Đoạn vừa copy không có chữ cái nào.")


@action("223")
def today(m: Match, ctx: Context) -> str:
    now: dt.datetime = clocks._now()
    said = f"{now:%d/%m/%Y %H:%M}" if m.op == "time" else f"{now:%d/%m/%Y}"
    ctx.clips.write(said, ctx, "Chép ngày giờ")
    return f"Đã chép {said}, sẵn sàng để dán."


@action("226")
def mouse_speed(m: Match, ctx: Context) -> str:
    level = 5 if m.op == "slow" else 10
    old = windows.pointer_speed(level)
    ctx.on_undo("Đổi tốc độ chuột", lambda: windows.pointer_speed(old))
    return "Con trỏ đã chậm lại một nửa để làm việc tỉ mỉ. Nói \"chuyển chuột về bình thường\" khi xong." if m.op == "slow" else "Con trỏ đã về tốc độ thường của Windows."


@action("227")
def touch_keyboard(_m: Match, ctx: Context) -> str:
    windows.press("win", "ctrl", "o")
    ctx.on_undo("Bàn phím ảo", lambda: windows.press("win", "ctrl", "o"))
    return "Đã bật hoặc tắt bàn phím ảo trên màn hình."


def _stop_scroll() -> bool:
    global _scroller
    with _lock:
        held, _scroller = _scroller, None
    if held:
        held.done.set()
    return bool(held and held.is_alive())


@action("228")
def auto_scroll(m: Match, ctx: Context) -> str:
    global _scroller
    held = _stop_scroll()
    if m.op == "off":
        return "Đã dừng tự cuộn." if held else "Hiện mình không cuộn trang nào."
    window = _top()
    windows.focus(window)
    windows.center_mouse()
    scroller = windows.Scroller(SCROLL_SEC)
    scroller.begin()
    with _lock:
        _scroller = scroller
    ctx.on_undo("Tự cuộn trang", _stop_scroll)
    return f"Đang cuộn chậm \"{_name(window)}\". Nói \"dừng tự cuộn\" để dừng, tối đa {SCROLL_SEC // 60} phút."


@action("229")
def click_lock(m: Match, ctx: Context) -> str:
    on = m.op == "on"
    old = windows.click_lock(on)
    ctx.on_undo("Khóa nhấn chuột", lambda: windows.click_lock(old))
    return "Đã bật: nhấn giữ chuột trái khoảng một giây là chuột tự giữ, nhấn lần nữa để thả." if on else "Đã tắt chế độ tự giữ chuột."


@action("230")
def shortcuts(_m: Match, _ctx: Context) -> str:
    from .browser import EXES

    exe = _top().exe
    name, keys = SHEETS.get(exe) or ((EXES[exe], _BROWSER) if exe in EXES else ("Windows", _COMMON))
    return f"Phím tắt hay dùng của {name}:\n" + "\n".join(re.split(r", (?=[A-ZF\[]|Dấu|Windows)", keys))
