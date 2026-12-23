"""Nhóm 33: ghi chú hằng ngày. Mỗi ghi chú là một tệp .md trong Tài liệu/GlassAgent/Ghi chú, mở được bằng mọi phần mềm."""
from __future__ import annotations

import re
import time
import zipfile
from pathlib import Path
from typing import List

from . import clocks, files, windows
from .calc import fold
from .clipboard import _short
from .common import note_path
from .daily import _append
from .registry import Context, LocalError, Reply, action
from .router import Match

FOLDER = "Ghi chú"
TAGS = {"quan-trong": "Quan trọng", "y-tuong": "Ý tưởng"}


def _today() -> Path:
    return note_path(FOLDER, f"{clocks._now():%Y-%m-%d}.md")


def _head() -> str:
    return f"# Ghi chú {clocks._now():%d/%m/%Y}\n\n"


def _all() -> List[Path]:
    """Mọi ghi chú GlassAgent từng tạo, mới nhất đứng đầu."""
    root = files.home()
    found = [p for p in root.rglob("*") if p.suffix.lower() in (".md", ".txt") and p.is_file() and not p.name.startswith("Tab ")]
    return sorted(found, key=lambda p: -p.stat().st_mtime)


def _need() -> List[Path]:
    found = _all()
    if not found:
        raise LocalError("Bạn chưa có ghi chú nào. Nói \"thêm vào ghi chú hôm nay\" rồi tới nội dung nhé.")
    return found


def _text(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="replace")


@action("321")
def open_today(_m: Match, ctx: Context) -> str:
    path = _today()
    if not path.exists():
        _append(ctx, "Tạo ghi chú hôm nay", path, "", _head())
    windows.open_target(str(path))
    return f"Đã mở ghi chú hôm nay: {path}"


@action("322")
def add(m: Match, ctx: Context) -> str:
    _append(ctx, "Thêm vào ghi chú hôm nay", _today(), f"- {clocks._now():%H:%M} {m.args['text']}\n", _head())
    return f"Đã ghi vào ghi chú hôm nay: {m.args['text']}"


@action("323")
def search(m: Match, _ctx: Context) -> str:
    want, hits = fold(m.args["text"]), []
    for path in _need():
        for line in _text(path).splitlines():
            if want in fold(line):
                hits.append(f"{path.stem}: {_short(line.lstrip('-# '), 120)}")
    if not hits:
        return f"Không ghi chú nào có \"{m.args['text']}\"."
    return f"Có {len(hits)} chỗ nhắc tới \"{m.args['text']}\":\n" + "\n".join(f"{i}. {h}" for i, h in enumerate(hits[:12], 1)) + (f"\nvà {len(hits) - 12} chỗ nữa." if len(hits) > 12 else "")


@action("324")
def unfinished(_m: Match, _ctx: Context) -> str:
    left = [(path.stem, line.split("[ ]", 1)[1].strip()) for path in _need() for line in _text(path).splitlines() if re.match(r"\s*[-*] \[ \] *\S", line)]
    if not left:
        return "Không còn việc nào chưa xong trong ghi chú. Mình tìm các dòng bắt đầu bằng \"- [ ]\"."
    return f"Còn {len(left)} việc chưa xong trong ghi chú:\n" + "\n".join(f"{i}. {what} ({name})" for i, (name, what) in enumerate(left[:20], 1))


@action("325")
def tag(m: Match, ctx: Context) -> str:
    path, mark = _need()[0], f"#{m.args['tag']}"
    if mark in _text(path):
        return f"\"{path.stem}\" đã có thẻ {TAGS[m.args['tag']]} rồi."
    _append(ctx, "Gắn thẻ ghi chú", path, f"\n{mark}\n")
    return f"Đã gắn thẻ {TAGS[m.args['tag']]} cho \"{path.stem}\"."


@action("326")
def open_last(_m: Match, _ctx: Context) -> str:
    path = _need()[0]
    windows.open_target(str(path))
    return f"Đã mở \"{path.stem}\", sửa lần cuối lúc {time.strftime('%H:%M %d/%m', time.localtime(path.stat().st_mtime))}."


@action("327")
def this_week(_m: Match, _ctx: Context) -> str:
    now = clocks._now()
    monday = now.replace(hour=0, minute=0, second=0, microsecond=0).timestamp() - now.weekday() * 86400
    found = [p for p in _all() if p.stat().st_mtime >= monday]
    if not found:
        return "Tuần này bạn chưa viết ghi chú nào."
    words = sum(sum(any(c.isalnum() for c in w) for w in _text(p).split()) for p in found)
    return f"Tuần này bạn viết hoặc sửa {len(found)} ghi chú, tổng cộng {words} từ."


@action("328")
def to_pdf(_m: Match, ctx: Context) -> str:
    from .docs import page_of, print_page

    try:
        chosen = [p for p in files.explorer()[1] if p.suffix.lower() in (".md", ".txt")]
    except LocalError:
        chosen = []
    path = chosen[0] if chosen else _need()[0]
    target = files.free_name(path.with_suffix(".pdf"))
    print_page(page_of(path), target)
    ctx.on_undo("Xuất ghi chú sang PDF", lambda: files.discard(target))
    return f"Đã xuất \"{path.stem}\" thành {target}"


@action("329")
def back_up(_m: Match, ctx: Context) -> str:
    found = _need()
    target = files.free_name(files.home() / f"Sao lưu ghi chú {files.stamp()}.zip")
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED, strict_timestamps=False) as box:
        for path in found:
            box.write(path, path.relative_to(files.home()))
    ctx.on_undo("Sao lưu ghi chú", lambda: files.discard(target))
    return f"Đã nén {len(found)} ghi chú vào {target} ({files.size(target.stat().st_size)})."


@action("330")
def pin(m: Match, ctx: Context) -> Reply:
    words = "" if m.op == "off" else m.args["text"][:120]
    before = str(ctx.store.config["settings"].get("mini_note") or "")
    if not words and not before:
        return Reply("Mini-Bar đang không ghim gì.")
    ctx.store.update_settings({"mini_note": words})
    ctx.on_undo("Ghim ghi chú", lambda: ctx.store.update_settings({"mini_note": before}))
    return Reply(f"Đã ghim lên Mini-Bar: {words}" if words else "Đã bỏ ghim ghi chú trên Mini-Bar.", pill=bool(words))
