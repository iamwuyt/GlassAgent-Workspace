"""Nhóm 36, 37 và 45: đi lại, sức khỏe, thói quen và vài thứ cho lúc nghỉ. Sổ sách nằm trong sổ tay của máy này."""
from __future__ import annotations

import datetime as dt
import random
from typing import Any, Dict, List

from . import clock, clocks, sums
from .calc import fold, pretty
from .common import keep, kept
from .daily import _change, _find, _listed, _today
from .registry import Context, LocalError, Reply, action
from .router import RULES, Match

MOVE_SEC = 15
MAX_NIGHTS, MAX_HABITS, MAX_DAYS = 60, 30, 400
BEATS = (30, 250)
DAY = 86400


@action("355")
def arrival(m: Match, _ctx: Context) -> str:
    km, speed = float(m.args["x"]), float(m.args["y"])
    if not km or not speed:
        raise LocalError("Quãng đường và tốc độ phải lớn hơn 0.")
    minutes, now = sums.travel(km, speed), clocks._now()
    if minutes > 7 * 1440:
        raise LocalError("Quãng đường này đi mất hơn một tuần, bạn xem lại hai con số giúp mình nhé.")
    return (f"{pretty(km)} km với tốc độ {pretty(speed)} km/h hết khoảng {clock.spoken_length(minutes * 60)}. "
            f"Đi bây giờ thì tới lúc {clock.spoken_time(now + dt.timedelta(minutes=minutes), now)}.")


@action("358")
def set_off(m: Match, ctx: Context) -> str:
    now, early = clocks._now(), int(m.args["sec"])
    due = clock.when(m.args, now, guess=True)
    at = due - dt.timedelta(seconds=early)
    if at <= now:
        raise LocalError(f"Cuộc hẹn lúc {clock.spoken_time(due, now)}, trước đó {clock.spoken_length(early)} thì đã tới giờ rồi, bạn đi luôn nhé.")
    ctx.timers.add("reminder", f"Xuất phát cho kịp giờ hẹn {due:%H:%M}", at=at.timestamp())
    return f"{clock.spoken_time(at, now)} mình nhắc bạn xuất phát, kịp giờ hẹn {due:%H:%M}."


# ---------- sức khỏe ----------
@action("361")
def stretch(_m: Match, _ctx: Context) -> Reply:
    moves = RULES["stretch"]
    return Reply(f"Bắt đầu giãn cổ và vai, {len(moves)} động tác, mỗi động tác {MOVE_SEC} giây. Bạn làm chậm, thấy đau thì dừng.",
                 show={"what": "stretch", "moves": moves, "sec": MOVE_SEC})


@action("362")
def medicine(m: Match, ctx: Context) -> str:
    label = f"Uống {m.args['text']}"
    removed = ctx.timers.cancel(label=label)
    if m.op == "off":
        return f"Đã tắt lời nhắc {label.lower()}." if removed else f"Hiện không có lời nhắc {label.lower()} nào."
    now = clocks._now()
    at = clock.when(m.args, now)
    ctx.timers.add("reminder", label, at=at.timestamp(), every=DAY)
    return f"Mỗi ngày lúc {at:%H:%M} mình nhắc bạn {label.lower()}, bắt đầu từ {clock.spoken_time(at, now)}."


@action("363")
def sleep_log(m: Match, ctx: Context) -> str:
    nights: Dict[str, int] = dict(kept(ctx, "sleep") or {})
    if m.op == "add":
        seconds = int(m.args["sec"])
        if not 600 <= seconds <= 20 * 3600:
            raise LocalError("Một đêm ngủ từ 10 phút tới 20 tiếng, bạn xem lại con số giúp mình nhé.")
        nights[_today()] = seconds
        nights = dict(sorted(nights.items())[-MAX_NIGHTS:])
        less = " Người lớn nên ngủ từ 7 tiếng." if seconds < 7 * 3600 else ""
        return keep(ctx, "Ghi giấc ngủ", "sleep", nights, f"Đã ghi đêm qua ngủ {clock.spoken_length(seconds)}.{less}")
    week = sorted(nights.items())[-7:]
    if not week:
        raise LocalError("Bạn chưa ghi đêm nào. Ví dụ: \"tối qua ngủ 7 tiếng\".")
    days = [(dt.date.fromisoformat(day), seconds) for day, seconds in week]
    lines = [f"{day.day}/{day.month}: {clock.spoken_length(seconds)}" for day, seconds in days]
    average = sum(s for _, s in days) // len(days) // 60 * 60
    return f"{len(days)} đêm gần nhất, trung bình {clock.spoken_length(average)}:\n" + "\n".join(lines)


@action("364")
def body(m: Match, _ctx: Context) -> str:
    kilos = float(m.args["y"])
    if not 10 <= kilos <= 400:
        raise LocalError("Cân nặng cần từ 10 đến 400 kg.")
    if m.op == "water":
        return sums.water_need(kilos)
    tall = float(m.args["x"])
    if "z" in m.args:  # "1m65" hoặc "1m7"
        tall += float(m.args["z"]) / (100 if len(m.args["z"]) == 2 else 10)
    meters = round(tall / 100 if tall >= 3 else tall, 3)
    if not 0.5 <= meters <= 2.5:
        raise LocalError("Chiều cao cần từ 50 cm đến 2,5 m.")
    return sums.bmi(meters, kilos)


@action("367")
def cycles(m: Match, _ctx: Context) -> str:
    now = clocks._now()
    if m.op == "now":
        return f"Đi ngủ bây giờ thì nên dậy lúc {sums.cycles(now.hour * 60 + now.minute, False)}. Mình tính 15 phút để chìm vào giấc ngủ."
    hour, minute = map(int, m.args["time"].split(":"))
    return f"Muốn dậy lúc {hour:02d}:{minute:02d}, bạn nên đi ngủ lúc {sums.cycles(hour * 60 + minute, True)}. Mình tính 15 phút để chìm vào giấc ngủ."


@action("369")
def metronome(m: Match, _ctx: Context) -> Reply:
    if m.op == "off":
        return Reply("Đã tắt máy đếm nhịp.", show={"what": "beat"})
    pace = int(m.args["x"])
    if not BEATS[0] <= pace <= BEATS[1]:
        raise LocalError(f"Máy đếm nhịp chạy từ {BEATS[0]} đến {BEATS[1]} nhịp một phút.")
    return Reply(f"Đang đếm {pace} nhịp một phút. Nói \"tắt máy đếm nhịp\" để dừng.", show={"what": "beat", "bpm": pace})


@action("370")
def habit(m: Match, ctx: Context) -> str:
    book: Dict[str, List[str]] = {k: list(v) for k, v in (kept(ctx, "habits") or {}).items()}
    names, today = list(book), _today()
    if m.op == "view":
        if not book:
            raise LocalError("Bạn chưa có thói quen nào. Mỗi ngày nói một lần, ví dụ: \"điểm danh thói quen đọc sách\".")
        return "Chuỗi ngày của bạn:\n" + _listed([f"{name}: {sums.streak(days, today)} ngày liền" + ("" if today in days else ", hôm nay chưa điểm danh")
                                                 for name, days in book.items()])
    wanted = m.args["text"].strip()[:60]
    name = next((n for n in names if fold(n) == fold(wanted)), wanted)
    if m.op == "off":
        if name not in book:
            raise LocalError(f"Không có thói quen \"{wanted}\".")
        del book[name]
        return keep(ctx, "Xóa thói quen", "habits", book, f"Đã xóa thói quen \"{name}\".")
    if name not in book and len(book) >= MAX_HABITS:
        raise LocalError(f"Đã có {MAX_HABITS} thói quen, bạn xóa bớt rồi thêm tiếp nhé.")
    days = book.setdefault(name, [])
    if today in days:
        return f"Hôm nay bạn đã điểm danh \"{name}\" rồi, chuỗi đang là {sums.streak(days, today)} ngày."
    book[name] = [*days, today][-MAX_DAYS:]
    count = sums.streak(book[name], today)
    return keep(ctx, "Điểm danh thói quen", "habits", book, f"Đã điểm danh \"{name}\", " + (f"{count} ngày liền." if count > 1 else "ngày đầu tiên của chuỗi."))


# ---------- học hành, nghỉ ngơi ----------
@action("377")
def exam(m: Match, ctx: Context) -> str:
    today = clocks._now().date()
    book: Dict[str, str] = dict(kept(ctx, "exam") or {})
    if m.op == "save":
        day = clock.target_day(m.args["date"], today, RULES["tet"])
        if day is None:
            raise LocalError("Ngày này không có trong lịch.")
        name = m.args["text"].lower()
        book[name] = day.isoformat()
        left = (day - today).days
        if left < 0:
            raise LocalError(f"Ngày {day.day}/{day.month}/{day.year} đã qua rồi.")
        return keep(ctx, f"Lưu {name}", "exam", book, f"Đã lưu {name} {day.day}/{day.month}/{day.year}, " + (f"còn {left} ngày nữa." if left else "chính là hôm nay."))
    ahead = sorted((dt.date.fromisoformat(day), name) for name, day in book.items() if dt.date.fromisoformat(day) >= today)
    if not ahead:
        raise LocalError("Bạn chưa lưu ngày nào sắp tới. Ví dụ: \"ngày thi là 15/6\" hoặc \"hạn nộp bài là 20/1\".")

    def line(day: dt.date, name: str) -> str:
        left = (day - today).days
        return f"{name} {day.day}/{day.month}: " + (f"còn {left} ngày" if left else "hôm nay")
    lines = [line(day, name) for day, name in ahead]
    return f"{lines[0][0].upper()}{lines[0][1:]}." if len(lines) == 1 else "\n".join(f"{x[0].upper()}{x[1:]}" for x in lines)


@action("444")
def chance(m: Match, _ctx: Context) -> str:
    if m.op == "dice":
        return f"Xúc xắc ra mặt {random.randint(1, 6)}."
    if m.op == "coin":
        return f"Đồng xu ra mặt {random.choice(('sấp', 'ngửa'))}."
    low, high = sorted((int(m.args.get("x", 1)), int(m.args.get("y", 100))))
    return f"Số ngẫu nhiên từ {pretty(low)} đến {pretty(high)}: {pretty(random.randint(low, high))}"


@action("445")
def eat_out(m: Match, ctx: Context) -> str:
    mine: List[str] = list(kept(ctx, "lunch") or [])
    if m.op == "pick":
        return f"Hay là {random.choice(mine or RULES['lunch'])}?" + ("" if mine else " Thêm quán quen của bạn bằng câu \"thêm cơm tấm Cô Ba vào quán ăn trưa\".")
    if m.op == "view":
        if not mine:
            raise LocalError("Danh sách quán ăn trưa đang trống. Ví dụ: \"thêm cơm tấm Cô Ba vào quán ăn trưa\".")
        return "Quán ăn trưa của bạn:\n" + _listed(mine)
    name = m.args["text"].strip()[:80]
    at = _find(mine, name)

    def edit(book: Dict[str, Any]) -> str:
        if m.op == "off":
            gone = mine.pop(at)
            book["kept"]["lunch"] = mine
            return f"Đã bỏ {gone} khỏi quán ăn trưa."
        book["kept"]["lunch"] = [*mine, name][-50:]
        return f"Đã thêm {name}, giờ có {len(book['kept']['lunch'])} quán."
    if m.op == "off" and at < 0:
        raise LocalError(f"Không thấy \"{name}\" trong quán ăn trưa.")
    if m.op == "add" and fold(name) in map(fold, mine):
        return f"{name} đã có trong danh sách rồi."
    return _change(ctx, "Sửa quán ăn trưa", edit)


@action("447")
def fun_limit(m: Match, ctx: Context) -> str:
    label, seconds = "Hết giờ giải trí, cho mắt nghỉ thôi", int(m.args["sec"])
    ctx.timers.cancel(label=label)
    ctx.timers.add("reminder", label, seconds=seconds)
    return f"Bạn thoải mái {clock.spoken_length(seconds)} nhé, hết giờ mình báo."
