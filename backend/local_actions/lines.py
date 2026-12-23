"""Nhóm 25 và 26: sửa danh sách vừa copy, đổi màu và các phép tính hằng ngày."""
from __future__ import annotations

import base64
import difflib
import io
from typing import Callable, List

from . import calc, sums, text
from .clipboard import _short, _swap
from .registry import Context, LocalError, Reply, action
from .router import Match

READY = "sẵn sàng để dán:"
BASE_PX = 16


def _pull(ctx: Context, label: str, what: str, find: Callable[[str], str]) -> str:
    found = find(ctx.clips.read())
    if not found:
        raise LocalError(f"Đoạn vừa copy không có {what} nào.")
    ctx.clips.write(found, ctx, label)
    count = found.count("\n") + 1
    return f"Đã lọc ra {count} {what}, {READY}\n{_short(found)}"


@action("241")
def emails(_m: Match, ctx: Context) -> str:
    return _pull(ctx, "Lọc email", "địa chỉ email", text.emails)


@action("242")
def phones(_m: Match, ctx: Context) -> str:
    return _pull(ctx, "Lọc số điện thoại", "số điện thoại", text.phones)


@action("243")
def links(_m: Match, ctx: Context) -> str:
    return _pull(ctx, "Lọc link", "link", text.all_links)


@action("244")
def no_tone(m: Match, ctx: Context) -> str:
    if m.op == "slug":
        return _swap(ctx, "Tạo tên không dấu", text.slug, f"Đã đổi thành tên không dấu, {READY}", "Đoạn vừa copy đã là tên không dấu rồi.")
    return _swap(ctx, "Bỏ dấu tiếng Việt", text.no_tone, f"Đã bỏ dấu, {READY}", "Đoạn vừa copy không có dấu nào.")


@action("245")
def one_line(_m: Match, ctx: Context) -> str:
    return _swap(ctx, "Gộp dòng", text.one_line, f"Đã gộp thành một dòng, {READY}", "Đoạn vừa copy chỉ có một dòng.")


@action("246")
def number(_m: Match, ctx: Context) -> str:
    return _swap(ctx, "Đánh số dòng", text.number_lines, f"Đã đánh số từng dòng, {READY}", "Các dòng đã có số thứ tự rồi.")


@action("247")
def around(m: Match, ctx: Context) -> str:
    words, end = m.args["text"], m.op == "end"
    return _swap(ctx, "Thêm chữ vào dòng", lambda t: text.around_lines(t, words, end), f"Đã thêm \"{words}\" vào {'cuối' if end else 'đầu'} mỗi dòng, {READY}", "Đoạn vừa copy không có dòng nào.")


@action("248")
def markdown_table(_m: Match, ctx: Context) -> str:
    rows = [line.split("\t") for line in ctx.clips.read().strip("\r\n").splitlines()]
    if len(rows[0]) < 2:
        raise LocalError("Đoạn vừa copy không phải bảng. Bạn bôi đen các ô trong Excel, copy rồi ra lệnh lại nhé.")
    wide = max(map(len, rows))
    cells = [[c.strip().replace("|", "\\|") for c in row] + [""] * (wide - len(row)) for row in rows]
    lines = ["| " + " | ".join(row) + " |" for row in cells]
    ctx.clips.write("\n".join([lines[0], "|" + " --- |" * wide, *lines[1:]]), ctx, "Đổi bảng sang Markdown")
    return f"Đã đổi bảng {len(rows)} dòng, {wide} cột sang Markdown, sẵn sàng để dán."


@action("249")
def compare(_m: Match, ctx: Context) -> str:
    found = ctx.clips.items()[:2]
    if len(found) < 2:
        raise LocalError("Mình cần hai đoạn bạn copy kể từ lúc mở GlassAgent. Copy đoạn cũ, rồi đoạn mới, rồi ra lệnh lại nhé.")
    new, old = (t.splitlines() for t in found)
    changes = [line for line in difflib.unified_diff(old, new, n=0, lineterm="") if line[:1] in "+-" and line[:3] not in ("+++", "---")]
    if not changes:
        return "Hai đoạn vừa copy giống hệt nhau."
    gone, added = sum(c[0] == "-" for c in changes), sum(c[0] == "+" for c in changes)
    shown = [("Bỏ: " if c[0] == "-" else "Thêm: ") + _short(c[1:], 120) for c in changes[:20]]
    return f"So với đoạn copy trước, đoạn mới bỏ {gone} dòng và thêm {added} dòng:\n" + "\n".join(shown) + (f"\nvà {len(changes) - 20} dòng khác nữa." if len(changes) > 20 else "")


@action("250")
def no_html(_m: Match, ctx: Context) -> str:
    return _swap(ctx, "Bỏ thẻ HTML", text.no_html, f"Đã bỏ thẻ HTML, {READY}", "Đoạn vừa copy không có thẻ HTML nào.")


def swatch(colors: List[List[int]], wide: int = 320, high: int = 120) -> str:
    from PIL import Image

    sheet, out = Image.new("RGB", (wide, high)), io.BytesIO()
    for i, color in enumerate(colors):
        sheet.paste(tuple(color), (wide * i // len(colors), 0, wide * (i + 1) // len(colors), high))
    sheet.save(out, "JPEG", quality=95)
    return base64.b64encode(out.getvalue()).decode()


@action("255")
def color(m: Match, ctx: Context) -> Reply:
    if m.op == "hex":
        found = sums.read_color(m.args["hex"])
    elif m.op == "rgb":
        found = sums.read_color(", ".join(m.args[k] for k in "xyz"))
    else:
        found = sums.read_color(ctx.clips.read())
    if not found:
        raise LocalError("Mình không đọc được mã màu này. Mã đúng có dạng #1A73E8 hoặc rgb(26, 115, 232).")
    return Reply("\n".join(sums.color(*found)), image=swatch([found]))


@action("256")
def ratio(m: Match, _ctx: Context) -> str:
    x, y = (max(1, int(float(m.args[k]))) for k in "xy")
    return sums.frame(x, y) if m.op == "of" else sums.side(x, y, int(float(m.args["z"])), m.op)


@action("257")
def profit(m: Match, _ctx: Context) -> str:
    cost = int(m.args["vnd"])
    return sums.margin(cost, int(m.args["vndb"])) if m.op == "margin" else sums.price(cost, float(m.args["n"]))


@action("258")
def add_up(_m: Match, ctx: Context) -> str:
    found = text.numbers(ctx.clips.read())
    if not found:
        raise LocalError("Đoạn vừa copy không có số nào.")
    return sums.column(found)


@action("259")
def in_words(m: Match, ctx: Context) -> str:
    amount = calc.money(ctx.clips.read().strip()) if m.op == "clip" else int(m.args["vnd"])
    if not amount:
        raise LocalError("Đoạn vừa copy không phải một số tiền.")
    said = text.money_words(amount)
    ctx.clips.write(said, ctx, "Đọc số tiền")
    return f"{sums.dong(amount)}: {said}. Đã chép vào clipboard."


@action("260")
def pixels(m: Match, _ctx: Context) -> str:
    amount, to = float(m.args["x"]), m.args["to"]
    if to == "px":
        return f"{calc.pretty(amount)} rem = {calc.pretty(amount * BASE_PX)} px, tính theo cỡ chữ gốc {BASE_PX}px."
    if to == "rem":
        return f"{calc.pretty(amount)} px = {calc.pretty(round(amount / BASE_PX, 4))} rem, tính theo cỡ chữ gốc {BASE_PX}px."
    return f"{calc.pretty(amount)} px là " + ", ".join(f"{calc.pretty(round(amount / k, 2))} dp ở màn {name}" for name, k in (("mdpi", 1), ("hdpi", 1.5), ("xhdpi", 2), ("xxhdpi", 3), ("xxxhdpi", 4))) + "."
