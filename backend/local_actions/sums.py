"""Các phép tính trả lời thành câu, không đụng tới máy. Kotlin (LocalSums.kt) và Swift (LocalSums.swift) có bản cùng cách tính, đối chiếu bằng mục "sums" của local_phrases.json."""
from __future__ import annotations

import colorsys
import math
import re
from typing import Dict, List, Optional

from .calc import pretty

UNITS = {"kg": ("kg", 1.0), "g": ("kg", 1000.0), "gam": ("kg", 1000.0), "lít": ("lít", 1.0), "lit": ("lít", 1.0), "l": ("lít", 1.0), "ml": ("lít", 1000.0)}


def dong(amount: float) -> str:
    return f"{pretty(math.floor(amount + 0.5))}đ"


def _tenth(value: float) -> str:
    return pretty(math.floor(value * 10 + 0.5) / 10)


def margin(cost: int, sold: int) -> str:
    """Lãi, biên lợi nhuận (trên giá bán) và mức cộng thêm (trên giá vốn)."""
    gain = sold - cost
    if gain < 0:
        return f"Vốn {dong(cost)} bán {dong(sold)} là lỗ {dong(-gain)}."
    return f"Vốn {dong(cost)} bán {dong(sold)}: lãi {dong(gain)}, biên lợi nhuận {_tenth(gain * 100 / sold)}% giá bán, bằng {_tenth(gain * 100 / cost)}% giá vốn."


def price(cost: int, percent: float) -> str:
    """Giá bán để lãi `percent` phần trăm, theo cả hai cách người bán hàng hay tính."""
    on_cost = cost * (1 + percent / 100)
    said = f"Vốn {dong(cost)}: lãi {pretty(percent)}% trên giá vốn thì bán {dong(on_cost)}"
    return said + (f", biên {pretty(percent)}% trên giá bán thì bán {dong(cost / (1 - percent / 100))}." if percent < 100 else ".")


def saving(amount: int, rate: float, months: float) -> str:
    gain = amount * rate / 100 * months / 12
    return f"Gửi {dong(amount)}, lãi {pretty(rate)}% một năm trong {pretty(months)} tháng: lãi {dong(gain)}, cuối kỳ nhận {dong(amount + gain)}. Mình tính lãi trả cuối kỳ."


def loan(amount: int, rate: float, months: float) -> str:
    monthly = rate / 1200
    each = amount * monthly / (1 - (1 + monthly) ** -months) if monthly else amount / months
    return (f"Góp {dong(amount)}, lãi {pretty(rate)}% một năm trong {pretty(months)} tháng: mỗi tháng trả {dong(each)}, "
            f"tổng tiền lãi {dong(each * months - amount)}. Mình tính theo dư nợ giảm dần, trả đều hằng tháng, chưa gồm phí.")


def per_unit(cost: int, size: float, unit: str, cost_b: int, size_b: float, unit_b: str) -> Optional[str]:
    """So giá hai gói hàng theo kg hoặc lít. None nếu một bên cân, một bên đong."""
    (name, scale), (name_b, scale_b) = UNITS[unit], UNITS[unit_b]
    if name != name_b or not size or not size_b:
        return None
    a, b = cost * scale / size, cost_b * scale_b / size_b
    first, second = f"Gói {pretty(size)} {unit}: {dong(a)} mỗi {name}", f"Gói {pretty(size_b)} {unit_b}: {dong(b)} mỗi {name}"
    low, high = min(a, b), max(a, b)
    if high - low < 0.5:
        return f"{first}.\n{second}.\nHai gói có giá như nhau."
    cheap = f"{pretty(size)} {unit}" if a < b else f"{pretty(size_b)} {unit_b}"
    return f"{first}.\n{second}.\nGói {cheap} rẻ hơn {_tenth((high - low) * 100 / high)}%."


def frame(wide: int, high: int) -> str:
    """Tỷ lệ rút gọn của khung hình, kèm tỷ lệ quen thuộc gần nhất."""
    step = math.gcd(wide, high)
    exact = f"{wide // step}:{high // step}"
    known = min(((9, 16), (3, 4), (4, 5), (1, 1), (4, 3), (3, 2), (16, 10), (16, 9), (21, 9)), key=lambda r: abs(r[0] / r[1] - wide / high))
    near = f"{known[0]}:{known[1]}"
    close = abs(known[0] / known[1] / (wide / high) - 1) < 0.03
    return f"{wide} x {high} có tỷ lệ {exact}" + (f", gần với {near}." if exact != near and close and step < min(wide, high) else ".")


def side(ratio_wide: int, ratio_high: int, edge: int, want: str) -> str:
    """Cạnh còn lại của khung có tỷ lệ cho trước."""
    wide, high = (edge, edge * ratio_high / ratio_wide) if want == "high" else (edge * ratio_wide / ratio_high, edge)
    return f"Khung {ratio_wide}:{ratio_high} {'rộng' if want == 'high' else 'cao'} {edge}px thì {'cao' if want == 'high' else 'rộng'} {math.floor((high if want == 'high' else wide) + 0.5)}px."


def color(red: int, green: int, blue: int) -> List[str]:
    """[HEX, RGB, HSL] của một màu."""
    hue, light, full = colorsys.rgb_to_hls(red / 255, green / 255, blue / 255)
    whole = [math.floor(v + 0.5) for v in (hue * 360, full * 100, light * 100)]
    return [f"#{red:02X}{green:02X}{blue:02X}", f"rgb({red}, {green}, {blue})", f"hsl({whole[0] % 360}, {whole[1]}%, {whole[2]}%)"]


def read_color(text: str) -> Optional[List[int]]:
    """Màu viết dạng #1A73E8, 1A73E8, #FFF hoặc rgb(26, 115, 232)."""
    text = text.strip()
    m = re.fullmatch(r"#?([0-9A-Fa-f]{6}|[0-9A-Fa-f]{3})", text)
    if m:
        code = m[1] if len(m[1]) == 6 else "".join(c * 2 for c in m[1])
        return [int(code[i:i + 2], 16) for i in (0, 2, 4)]
    m = re.fullmatch(r"(?:rgba?\()?\s*([0-9]{1,3})[ ,]+([0-9]{1,3})[ ,]+([0-9]{1,3})(?:[ ,/]+[0-9.]+%?)?\s*\)?", text)
    found = [int(v) for v in m.groups()] if m else []
    return found if found and max(found) <= 255 else None


def column(found: List[float]) -> str:
    """Tổng, trung bình, nhỏ nhất và lớn nhất của các số vừa copy."""
    total = sum(found)
    return (f"{len(found)} số, tổng {pretty(round(total, 4))}, trung bình {pretty(round(total / len(found), 2))}, "
            f"nhỏ nhất {pretty(min(found))}, lớn nhất {pretty(max(found))}.")


def group_of(what: str, groups: Dict[str, List[str]]) -> str:
    """Nhóm chi tiêu của một khoản, dò theo từ khóa dài nhất nằm trọn trong tên khoản."""
    low = " " + re.sub(r"[^\w]+", " ", what.lower()).strip() + " "
    hits = [(len(word), -order, name) for order, (name, words) in enumerate(groups.items()) for word in words if f" {word} " in low]
    return max(hits)[2] if hits else "Khác"
