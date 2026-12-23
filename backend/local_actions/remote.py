"""Nhóm 19: việc điện thoại hay nhờ máy tính làm qua mạng nhà. Gõ thẳng trên máy tính cũng chạy.

Loa, micro, nhạc, tắt màn hình và tình trạng máy dùng lại tác vụ sẵn có: điện thoại gửi đúng câu lệnh của các tác vụ đó.
"""
from __future__ import annotations

import base64
import io
import os
import time
from pathlib import Path
from typing import Iterable, List

from . import clock, files, windows
from .calc import fold
from .dev import recent_projects
from .registry import Context, LocalError, Plan, Reply, action, careful
from .router import Match

MAX_WAIT = 24 * 3600
SHOT_EDGE = 1600
SLIDES = ("powerpnt.exe", "soffice.bin", "acrobat.exe", "acrord32.exe")
KNOWN = {"downloads": ("tai xuong", "downloads", "download"), "documents": ("tai lieu", "documents"), "desktop": ("man hinh nen", "desktop"), "pictures": ("anh", "hinh", "pictures")}


@careful("184")
def shut_down(m: Match, ctx: Context) -> Plan:
    windows.need_windows()

    def cancel() -> str:
        code, _ = windows.run(["shutdown", "/a"])
        return "Hiện không có hẹn giờ tắt máy nào." if code else "Đã hủy hẹn giờ tắt máy."
    if m.op == "off":
        return Plan("", cancel)
    seconds = int(m.args["sec"])
    if not 60 <= seconds <= MAX_WAIT:
        raise LocalError("Bạn hẹn từ 1 phút đến 24 giờ nhé.")
    length = clock.spoken_length(seconds)

    def do() -> str:
        windows.run(["shutdown", "/a"])  # đang có hẹn cũ thì thay bằng hẹn mới
        code, said = windows.run(["shutdown", "/s", "/t", str(seconds), "/c", "GlassAgent hẹn giờ tắt máy."])
        if code:
            raise LocalError(f"Windows không nhận hẹn giờ tắt máy: {said.strip()[:160]}")
        ctx.on_undo("Hẹn giờ tắt máy", cancel)
        return f"Máy tính sẽ tắt sau {length}. Nói \"hủy tắt máy tính\" nếu bạn đổi ý."
    return Plan(f"Tắt máy tính sau {length}. Tới giờ Windows đóng hết ứng dụng, việc chưa lưu sẽ mất.", do)


def grab() -> bytes:
    """Ảnh mọi màn hình, thu gọn để gửi qua mạng nhà."""
    import mss
    from PIL import Image

    try:
        with mss.mss() as screen:
            shot = screen.grab(screen.monitors[0])
    except Exception as exc:
        raise LocalError(f"Không chụp được màn hình: {exc}") from exc
    image = Image.frombytes("RGB", shot.size, shot.bgra, "raw", "BGRX")
    image.thumbnail((SHOT_EDGE, SHOT_EDGE))
    out = io.BytesIO()
    image.save(out, "JPEG", quality=72)
    return out.getvalue()


@action("185")
def show_screen(_m: Match, _ctx: Context) -> Reply:
    return Reply(f"Màn hình máy tính lúc {time.strftime('%H:%M:%S')}.", image=base64.b64encode(grab()).decode())


def _match(names: Iterable[Path], want: str) -> List[Path]:
    found = [(fold(p.name), p) for p in names]
    return [p for name, p in found if name == want] or [p for name, p in found if want in name]


def _children(folder: Path) -> List[Path]:
    try:
        return [p for p in folder.iterdir() if p.is_dir() and not files._hidden(p)]
    except OSError:
        return []


@action("186")
def open_project(m: Match, _ctx: Context) -> str:
    recent = [p if p.is_dir() else p.parent for p in recent_projects()]
    want = fold(m.args.get("text", ""))
    if not want:
        if not recent:
            raise LocalError("Mình chưa biết dự án nào gần đây. Bạn nói thêm tên thư mục nhé, ví dụ \"mở dự án GlassAgent\".")
        target = recent[0]
    else:
        known = next((key for key, names in KNOWN.items() if want in names), None)
        shelves = [windows.folder(name) for name in ("documents", "desktop", "downloads")] + [Path.home()]
        shelves += [Path.home() / name for name in ("Projects", "source" + os.sep + "repos", "Code", "dev")] + [p.parent for p in recent]
        found = [windows.folder(known)] if known else _match(recent, want) or _match((c for shelf in dict.fromkeys(shelves) for c in _children(shelf)), want)
        if not found:
            raise LocalError(f"Không thấy thư mục nào tên {m.args['text']} trong Tài liệu, Màn hình nền, Tải xuống hay các dự án gần đây.")
        target = found[0]
    windows.open_target(str(target))
    return f"Đã mở thư mục {target} trên máy tính."


@action("187")
def slide(m: Match, _ctx: Context) -> str:
    found = windows.app_windows()
    show = next((w for w in found if w.exe in SLIDES or "slide" in fold(w.title) or "trinh chieu" in fold(w.title)), found[0] if found else None)
    if not show:
        raise LocalError("Không thấy cửa sổ trình chiếu nào đang mở.")
    windows.focus(show)
    windows.press("right" if m.op == "next" else "left")
    return "Đã sang trang tiếp theo." if m.op == "next" else "Đã lùi về trang trước."


@action("189")
def agent(m: Match, ctx: Context) -> str:
    if m.op == "pause":
        if not ctx.wait(ctx.runs.pause(ctx.emit)):
            raise LocalError("Hiện không có phiên Agent nào đang chạy.")
        return "Đã tạm dừng Agent. Nói \"tiếp tục agent\" để chạy tiếp."
    if not any(run["status"] == "paused_user" for run in ctx.runs.get_state()["runs"]):
        raise LocalError("Không có phiên Agent nào đang tạm dừng.")
    ctx.wait(ctx.runs.resume(ctx.emit))
    return "Agent đang làm tiếp."
