"""Nhóm 17: ghi chép hằng ngày. Mọi thứ nằm trên máy này: sổ tay trong thư mục dữ liệu, chi tiêu và ý tưởng trong Tài liệu/GlassAgent."""
from __future__ import annotations

import calendar
import csv
import datetime as dt
import io
import json
import re
import threading
from pathlib import Path
from typing import Any, Callable, Dict, List

from . import calc, clock, files
from .calc import fold
from .clocks import _now
from .registry import Context, LocalError, Reply, action
from .router import Match

CUPS = 8
MAX_LIST = 200
HEADER = ["Ngày", "Giờ", "Nội dung", "Số tiền"]
_lock = threading.RLock()


# ---------- sổ tay ----------
def _path(ctx: Context) -> Path:
    return Path(ctx.store.data_dir) / "so-tay.json"


def read_book(ctx: Context) -> Dict[str, Any]:
    book: Dict[str, Any] = {"water": {}, "buy": [], "todo": [], "trip": [], "kept": {}}
    try:
        saved = json.loads(_path(ctx).read_text(encoding="utf-8"))
        book.update({k: v for k, v in saved.items() if k in book and isinstance(v, type(book[k]))})
    except (OSError, ValueError, AttributeError):
        pass
    return book


def _change(ctx: Context, label: str, edit: Callable[[Dict[str, Any]], str]) -> str:
    """Sửa sổ tay rồi lưu. Có đường trả lại như trước khi sửa."""
    with _lock:
        path, book = _path(ctx), read_book(ctx)
        before = json.dumps(book, ensure_ascii=False)
        said = edit(book)
        after = json.dumps(book, ensure_ascii=False)
        if after == before:
            return said

        def save(content: str) -> None:
            draft = path.with_suffix(".tmp")
            draft.write_text(content, encoding="utf-8")
            draft.replace(path)
        save(after)
    ctx.on_undo(label, lambda: save(before))
    return said


def _today() -> str:
    return _now().strftime("%Y-%m-%d")


def _listed(items: List[str]) -> str:
    return "\n".join(f"{i}. {item}" for i, item in enumerate(items, 1))


def _find(items: List[str], text: str) -> int:
    """Vị trí mục khớp tên, -1 nếu không có."""
    want = fold(text)
    names = [fold(item) for item in items]
    return names.index(want) if want in names else next((i for i, name in enumerate(names) if want in name or name in want), -1)


@action("161")
def water(m: Match, ctx: Context) -> str:
    def edit(book: Dict[str, Any]) -> str:
        day = _today()
        count = int(book["water"].get("n", 0)) if book["water"].get("day") == day else 0
        if m.op != "view":
            count = max(0, count + (1 if m.op == "add" else -1))
            book["water"] = {"day": day, "n": count}
        if not count:
            return "Hôm nay bạn chưa ghi cốc nước nào."
        left = f"còn {CUPS - count} cốc nữa là đủ {CUPS}." if count < CUPS else f"đủ {CUPS} cốc rồi."
        return f"Hôm nay bạn đã uống {count} cốc nước, {left}"
    return _change(ctx, "Đếm cốc nước", edit)


@action("167")
def shopping(m: Match, ctx: Context) -> str:
    def edit(book: Dict[str, Any]) -> str:
        items: List[str] = book["buy"]
        text = m.args.get("text", "")
        if m.op == "add":
            new = [part.strip() for part in re.split(r",| và ", text) if part.strip()] or [text]
            if len(items) + len(new) > MAX_LIST:
                raise LocalError(f"Danh sách đã có {MAX_LIST} món, bạn xóa bớt nhé.")
            fresh = [item for item in new if fold(item) not in map(fold, items)]
            items += fresh
            return f"Đã thêm {', '.join(fresh)}. Danh sách cần mua có {len(items)} món." if fresh else f"{text} đã có trong danh sách rồi."
        if m.op == "done":
            at = _find(items, text)
            if at < 0:
                raise LocalError(f"Danh sách cần mua không có {text}.")
            gone = items.pop(at)
            return f"Đã gạch {gone}. " + (f"Còn {len(items)} món." if items else "Bạn đã mua đủ rồi.")
        if m.op == "clear":
            count = len(items)
            items.clear()
            return f"Đã xóa {count} món trong danh sách cần mua." if count else "Danh sách cần mua đang trống."
        return "Cần mua:\n" + _listed(items) if items else "Danh sách cần mua đang trống. Nói \"thêm sữa vào danh sách mua\" để ghi nhé."
    return _change(ctx, "Danh sách cần mua", edit)


@action("168")
def todo(m: Match, ctx: Context) -> Reply:
    show: Dict[str, Any] = {}

    def edit(book: Dict[str, Any]) -> str:
        items = book["todo"] = [t for t in book["todo"] if not t.get("done") or t.get("day") == _today()]  # việc xong hôm trước thì cất đi
        open_ = [t for t in items if not t.get("done")]
        if m.op == "add":
            if len(items) >= MAX_LIST:
                raise LocalError(f"Đã có {MAX_LIST} việc, bạn làm bớt nhé.")
            items.append({"text": m.args["text"], "day": _today(), "done": False})
            return f"Đã ghi việc hôm nay: {m.args['text']}. Còn {len(open_) + 1} việc chưa xong."
        if m.op == "done":
            if not open_:
                raise LocalError("Không còn việc nào chưa xong.")
            open_[0].update(done=True, day=_today())
            show.update(what="sfx", name="done")
            return f"Đã xong: {open_[0]['text']}. " + (f"Tiếp theo: {open_[1]['text']}." if len(open_) > 1 else "Hôm nay bạn làm hết việc rồi.")
        if not items:
            return "Hôm nay chưa ghi việc nào. Nói \"việc hôm nay là gọi cho kho\" để ghi nhé."
        finished = [t["text"] for t in items if t.get("done")]
        return ("Việc hôm nay:\n" + _listed([t["text"] for t in open_]) if open_ else "Đã làm hết việc hôm nay.") + (f"\nĐã xong: {', '.join(finished)}." if finished else "")
    return Reply(_change(ctx, "Việc hôm nay", edit), show=show)


# ---------- tệp trong Tài liệu/GlassAgent ----------
def _append(ctx: Context, label: str, path: Path, text: str, start: str = "") -> None:
    """Ghi thêm vào cuối tệp. Hoàn tác được nếu từ đó tệp chưa bị sửa."""
    with _lock:
        fresh = not path.exists()
        before = 0 if fresh else path.stat().st_size
        with path.open("ab") as out:
            out.write(((start if fresh else "") + text).encode("utf-8"))
        after = path.stat().st_size

    def back() -> None:
        if path.stat().st_size != after:
            raise LocalError(f"\"{path.name}\" đã được ghi thêm nên mình không tự xóa dòng đó.")
        if fresh:
            path.unlink()
        else:
            with path.open("r+b") as out:
                out.truncate(before)
    ctx.on_undo(label, back)


def vnd(amount: float) -> str:
    return f"{calc.pretty(round(amount))}đ"


def _row(cells: List[str]) -> str:
    out = io.StringIO()
    csv.writer(out).writerow(cells)
    return out.getvalue()


def _spent(path: Path, prefix: str) -> int:
    """Tổng tiền các dòng có ngày bắt đầu bằng `prefix` (2026-12 hoặc 2026-12-23)."""
    try:
        with path.open(encoding="utf-8-sig", newline="") as data:
            return sum(int(row[3]) for row in csv.reader(data) if len(row) >= 4 and row[0].startswith(prefix) and row[3].isdigit())
    except FileNotFoundError:
        return 0


@action("162")
def expense(m: Match, ctx: Context) -> str:
    path, now = files.home() / "Chi tiêu.csv", _now()
    day, month = _spent(path, now.strftime("%Y-%m-%d")), _spent(path, now.strftime("%Y-%m-"))
    if m.op != "add":
        total, when = (day, "Hôm nay") if m.op == "day" else (month, "Tháng này")
        return f"{when} bạn đã chi {vnd(total)}. Sổ chi tiêu ở {path}" if total else f"{when} chưa ghi khoản chi nào."
    what, amount = m.args["text"].lstrip("=+-@ ")[:200] or "Chi tiêu", int(m.args["vnd"])  # Excel hiểu dòng bắt đầu bằng "=" là công thức
    try:
        _append(ctx, "Ghi chi tiêu", path, _row([now.strftime("%Y-%m-%d"), now.strftime("%H:%M"), what, str(amount)]), "\ufeff" + _row(HEADER))
    except PermissionError as exc:
        raise LocalError("Sổ chi tiêu đang mở trong Excel nên chưa ghi được. Bạn đóng tệp đó rồi ra lệnh lại nhé.") from exc
    return f"Đã ghi {what}: {vnd(amount)}. Hôm nay đã chi {vnd(day + amount)}, cả tháng {vnd(month + amount)}."


@action("165")
def draft(m: Match, ctx: Context) -> str:
    path = files.home() / "Hộp nháp.md"
    if m.op == "add":
        _append(ctx, "Ghi vào hộp nháp", path, f"- {_now():%d/%m/%Y %H:%M}: {m.args['text']}\n", "# Hộp nháp\n\n")
        return f"Đã ghi vào Hộp nháp: {m.args['text']}"
    try:
        lines = [line[2:] for line in path.read_text(encoding="utf-8").splitlines() if line.startswith("- ")]
    except FileNotFoundError:
        lines = []
    if not lines:
        return "Hộp nháp đang trống. Nói \"ghi nháp\" rồi tới ý của bạn nhé."
    return f"{min(10, len(lines))} ý mới nhất trong Hộp nháp:\n" + "\n".join(reversed(lines[-10:])) + f"\nTệp đầy đủ ở {path}"


# ---------- thở, tập, tập trung ----------
@action("163")
def breathe(_m: Match, _ctx: Context) -> Reply:
    return Reply("Mình thở cùng nhau một phút nhé: hít vào 4 giây, giữ 7 giây, thở ra 8 giây.", show={"what": "breathe"})


@action("164")
def workout(m: Match, _ctx: Context) -> Reply:
    if m.op == "off":
        return Reply("Đã dừng bài tập.", show={"what": "workout", "off": True})
    work, rest, rounds = int(m.args["work"]), int(m.args["rest"]), int(float(m.args["n"]))
    if not (5 <= work <= 600 and 5 <= rest <= 600 and 1 <= rounds <= 50):
        raise LocalError("Mỗi lượt tập hoặc nghỉ từ 5 đến 600 giây, tối đa 50 hiệp nhé.")
    total = (work + rest) * rounds - rest
    return Reply(f"Bắt đầu {rounds} hiệp, mỗi hiệp {work} giây tập và {rest} giây nghỉ, hết khoảng {clock.spoken_length(total)}.",
                 show={"what": "workout", "work": work, "rest": rest, "rounds": rounds})


@action("166")
def focused(_m: Match, ctx: Context) -> str:
    seconds = ctx.timers.focus_seconds()
    if seconds < 60:
        return "Hôm nay bạn chưa có phiên tập trung nào. Nói \"tập trung 25 phút\" để bắt đầu nhé."
    return f"Hôm nay bạn đã tập trung {clock.spoken_length(seconds // 60 * 60)}."


# ---------- tính ----------
@action("169")
def bill(m: Match, _ctx: Context) -> str:
    total, n = int(m.args["vnd"]), float(m.args["n"])
    if m.op == "split":
        if n < 2 or n != int(n):
            raise LocalError("Cần ít nhất hai người để chia.")
        each, left = divmod(total, int(n))
        up = f" Làm tròn thì mỗi người {vnd(-(-total // int(n) // 1000) * 1000)}." if left or each % 1000 else ""
        return f"{vnd(total)} chia {int(n)} người, mỗi người {vnd(total / n)}.{up}"
    part = total * n / 100
    if m.op == "less":
        return f"{vnd(total)} giảm {calc.pretty(n)}% còn {vnd(total - part)}, bớt được {vnd(part)}."
    return f"{vnd(total)} thêm {calc.pretty(n)}% là {vnd(total + part)}, phần thêm {vnd(part)}."


@action("170")
def workdays(_m: Match, _ctx: Context) -> str:
    today = _now().date()
    last = calendar.monthrange(today.year, today.month)[1]
    count = sum(dt.date(today.year, today.month, d).weekday() < 5 for d in range(today.day, last + 1))
    also = ", tính cả hôm nay" if today.weekday() < 5 else ""
    return f"Tháng {today.month} còn {count} ngày làm việc{also}. Mình tính từ thứ Hai đến thứ Sáu, chưa trừ ngày lễ."
