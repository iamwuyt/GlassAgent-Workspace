"""Giờ và ngày nói bằng tiếng Việt. Kotlin (LocalClock.kt) và Swift (LocalClock.swift) có bản cùng cách tính."""
from __future__ import annotations

import datetime as dt
import re
from typing import Any, Dict, List, Optional

from .calc import fold, number, plain

SECONDS = {"tieng dong ho": 3600, "tieng": 3600, "gio": 3600, "h": 3600, "phut": 60, "p": 60, "giay": 1, "s": 1}
MAX_SECONDS = 24 * 3600
WEEKDAYS = ("Thứ hai", "Thứ ba", "Thứ tư", "Thứ năm", "Thứ sáu", "Thứ bảy", "Chủ nhật")


def duration(g: Dict[str, str]) -> Optional[int]:
    """Số giây của "1 tiếng 30 phút", "2 tiếng rưỡi", "nửa tiếng"."""
    first, size = number(g.get("a", "")), SECONDS.get(fold(g.get("ua", "")))
    if first is None or not size:
        return None
    total = first * size
    if g.get("aruoi"):
        total += size / 2
    if g.get("b"):
        more = number(g["b"])
        if more is None or size == 1:
            return None
        total += more * (SECONDS[fold(g["ub"])] if g.get("ub") else size / 60)
    seconds = int(total + 0.5)
    return seconds if 1 <= seconds <= MAX_SECONDS else None


def mark(text: str) -> Optional[float]:
    """Mốc trong video, tính bằng giây: "giây 15", "1:20", "1 phút 10 giây", "2,5"."""
    text = fold(text).replace(" thu ", " ")
    if ":" in text:
        total = 0.0
        for part in text.split(":"):
            total = total * 60 + int(part)
        return total
    parts = re.findall(r"[0-9]+(?:[.,][0-9]+)?|phut|giay|p|s", text)
    if parts and not parts[0][0].isdigit():  # "phút 1 giây 20": đơn vị đứng trước số
        parts = [part for pair in zip(parts[1::2], parts[::2]) for part in pair]
    total, count = 0.0, None
    for part in [*parts, "giay"]:
        if part[0].isdigit():
            count = float(part.replace(",", "."))
        elif count is not None:
            total, count = total + count * (60 if part[0] == "p" else 1), None
    return total if parts else None


def time_of_day(g: Dict[str, str]) -> Optional[Dict[str, str]]:
    """{"time": "18:30", "day": "1", "vague": "1"}: day là số ngày kể từ hôm nay, vague là chưa rõ sáng hay chiều."""
    hour = number(g.get("h", ""))
    minute = 30.0 if g.get("ruoi") else number(g["m"]) if g.get("m") else 0.0
    if hour is None or minute is None or hour != int(hour) or minute != int(minute) or hour > 24 or minute > 59:
        return None
    h, m = int(hour), int(minute)
    part = fold(g.get("buoi") or g.get("buoia") or "").replace("buoi ", "")
    day_word = fold(g.get("ngay") or g.get("ngaya") or g.get("ngayb") or "")
    day = {"": None, "hom nay": 0, "nay": 0, "mai": 1, "ngay mai": 1}.get(day_word, 2)
    if part == "sang" and h == 12:
        h = 0
    elif part == "trua" and h <= 2 or part in ("chieu", "toi") and h < 12 or part in ("dem", "khuya") and 6 <= h < 12:
        h += 12
        if h == 24:
            h = 0
    elif part in ("toi", "dem", "khuya") and h == 12:
        h = 24
    if g.get("kem"):
        less = number(g["kem"])
        if less is None or not 1 <= less <= 59 or m:
            return None
        h, m = h - 1, 60 - int(less)
        if h < 0:
            h = 23
    if h == 24:  # "12 giờ đêm nay" là 0 giờ của ngày hôm sau
        h, day = 0, None if day is None else day + 1
    out = {"time": f"{h:02d}:{m:02d}"}
    if day is not None:
        out["day"] = str(day)
    if not part and 1 <= h <= 11:
        out["vague"] = "1"
    return out


def when(args: Dict[str, Any], now: dt.datetime, *, guess: bool = False) -> dt.datetime:
    """Thời điểm gần nhất đúng với giờ đã nói. `guess`: "3 giờ" chưa rõ sáng hay chiều thì lấy lần tới gần nhất."""
    hour, minute = (int(x) for x in str(args["time"]).split(":"))
    at = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
    if "day" in args:
        at += dt.timedelta(days=int(args["day"]))
        if at <= now and args.get("vague"):
            at += dt.timedelta(hours=12)
        return at if at > now else at + dt.timedelta(days=1)
    if at <= now and guess and args.get("vague") and at + dt.timedelta(hours=12) > now:
        return at + dt.timedelta(hours=12)
    return at if at > now else at + dt.timedelta(days=1)


def target_day(name: str, today: dt.date, tet: List[str]) -> Optional[dt.date]:
    """Ngày sắp tới của "tet", "25/12" hoặc "2/9/2027"."""
    if name == "tet":
        return next((d for d in map(dt.date.fromisoformat, tet) if d >= today), None)
    parts = [int(x) for x in name.split("/")]
    try:
        if len(parts) == 3:
            return dt.date(parts[2], parts[1], parts[0])
        day = dt.date(today.year, parts[1], parts[0])
        return day if day >= today else dt.date(today.year + 1, parts[1], parts[0])
    except ValueError:
        return None


def spoken_length(seconds: int) -> str:
    """1500 thành "25 phút", 5400 thành "1 giờ 30 phút"."""
    parts = []
    for size, name in ((3600, "giờ"), (60, "phút"), (1, "giây")):
        n, seconds = divmod(seconds, size)
        if n:
            parts.append(f"{plain(n)} {name}")
    return " ".join(parts) or "0 giây"


def spoken_time(at: dt.datetime, now: dt.datetime) -> str:
    """"06:30 ngày mai"."""
    days = (at.date() - now.date()).days
    day = {0: "hôm nay", 1: "ngày mai"}.get(days, f"{WEEKDAYS[at.weekday()].lower()} {at.day}/{at.month}")
    return f"{at:%H:%M} {day}"
