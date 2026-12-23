"""Sửa đoạn chữ vừa copy. Android (LocalText.kt) và iPhone (LocalText.swift) dùng cùng quy tắc, đối chiếu bằng local_phrases.json."""
from __future__ import annotations

import re
import unicodedata
from typing import Dict, List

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
