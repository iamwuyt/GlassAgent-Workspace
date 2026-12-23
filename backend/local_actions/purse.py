"""Nhóm 34 và 35: thu chi, ngân sách, tỷ giá đã lưu và mua sắm. Sổ nằm trong Tài liệu/GlassAgent."""
from __future__ import annotations

import csv
import datetime as dt
import re
import shutil
from collections import Counter
from pathlib import Path
from typing import Any, Dict, List
from urllib.parse import quote

from . import calc, clock, clocks, files, sums, windows
from .calc import fold
from .common import keep, kept, note_path
from .daily import HEADER, _append, _change, _find, _row, _spent, read_book, vnd
from .images import _one_image
from .registry import Context, LocalError, action
from .router import RULES, Match

BILLS = {"điện": "tiền điện", "nước": "tiền nước", "internet": "tiền Internet", "mạng": "tiền Internet", "nhà": "tiền nhà", "điện nước": "tiền điện nước",
         "học phí": "học phí", "thẻ tín dụng": "thẻ tín dụng"}
CURRENCY = {"USD": "đô la Mỹ", "EUR": "euro", "JPY": "yên Nhật", "CNY": "nhân dân tệ", "KRW": "won Hàn", "GBP": "bảng Anh", "THB": "baht Thái", "SGD": "đô Singapore"}


def _book(kind: str) -> Path:
    return files.home() / ("Chi tiêu.csv" if kind == "out" else "Thu nhập.csv")


def _rows(path: Path, prefix: str = "") -> List[List[str]]:
    try:
        with path.open(encoding="utf-8-sig", newline="") as data:
            return [row for row in csv.reader(data) if len(row) >= 4 and row[0].startswith(prefix) and row[3].isdigit()]
    except FileNotFoundError:
        return []


def _busy(path: Path) -> LocalError:
    return LocalError(f"\"{path.name}\" đang mở trong Excel nên chưa ghi được. Bạn đóng tệp đó rồi ra lệnh lại nhé.")


@action("331")
def income(m: Match, ctx: Context) -> str:
    path, now = _book("in"), clocks._now()
    month = _spent(path, f"{now:%Y-%m-}")
    if m.op == "view":
        spent = _spent(_book("out"), f"{now:%Y-%m-}")
        return f"Tháng này bạn thu {vnd(month)}, chi {vnd(spent)}, " + (f"còn dư {vnd(month - spent)}." if month >= spent else f"chi nhiều hơn thu {vnd(spent - month)}.")
    what, amount = m.args["text"].lstrip("=+-@ ")[:200] or "Thu nhập", int(m.args["vnd"])
    try:
        _append(ctx, "Ghi khoản thu", path, _row([f"{now:%Y-%m-%d}", f"{now:%H:%M}", what, str(amount)]), "\ufeff" + _row(HEADER))
    except PermissionError as exc:
        raise _busy(path) from exc
    return f"Đã ghi khoản thu {what}: {vnd(amount)}. Tháng này đã thu {vnd(month + amount)}."


@action("333")
def by_group(_m: Match, _ctx: Context) -> str:
    totals: Counter = Counter()
    for row in _rows(_book("out"), f"{clocks._now():%Y-%m-}"):
        totals[sums.group_of(row[2], RULES["spend"])] += int(row[3])
    if not totals:
        return "Tháng này chưa ghi khoản chi nào."
    whole = sum(totals.values())
    return f"Tháng này đã chi {vnd(whole)}:\n" + "\n".join(f"{i}. {name}: {vnd(total)} ({round(total * 100 / whole)}%)" for i, (name, total) in enumerate(totals.most_common(), 1))


@action("334")
def interest(m: Match, _ctx: Context) -> str:
    rate, months = float(m.args["x"]), float(m.args["y"])
    if not (0 <= rate <= 200 and 1 <= months <= 600):
        raise LocalError("Lãi suất từ 0 đến 200% một năm, thời hạn từ 1 đến 600 tháng nhé.")
    return (sums.saving if m.op == "save" else sums.loan)(int(m.args["vnd"]), rate, months)


@action("335")
def monthly_bill(m: Match, ctx: Context) -> str:
    label = f"Đóng {BILLS[_known(m.args['text'], BILLS)]}"
    removed = ctx.timers.cancel(label=label)
    if m.op == "off":
        return f"Đã bỏ lời nhắc {label.lower()} hằng tháng." if removed else f"Hiện không có lời nhắc {label.lower()} nào."
    day = float(m.args["x"])
    if day != int(day) or not 1 <= day <= 31:
        raise LocalError("Ngày trong tháng từ 1 đến 31 nhé.")
    from .timers import monthly

    now = clocks._now()
    at = monthly(int(day), now.replace(hour=9, minute=0, second=0, microsecond=0).timestamp(), now.timestamp())
    ctx.timers.add("reminder", label, at=at, month=int(day))
    late = " Tháng thiếu ngày thì mình nhắc vào ngày cuối tháng." if day > 28 else ""
    return f"9 giờ sáng ngày {int(day)} hằng tháng mình nhắc bạn {label[0].lower()}{label[1:]}, lần tới là {clock.spoken_time(dt.datetime.fromtimestamp(at), now)}.{late}"


def _known(name: str, table: Dict[str, Any]) -> str:
    return next(k for k in table if fold(k) == fold(name))


@action("336")
def exchange(m: Match, ctx: Context) -> str:
    rates: Dict[str, Any] = dict(kept(ctx, "rates") or {})
    today = f"{clocks._now():%d/%m/%Y}"
    if m.op == "save":
        code, rate = m.args["cur"], float(m.args["x"])
        if not 0 < rate < 1e6:
            raise LocalError("Tỷ giá là số tiền Việt cho một đơn vị ngoại tệ, ví dụ: \"lưu tỷ giá USD là 26.300\".")
        rates[code] = [rate, today]
        return keep(ctx, "Lưu tỷ giá", "rates", rates, f"Đã lưu 1 {code} = {calc.pretty(rate)}đ.")
    if m.op == "view":
        if rates:
            return "Tỷ giá bạn đã lưu:\n" + "\n".join(f"{i}. 1 {code} = {calc.pretty(rate)}đ (lưu ngày {day})" for i, (code, (rate, day)) in enumerate(sorted(rates.items()), 1))
        windows.open_target("https://www.google.com/search?q=" + quote("tỷ giá ngoại tệ hôm nay"))
        return "Bạn chưa lưu tỷ giá nào nên mình mở trang tra cứu. Lưu một lần, ví dụ: \"lưu tỷ giá USD là 26.300\", lần sau mình đổi ngay không cần mạng."
    code, amount = m.args["cur"], float(m.args["x"])
    if code not in rates:
        windows.open_target("https://www.google.com/search?q=" + quote(f"{calc.plain(amount)} {code} to VND"))
        return f"Bạn chưa lưu tỷ giá {CURRENCY[code]} nên mình mở trang tra cứu. Muốn mình đổi ngay thì gõ một lần: \"lưu tỷ giá {code} là\" rồi tới con số."
    rate, day = rates[code]
    return f"{calc.pretty(amount)} {code} = {vnd(amount * rate)}, theo tỷ giá {calc.pretty(rate)}đ bạn lưu ngày {day}."


@action("337")
def weekly_budget(m: Match, ctx: Context) -> str:
    now = clocks._now()
    days = [now.date() - dt.timedelta(days=i) for i in range(now.weekday() + 1)]
    spent = sum(_spent(_book("out"), day.isoformat()) for day in days)
    if m.op == "save":
        limit = int(m.args["vnd"])
        return keep(ctx, "Đặt ngân sách tuần", "budget", limit, f"Đã đặt ngân sách mỗi tuần {vnd(limit)}. Tuần này đã chi {vnd(spent)}.")
    limit = int(kept(ctx, "budget") or 0)
    if not limit:
        raise LocalError("Bạn chưa đặt ngân sách tuần. Bạn gõ một lần, ví dụ: \"đặt ngân sách tuần 2 triệu\".")
    part = round(spent * 100 / limit)
    if spent > limit:
        return f"Tuần này đã chi {vnd(spent)}, vượt ngân sách {vnd(spent - limit)}."
    left = 7 - now.weekday()
    return f"Tuần này đã chi {vnd(spent)}, bằng {part}% ngân sách {vnd(limit)}. Còn {vnd(limit - spent)} cho {left} ngày, mỗi ngày khoảng {vnd((limit - spent) / left)}."


@action("338")
def export(_m: Match, ctx: Context) -> str:
    now = clocks._now()
    rows = [["Chi", *row[:4]] for row in _rows(_book("out"), f"{now:%Y-%m-}")] + [["Thu", *row[:4]] for row in _rows(_book("in"), f"{now:%Y-%m-}")]
    if not rows:
        return "Tháng này chưa ghi khoản thu chi nào."
    path = files.free_name(files.home() / f"Thu chi {now:%Y-%m}.csv")
    body = "".join(_row([row[1], row[2], row[0], row[3], sums.group_of(row[3], RULES["spend"]) if row[0] == "Chi" else "", row[4]]) for row in sorted(rows, key=lambda r: (r[1], r[2])))
    path.write_text("\ufeff" + _row(["Ngày", "Giờ", "Loại", "Nội dung", "Nhóm", "Số tiền"]) + body, encoding="utf-8", newline="")
    ctx.on_undo("Xuất thu chi", lambda: files.discard(path))
    return f"Đã xuất {len(rows)} khoản thu chi tháng này ra {path}"


@action("340")
def drop_last(m: Match, ctx: Context) -> str:
    last = [(rows[-1][0] + rows[-1][1], kind, rows[-1]) for kind in ([m.op] if m.op else ["out", "in"]) if (rows := _rows(_book(kind)))]
    if not last:
        return "Sổ chưa có khoản nào như vậy."
    _, kind, row = max(last, key=lambda item: (item[0], _book(item[1]).stat().st_mtime))
    path = _book(kind)
    before = path.read_bytes()
    lines = before.decode("utf-8").splitlines(keepends=True)
    at = max(i for i, line in enumerate(lines) if next(csv.reader([line]))[:4] == row[:4])
    after = "".join(lines[:at] + lines[at + 1:]).encode()
    try:
        path.write_bytes(after)
    except PermissionError as exc:
        raise _busy(path) from exc

    def back() -> None:
        if path.read_bytes() != after:
            raise LocalError(f"\"{path.name}\" đã có khoản mới nên mình không tự trả lại.")
        path.write_bytes(before)
    ctx.on_undo("Xóa khoản vừa ghi", back)
    return f"Đã xóa khoản {'chi' if kind == 'out' else 'thu'} gần nhất: {row[2]}, {vnd(int(row[3]))}."


# ---------- danh sách và mua sắm ----------
@action("343")
def packing(m: Match, ctx: Context) -> str:
    def edit(book: Dict[str, Any]) -> str:
        items = book["trip"] or [{"text": name, "done": False} for name in RULES["trip"]]
        if m.op != "view":  # chỉ xem thì không tính là một việc để hoàn tác
            book["trip"] = items
        names = [i["text"] for i in items]
        if m.op == "add":
            if _find(names, m.args["text"]) >= 0 and fold(m.args["text"]) in map(fold, names):
                return f"{m.args['text']} đã có trong danh sách rồi."
            items.append({"text": m.args["text"], "done": False})
            return f"Đã thêm {m.args['text']}. Danh sách đồ có {len(items)} món."
        if m.op == "done":
            at = _find(names, m.args["text"])
            if at < 0:
                raise LocalError(f"Danh sách đồ không có {m.args['text']}.")
            items[at]["done"] = True
            left = [i["text"] for i in items if not i["done"]]
            return f"Đã xếp {items[at]['text']}. " + (f"Còn thiếu: {', '.join(left)}." if left else "Đủ đồ rồi, chúc bạn đi vui.")
        if m.op == "reset":
            for item in items:
                item["done"] = False
            return f"Đã bỏ tích cả {len(items)} món để dùng cho chuyến sau."
        return "Đồ đi công tác:\n" + "\n".join(f"{i}. {item['text']}{' (đã xếp)' if item['done'] else ''}" for i, item in enumerate(items, 1)) + "\nNói \"đã xếp điện thoại vào vali\" để tích."
    return _change(ctx, "Danh sách đồ công tác", edit)


@action("344")
def cheaper(m: Match, _ctx: Context) -> str:
    said = sums.per_unit(int(m.args["vnd"]), float(m.args["x"]), m.args["q"], int(m.args["vndb"]), float(m.args["y"]), m.args["more"])
    if not said:
        raise LocalError("Một gói tính theo cân, một gói tính theo lít nên không so được.")
    return said


def parcel(copied: str) -> List[str]:
    """[hãng, mã] của mã vận đơn trong đoạn vừa copy. Rỗng nếu không thấy mã nào."""
    words = re.findall(r"[A-Za-z0-9][A-Za-z0-9.]*[A-Za-z0-9]", copied)
    return next(([name, word.upper()] for name, rule in RULES["carriers"] for word in words if re.fullmatch(rule, word.upper())), [])


@action("346")
def track(_m: Match, ctx: Context) -> str:
    found = parcel(ctx.clips.read())
    if not found:
        raise LocalError("Đoạn vừa copy không có mã vận đơn nào.")
    name, code = found
    windows.open_target("https://www.google.com/search?q=" + quote(f"tra cứu vận đơn {name} {code}".replace("  ", " ")))
    return f"Đã mở trang tra cứu mã {code}" + (f", có vẻ là của {name}." if name else ".")


@action("347")
def warranty(m: Match, ctx: Context) -> str:
    from .folders import clean_name

    source, name = _one_image(), clean_name(m.args["text"]) or "Hóa đơn"
    target = files.free_name(note_path("Bảo hành", f"{clocks._now():%Y-%m-%d} {name}{source.suffix.lower()}"))
    shutil.copy2(source, target)
    ctx.on_undo("Lưu hóa đơn bảo hành", lambda: files.discard(target))
    return f"Đã cất \"{source.name}\" thành {target}. Nói \"nhắc hạn bảo hành sau 30 ngày\" nếu bạn cần mình nhắc."


@action("348")
def return_date(m: Match, ctx: Context) -> str:
    days, what = float(m.args["x"]), m.args["text"]
    if days != int(days) or not 1 <= days <= 3650:
        raise LocalError("Bạn chọn từ 1 đến 3650 ngày nhé.")
    now = clocks._now()
    at = (now + dt.timedelta(days=int(days))).replace(hour=9, minute=0, second=0, microsecond=0)
    ctx.timers.add("reminder", f"Kiểm tra {what}", at=at.timestamp())
    return f"{clock.spoken_time(at, now)} mình nhắc bạn kiểm tra {what}."


@action("350")
def copy_shopping(_m: Match, ctx: Context) -> str:
    items = read_book(ctx)["buy"]
    if not items:
        return "Danh sách cần mua đang trống."
    ctx.clips.write("Cần mua:\n" + "\n".join(f"- {item}" for item in items), ctx, "Chép danh sách mua")
    return f"Đã chép {len(items)} món cần mua, sẵn sàng để dán."
