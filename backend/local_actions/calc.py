"""Đọc số tiếng Việt, tính biểu thức và đổi đơn vị. Kotlin (LocalMath.kt) và Swift (LocalMath.swift) có bản cùng cách tính."""
from __future__ import annotations

import re
import unicodedata
from typing import Dict, List, Optional, Tuple

DIGITS = {
    "khong": 0, "mot": 1, "hai": 2, "ba": 3, "bon": 4, "tu": 4, "nam": 5, "lam": 5, "nham": 5,
    "sau": 6, "bay": 7, "tam": 8, "chin": 9,
}
MAX_VALUE = 1e15


def fold(text: str) -> str:
    """Chữ thường, bỏ dấu."""
    plain = unicodedata.normalize("NFD", text.lower().replace("đ", "d"))
    return "".join(c for c in plain if not unicodedata.combining(c))


def number(text: str) -> Optional[float]:
    """"25", "1,5", "hai mươi lăm", "nửa" thành số. Số viết bằng chữ chỉ tới hàng trăm."""
    text = fold(text).strip()
    if not text:
        return None
    if text[0].isdigit():
        return float(text.replace(",", "."))
    if text == "nua":
        return 0.5
    total, last = 0, None
    for word in text.split(" "):
        if word in DIGITS:
            last = DIGITS[word] if last is None else last * 10 + DIGITS[word]
        elif word == "muoi":  # "mười" và "mươi"
            total, last = total + (10 if last is None else last * 10), None
        elif word == "tram":
            total, last = total + (last or 1) * 100, None
        elif word not in ("linh", "le"):
            return None
    return float(total + (last or 0))


def plain(value: float) -> str:
    """Số gọn cho máy đọc: 50, 1.5."""
    text = f"{value:.6f}".rstrip("0").rstrip(".")
    return "0" if text in ("-0", "") else text


def pretty(value: float) -> str:
    """Số kiểu Việt Nam cho người đọc: 1.437,5."""
    whole, _, part = plain(value).partition(".")
    sign, whole = ("-", whole[1:]) if whole.startswith("-") else ("", whole)
    return sign + re.sub(r"(?<=[0-9])(?=(?:[0-9]{3})+$)", ".", whole) + ("," + part if part else "")


def written(text: str) -> Optional[float]:
    """Số viết bằng chữ số, hiểu cả 1.250.000, 1.250,5 và 1250.5."""
    if re.fullmatch(r"[1-9][0-9]{0,2}(?:\.[0-9]{3})+(?:,[0-9]+)?", text):
        text = text.replace(".", "").replace(",", ".")
    elif re.fullmatch(r"[1-9][0-9]{0,2}(?:,[0-9]{3})+(?:\.[0-9]+)?", text):
        text = text.replace(",", "")
    elif re.fullmatch(r"[0-9]+[.,][0-9]+", text):
        text = text.replace(",", ".")
    elif not re.fullmatch(r"[0-9]+", text):
        return None
    return float(text)


MONEY = re.compile(r"([0-9][0-9.,]*) ?(nghin|ngan|trieu|tr|ty|ti|k|cu)?(?: ?([0-9]{1,3}))?(?: ?(?:dong|d|vnd))?")


def money(text: str) -> Optional[int]:
    """Số tiền: "35k", "1 triệu 2", "2tr500", "85.000đ"."""
    m = MONEY.fullmatch(fold(text).strip())
    amount = written(m[1].rstrip(".,")) if m else None
    if not m or amount is None or m[3] and not m[2]:
        return None
    scale = {None: 1, "nghin": 1e3, "ngan": 1e3, "k": 1e3, "ty": 1e9, "ti": 1e9}.get(m[2], 1e6)
    total = amount * scale + (int(m[3]) * scale / 10 ** len(m[3]) if m[3] else 0)
    return round(total) if 1 <= total <= MAX_VALUE else None


WORDS = (
    ("phan tram", "%"), ("cong", "+"), ("tru", "-"), ("nhan", "*"), ("chia", "/"), ("mu", "^"), ("cua", "*"),
    ("trieu", "M"), ("nghin", "N"), ("ngan", "N"), ("ty", "T"), ("ti", "T"), ("k", "N"), ("x", "*"), ("×", "*"), ("÷", "/"), (":", "/"),
)
SCALE = {"M": 1e6, "N": 1e3, "T": 1e9}


def _tokens(text: str) -> Optional[List[str]]:
    text = fold(text)
    for word, sign in WORDS:
        text = text.replace(word, f" {sign} ")
    tokens = re.findall(r"[0-9][0-9.,]*|[-+*/^()%MNT]|[^ ]", text)
    return tokens if all(re.fullmatch(r"[0-9][0-9.,]*|[-+*/^()%MNT]", t) for t in tokens) else None


class _Parser:
    """Cộng trừ nhân chia, lũy thừa, ngoặc và phần trăm (200 + 10% là 220). Chỉ là số học, không chạy mã."""

    def __init__(self, tokens: List[str]) -> None:
        self.tokens, self.at, self.operators, self.depth = tokens, 0, 0, 0

    def peek(self) -> str:
        return self.tokens[self.at] if self.at < len(self.tokens) else ""

    def take(self) -> str:
        token = self.peek()
        self.at += 1
        return token

    def sum(self) -> Tuple[float, bool]:
        value, percent = self.product()
        while self.peek() in ("+", "-"):
            sign = 1 if self.take() == "+" else -1
            self.operators += 1
            right, is_percent = self.product()
            value = value + sign * (value * right if is_percent else right)
            percent = False
        return value, percent

    def product(self) -> Tuple[float, bool]:
        value, percent = self.power()
        while self.peek() in ("*", "/"):
            divide = self.take() == "/"
            self.operators += 1
            right, _ = self.power()
            value, percent = (value / right if divide else value * right), False
        return value, percent

    def power(self) -> Tuple[float, bool]:
        if self.peek() == "-":
            self.take()
            value, percent = self.power()
            return -value, percent
        value, percent = self.atom()
        if self.peek() == "^":
            self.take()
            self.operators += 1
            value, percent = value ** self.power()[0], False
        return value, percent

    def atom(self) -> Tuple[float, bool]:
        if self.peek() == "(":
            self.depth += 1
            if self.depth > 20:
                raise ValueError
            self.take()
            value, _ = self.sum()
            if self.take() != ")":
                raise ValueError
        else:
            value = written(self.take())
            if value is None:
                raise ValueError
        while self.peek() in SCALE:
            value *= SCALE[self.take()]
        percent = False
        if self.peek() == "%":
            self.take()
            self.operators += 1
            value, percent = value / 100, True
        return value, percent


def calculate(text: str) -> Optional[str]:
    """Kết quả đã viết kiểu Việt Nam, hoặc None nếu đây không phải một phép tính trọn vẹn."""
    tokens = _tokens(text)
    if not tokens:
        return None
    parser = _Parser(tokens)
    try:
        value, _ = parser.sum()
    except (ValueError, ZeroDivisionError, OverflowError):
        return None
    if parser.at != len(tokens) or not parser.operators or isinstance(value, complex) or not abs(value) < MAX_VALUE:
        return None
    return pretty(value)


def looks_like_date(text: str) -> bool:
    """"25/12", "2-9", "24/7" và số điện thoại có gạch không phải phép tính, trừ khi người dùng nói rõ là tính."""
    return bool(re.fullmatch(r"[0-9]+(?:[-/:][0-9]+)+|[0-9.,]+%|[-+][0-9 ]+", text.strip()))


def unit(name: str, units: Dict[str, Dict[str, float]], names: Dict[str, str]) -> Optional[Tuple[str, str]]:
    """Tên đơn vị nói hoặc viết thành (loại, ký hiệu)."""
    low = name.strip().lower()
    for candidate in (low, fold(low)):
        symbol = names.get(candidate) or next((full for spoken, full in names.items() if fold(spoken) == candidate), candidate)
        for kind, table in units.items():
            for known in table:
                if known.lower() == symbol.lower() or fold(known) == fold(symbol):
                    return kind, known
    return None


def convert(value: float, source: str, target: str, units: Dict[str, Dict[str, float]], names: Dict[str, str]) -> Optional[str]:
    """"5 km" sang "m" thành "5 km = 5.000 m"."""
    a, b = unit(source, units, names), unit(target, units, names)
    if not a or not b or a[0] != b[0] or a[1] == b[1]:
        return None
    if a[0] == "temp":
        kelvin = {"°C": value + 273.15, "°F": (value - 32) * 5 / 9 + 273.15, "K": value}[a[1]]
        out = {"°C": kelvin - 273.15, "°F": (kelvin - 273.15) * 9 / 5 + 32, "K": kelvin}[b[1]]
    else:
        out = value * units[a[0]][a[1]] / units[b[0]][b[1]]
    if not abs(out) < MAX_VALUE:
        return None
    # Kết quả rất nhỏ thì giữ 6 chữ số lẻ, còn lại 4 chữ số là đủ đọc.
    return f"{pretty(value)} {a[1]} = {pretty(round(out, 4) if abs(out) >= 0.01 else out)} {b[1]}"
