"""Nhóm 5: hẹn giờ, báo thức, nhắc việc, xem giờ và đếm ngày."""
from __future__ import annotations

import datetime as dt
from zoneinfo import ZoneInfo

from . import clock, windows
from .registry import Context, LocalError, action
from .router import RULES, Match

WATER, STRETCH = "Uống nước", "Đứng dậy giãn cơ"


def _now() -> dt.datetime:
    return dt.datetime.now()


@action("41")
def countdown(m: Match, ctx: Context) -> str:
    seconds, focus = int(m.args["sec"]), m.args.get("what") == "focus"
    ctx.timers.add("focus" if focus else "timer", "Phiên tập trung" if focus else "Hẹn giờ", seconds=seconds)
    length = clock.spoken_length(seconds)
    return f"Bắt đầu tập trung {length}. Hết giờ mình báo." if focus else f"Đã hẹn {length}."


@action("42")
def rest_eyes(m: Match, ctx: Context) -> str:
    seconds = int(m.args["sec"])
    ctx.timers.add("rest", "Nghỉ mắt", seconds=seconds)
    return f"Nghỉ mắt {clock.spoken_length(seconds)} nhé. Nhìn ra xa khoảng 6 mét cho mắt thư giãn."


def _habit(m: Match, ctx: Context, label: str) -> str:
    removed = ctx.timers.cancel(label=label)
    if m.op == "off":
        return f"Đã tắt lời nhắc {label.lower()}." if removed else f"Hiện không có lời nhắc {label.lower()} nào."
    seconds = int(m.args["sec"])
    ctx.timers.add("reminder", label, seconds=seconds, every=seconds if m.op == "repeat" else 0)
    length = clock.spoken_length(seconds)
    return f"Cứ {length} mình nhắc bạn {label.lower()} một lần." if m.op == "repeat" else f"{length} nữa mình nhắc bạn {label.lower()}."


@action("43")
def drink_water(m: Match, ctx: Context) -> str:
    return _habit(m, ctx, WATER)


@action("50")
def stretch(m: Match, ctx: Context) -> str:
    return _habit(m, ctx, STRETCH)


@action("44")
def alarm(m: Match, ctx: Context) -> str:
    now = _now()
    at = now + dt.timedelta(seconds=int(m.args["sec"])) if "sec" in m.args else clock.when(m.args, now)
    ctx.timers.add("alarm", "Báo thức", at=at.timestamp())
    return f"Đã đặt báo thức {clock.spoken_time(at, now)}. Máy tính cần đang bật và GlassAgent đang mở thì chuông mới kêu."


@action("45")
def stopwatch(m: Match, ctx: Context) -> str:
    if m.op == "start":
        ctx.timers.start_stopwatch()
        return "Đã bấm giờ."
    seconds = ctx.timers.stop_stopwatch()
    if seconds is None:
        raise LocalError("Đồng hồ bấm giờ chưa chạy.")
    return f"Đã dừng bấm giờ: {clock.spoken_length(int(seconds))}."


@action("46")
def cancel(m: Match, ctx: Context) -> str:
    what = m.args["what"]
    if what == "ring":
        return "Đã tắt chuông." if ctx.timers.silence() else "Không có chuông nào đang kêu."
    kinds = ("alarm",) if what == "alarm" else ("timer", "focus", "rest")
    name = "báo thức" if what == "alarm" else "bộ đếm giờ"
    # "Hủy báo thức 6 giờ" chưa nói sáng hay chiều thì khớp cả 6:00 lẫn 18:00.
    times = {m.args["time"]} if "time" in m.args else None
    if times and m.args.get("vague"):
        hour, minute = m.args["time"].split(":")
        times.add(f"{int(hour) + 12:02d}:{minute}")
    removed = ctx.timers.cancel(kinds=kinds, times=times)
    return f"Đã tắt {removed} {name}." if removed else f"Không có {name} nào" + (" vào giờ đó." if times else " đang chạy.")


@action("283")
def remind(m: Match, ctx: Context) -> str:
    now = _now()
    at = now + dt.timedelta(seconds=int(m.args["sec"])) if "sec" in m.args else clock.when(m.args, now, guess=True)
    ctx.timers.add("reminder", m.args["text"], at=at.timestamp())
    return f"{clock.spoken_time(at, now)} mình nhắc bạn: {m.args['text']}."


@action("47")
def tell_time(m: Match, _ctx: Context) -> str:
    now = _now()
    if m.op == "date":
        return f"Hôm nay là {clock.WEEKDAYS[now.weekday()]}, ngày {now.day}/{now.month}/{now.year}."
    if m.op == "zone":
        there = dt.datetime.now(ZoneInfo(m.args["zone"]))
        return f"Ở {m.args['place']} đang là {there:%H:%M}, {clock.WEEKDAYS[there.weekday()].lower()} {there.day}/{there.month}."
    return f"Bây giờ là {now:%H:%M}, {clock.WEEKDAYS[now.weekday()].lower()} {now.day}/{now.month}."


@action("48")
def days_until(m: Match, _ctx: Context) -> str:
    today = _now().date()
    day = clock.target_day(m.args["date"], today, RULES["tet"])
    if day is None:
        raise LocalError("Ngày này không có trong lịch.")
    days = (day - today).days
    name = "Tết Nguyên đán" if m.args["date"] == "tet" else f"ngày {day.day}/{day.month}/{day.year}"
    if m.args["date"] == "tet":
        name += f" ({day.day}/{day.month}/{day.year})"
    if days < 0:
        return f"Đã qua {name} được {-days} ngày."
    return f"Hôm nay chính là {name}." if not days else f"Còn {days} ngày nữa đến {name}."


@action("49")
def calendar(_m: Match, _ctx: Context) -> str:
    windows.open_target("https://calendar.google.com/calendar/r/day")
    return "Đã mở lịch hôm nay trên Google Calendar."
