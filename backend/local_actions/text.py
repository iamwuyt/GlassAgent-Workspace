"""Sửa đoạn chữ vừa copy. Android (LocalText.kt) và iPhone (LocalText.swift) dùng cùng quy tắc, đối chiếu bằng local_phrases.json."""
from __future__ import annotations

import base64
import html
import json
import re
import unicodedata
from typing import Dict, List, Optional, Tuple
from urllib.parse import quote, unquote

from . import calc

URL = re.compile(r"https?://[^\s<>\"']+", re.I)
TRACKERS = {
    "fbclid", "gclid", "dclid", "gbraid", "wbraid", "msclkid", "yclid", "ttclid", "twclid", "igshid", "igsh", "mibextid", "srsltid",
    "mc_cid", "mc_eid", "_ga", "_gl", "_hsenc", "_hsmi", "ref_src", "ref_url", "vero_id", "oly_enc_id", "spm", "scm",
}
SHARE_ID = re.compile(r"https?://(?:[a-z0-9-]+\.)*(?:youtube\.com|youtu\.be|spotify\.com)/", re.I)  # nơi "si" chỉ là mã người chia sẻ


def plain(text: str) -> str:
    """Chữ thuần: bỏ ký tự vô hình mà trang web và Word hay chèn."""
    return re.sub("[\u200b\u2060\ufeff\u00ad]", "", re.sub("[\u00a0\u202f]", " ", text))


def recase(text: str, op: str) -> str:
    if op != "title":
        return text.upper() if op == "upper" else text.lower()
    out, fresh = [], True
    for c in text:
        out.append((c.upper() if fresh else c.lower()) if c.isalpha() else c)
        fresh = c.isspace() or (fresh and not c.isalnum())
    return "".join(out)


def tidy(text: str) -> str:
    """Bỏ dòng trống, gộp khoảng trắng thừa."""
    lines = (re.sub("[ \t]+", " ", line).strip() for line in re.split("\r\n|\r|\n", plain(text)))
    return "\n".join(line for line in lines if line)


def count(text: str) -> Dict[str, int]:
    text = unicodedata.normalize("NFC", text).replace("\r", "")
    return {
        "words": sum(any(c.isalnum() for c in word) for word in text.split()),
        "chars": len(text.replace("\n", "")),
        "solid": sum(not c.isspace() for c in text),
        "lines": len(text.rstrip("\n").split("\n")),
    }


def ampersand(text: str) -> str:
    """Đổi "&" thành "và", không đụng tới link."""
    def one(line: str) -> str:
        def swap(m: "re.Match[str]") -> str:
            if m[1]:
                return m[1]
            return ("" if m.start() == 0 else " ") + "và" + ("" if m.end() == len(line) else " ")
        return re.sub(r"(https?://\S+)|[ \t]*(?:&(?:amp;)?)+[ \t]*", swap, line)
    return "\n".join(one(line) for line in text.split("\n"))


def links(text: str) -> List[str]:
    return [m[0].rstrip(".,;:!?)]}") for m in URL.finditer(text)]


def only_link(text: str) -> str:
    """Link, nếu cả đoạn chỉ là một link."""
    found = links(text)
    return found[0] if len(found) == 1 and found[0] == text.strip() else ""


def clean_links(text: str) -> str:
    """Bỏ tham số theo dõi khỏi mọi link trong đoạn, giữ nguyên phần còn lại."""
    def one(m: "re.Match[str]") -> str:
        url, mark, anchor = m[0].partition("#")
        page, _, query = url.partition("?")
        keep = []
        for part in query.split("&") if query else []:
            name = part.partition("=")[0].lower()
            if not (name.startswith("utm_") or name in TRACKERS or (name == "si" and SHARE_ID.match(page))):
                keep.append(part)
        return page + ("?" + "&".join(keep) if keep else "") + mark + anchor
    return URL.sub(one, text)


def suggest(text: str) -> List[List[str]]:
    """Gợi ý cho đoạn vừa copy: [nhãn, câu lệnh], nhiều nhất bốn."""
    if not text.strip():
        return []
    chips = []
    if clean_links(text) != text:
        chips.append(["Xóa mã theo dõi", "xóa mã theo dõi khỏi link"])
    if only_link(text):
        chips += [["Mở link", "mở link vừa copy"], ["Tạo mã QR", "tạo mã qr"]]
    else:
        if ampersand(text) != text:
            chips.append(["Đổi & thành và", "đổi & thành và"])
        if tidy(text) != text.strip().replace("\r\n", "\n"):
            chips.append(["Xóa dòng trống", "xóa dòng trống"])
        chips += [["Bỏ định dạng", "bỏ định dạng"], ["Đếm từ", "đếm từ"]]
    return chips[:4]


# ---------- dòng ----------
ALPHABET = "aăâbcdđeêfghijklmnoôơpqrstuưvwxyz"
TONES = "\u0300\u0309\u0303\u0301\u0323"  # huyền, hỏi, ngã, sắc, nặng


def _order(line: str) -> Tuple[List[int], List[int]]:
    """Khóa xếp theo bảng chữ cái tiếng Việt: so chữ trước, giống nhau hết mới so dấu."""
    letters, tones = [], []
    for c in unicodedata.normalize("NFC", line.strip().lower()):
        parts = unicodedata.normalize("NFD", c)
        tone = next((TONES.index(p) + 1 for p in parts if p in TONES), 0)
        base = unicodedata.normalize("NFC", "".join(p for p in parts if p not in TONES))
        at = ALPHABET.find(base)
        letters.append(1000 + at if at >= 0 else ord(base[0]) if ord(base[0]) < 1000 else 2000 + ord(base[0]))
        tones.append(tone)
    return letters, tones


def _lines(text: str) -> List[str]:
    return re.split("\r\n|\r|\n", text)


def sort_lines(text: str, down: bool = False) -> str:
    return "\n".join(sorted((line for line in _lines(text) if line.strip()), key=_order, reverse=down))


def unique_lines(text: str) -> str:
    """Giữ lần gặp đầu tiên của mỗi dòng; dòng trống để nguyên."""
    seen, out = set(), []
    for line in _lines(text):
        key = line.strip()
        if key and key in seen:
            continue
        seen.add(key)
        out.append(line)
    return "\n".join(out)


# ---------- mã ----------
def _json(text: str, pretty_print: bool) -> str:
    """Xếp lại khoảng trắng của JSON, giữ nguyên thứ tự khóa và cách viết số. ValueError nếu không phải JSON."""
    text = text.strip().removeprefix("\ufeff")
    json.loads(text)
    out, depth = [], 0
    tokens = re.findall(r'"(?:[^"\\]|\\.)*"|[\[\]{},:]|[^\s\[\]{},:"]+', text)
    for i, token in enumerate(tokens):
        after = tokens[i + 1] if i + 1 < len(tokens) else ""
        if not pretty_print:
            out.append(token)
        elif token in "[{" and after not in ("]", "}"):
            depth += 1
            out.append(token + "\n" + "  " * depth)
        elif token in "]}" and tokens[i - 1] not in ("[", "{"):
            depth -= 1
            out.append("\n" + "  " * depth + token)
        else:
            out.append(token + {",": "\n" + "  " * depth, ":": " "}.get(token, ""))
    return "".join(out)


def pretty_json(text: str) -> str:
    return _json(text, True)


def small_json(text: str) -> str:
    return _json(text, False)


def small_css(text: str) -> str:
    """Bỏ chú thích và khoảng trắng thừa, không đụng tới chữ trong dấu nháy."""
    out = []
    for part in re.split(r"(\"(?:[^\"\\]|\\.)*\"|'(?:[^'\\]|\\.)*')", re.sub(r"/\*.*?\*/", "", text, flags=re.S)):
        if part[:1] not in ("'", '"'):
            part = re.sub(r"\s*([{};,>])\s*", r"\1", re.sub(r"\s+", " ", part))
            part = re.sub(r":\s+", ":", part).replace(";}", "}")
        out.append(part)
    return "".join(out).strip()


def to_base64(text: str) -> str:
    return base64.b64encode(text.encode()).decode()


def from_base64(text: str) -> str:
    """ValueError nếu không phải Base64 của một đoạn chữ."""
    packed = re.sub(r"\s", "", text).translate(str.maketrans("-_", "+/")).rstrip("=")
    return base64.b64decode(packed + "=" * (-len(packed) % 4), validate=True).decode("utf-8")


def to_url(text: str) -> str:
    return quote(text, safe="-_.~")


def from_url(text: str) -> str:
    return unquote(text.replace("+", " "), errors="strict")


def unix_seconds(text: str) -> Optional[float]:
    """Mốc Unix trong đoạn chữ, nhận cả giây lẫn mili giây."""
    m = re.fullmatch(r"\s*([0-9]{9,10}|[0-9]{12,13})(?:\.[0-9]+)?\s*", text)
    return None if not m else int(m[1]) / (1000 if len(m[1]) > 10 else 1)


# ---------- lọc và xếp dòng ----------
EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+")
PHONE = re.compile(r"(?<![0-9])(?:\+?84|0)(?:[ .()-]{0,2}[0-9]){9,10}(?![0-9])")
NUMBER = re.compile(r"(?<![\w.,/])(-?)([0-9][0-9.,]*)(?![0-9.,]) ?(k|tr|triệu|đ|vnđ|vnd|%)?(?![\w/])", re.I)
SCALE = {"k": 1000, "tr": 10 ** 6, "triệu": 10 ** 6}


def _once(items: List[str]) -> str:
    return "\n".join(dict.fromkeys(items))


def emails(text: str) -> str:
    return _once([m.rstrip(".-").lower() for m in EMAIL.findall(text)])


def phones(text: str) -> str:
    """Số điện thoại Việt Nam, viết lại dạng 0901234567."""
    found = [re.sub(r"[^0-9]", "", m[0]) for m in PHONE.finditer(text)]
    return _once([n for n in ("0" + d[2:] if d.startswith("84") else d for d in found) if len(n) in (10, 11)])


def all_links(text: str) -> str:
    return _once(links(text))


def no_tone(text: str) -> str:
    """Bỏ dấu tiếng Việt, giữ chữ hoa, chữ thường."""
    parts = unicodedata.normalize("NFD", text.replace("đ", "d").replace("Đ", "D"))
    return unicodedata.normalize("NFC", re.sub("[\u0300-\u036f]", "", parts))


def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", no_tone(text).lower()).strip("-")


def _full(text: str) -> List[str]:
    return [line.strip() for line in _lines(text) if line.strip()]


def one_line(text: str) -> str:
    return ", ".join(line.rstrip(",;") for line in _full(text))


def number_lines(text: str) -> str:
    """Đánh số các dòng có chữ. Dòng đã có số ở đầu thì đánh lại."""
    return "\n".join(f"{i}. {re.sub(r'^[0-9]+[.)] +', '', line)}" for i, line in enumerate(_full(text), 1))


def around_lines(text: str, words: str, end: bool) -> str:
    return "\n".join((f"{line} {words}" if end else f"{words} {line}") if line.strip() else line for line in _lines(text))


def no_html(text: str) -> str:
    """Chữ trong một đoạn HTML, mỗi khối một dòng."""
    text = re.sub(r"<!--.*?-->|<(script|style)\b.*?</\1\s*>", "", text, flags=re.S | re.I)
    text = re.sub(r"\s+", " ", text)
    text = re.sub(r"<br\b[^>]*>|</(?:p|div|li|tr|h[1-6]|ul|ol|table|section|article)\s*>", "\n", text, flags=re.I)
    return tidy(html.unescape(re.sub(r"</?[a-z][^>]*>", "", text, flags=re.I)))


def numbers(text: str) -> List[float]:
    """Các số đứng riêng trong đoạn, hiểu cả 1.250.000đ, 1.250,5 và 45k."""
    out = []
    for m in NUMBER.finditer(text):
        n = calc.written(m[2].rstrip(".,"))
        if n is not None:
            out.append((-n if m[1] else n) * SCALE.get((m[3] or "").lower(), 1))
    return out


# ---------- đọc số ----------
_WORDS = ("không", "một", "hai", "ba", "bốn", "năm", "sáu", "bảy", "tám", "chín")


def _three(n: int, full: bool) -> List[str]:
    """Đọc số dưới 1000. `full`: đứng sau một nhóm lớn hơn nên phải đọc cả "không trăm"."""
    hundred, ten, one = n // 100, n // 10 % 10, n % 10
    out = [_WORDS[hundred], "trăm"] if hundred or full else []
    if ten:
        out += ["mười"] if ten == 1 else [_WORDS[ten], "mươi"]
    elif one and out:
        out.append("linh")
    if one:
        out.append("mốt" if one == 1 and ten > 1 else "lăm" if one == 5 and ten else _WORDS[one])
    return out


def _spoken(n: int, full: bool = False) -> List[str]:
    out: List[str] = []
    if n >= 10 ** 9:
        out, n, full = [*_spoken(n // 10 ** 9), "tỷ"], n % 10 ** 9, True
    for size, name in ((10 ** 6, "triệu"), (1000, "nghìn"), (1, "")):
        part = n // size % 1000
        if part:
            out += [*_three(part, full), *([name] if name else [])]
        full = full or bool(part)
    return out


def money_words(n: int) -> str:
    """1250000 thành "Một triệu hai trăm năm mươi nghìn đồng"."""
    said = " ".join(_spoken(n) or ["không"])
    return f"{said[0].upper()}{said[1:]} đồng"
