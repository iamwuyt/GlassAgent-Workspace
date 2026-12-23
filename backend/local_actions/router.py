"""Nhận ra câu lệnh làm được ngay tại máy, không cần hỏi AI.

Luật nằm trong rules.json, dùng chung nguyên văn cho PC, Android và iPhone. Mỗi luật phải khớp TRỌN câu, nên câu phủ định,
câu hỏi và câu nhiều việc tự rơi về AI. Câu có dấu so với luật có dấu, câu gõ không dấu so với luật đã bỏ dấu.
"""
from __future__ import annotations

import json
import re
import unicodedata
from dataclasses import dataclass, field, replace
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, List, Optional, Pattern, Tuple

from . import calc, clock

RULES: Dict[str, Any] = json.loads((Path(__file__).with_name("rules.json")).read_text(encoding="utf-8"))
MAX_LENGTH = 120
LISTS = ("167",)  # nội dung là danh sách, mỗi món cách nhau bằng dấu phẩy
PLATFORMS = ("pc", "android", "ios")
# Phần dữ liệu của luật, dành cho các hàm dùng chung (xem common.py). Khóa trùng tên nền tảng thì chỉ nền tảng đó dùng.
DATA = {"as", "do", "then", "open", "say", "key", "name", "how", "many", "raw", "here", "hint", *PLATFORMS}
LINK = re.compile(r"https?://\S+|[\w.+-]+@[\w-]+(?:\.[\w-]+)+", re.I)
ASKABLE = ("167", "168")  # "việc hôm nay thế nào" là câu hỏi, không phải việc cần ghi

# "khoá" và "khóa" là một chữ, chỉ khác cách đặt dấu.
_TONES = {
    old: new
    for group in ("oà òa oá óa oả ỏa oã õa oạ ọa", "oè òe oé óe oẻ ỏe oẽ õe oẹ ọe", "uỳ ùy uý úy uỷ ủy uỹ ũy uỵ ụy")
    for old, new in zip(group.split()[::2], group.split()[1::2])
}
_TONE = re.compile(r"(?<![qQ])(?:" + "|".join(_TONES) + r")(?![^\W\d_])", re.IGNORECASE)


@dataclass(frozen=True)
class Match:
    id: str
    name: str
    tier: str
    op: str = ""
    args: Dict[str, str] = field(default_factory=dict)
    data: Dict[str, str] = field(default_factory=dict)

    @property
    def act(self) -> str:
        """Hàm sẽ chạy: tác vụ có sẵn mà luật trỏ tới, một hàm dùng chung, hoặc hàm riêng của tác vụ."""
        return self.data.get("as") or next((name for name, keys in (("do", ("do", "then")), ("open", ("open",)), ("say", ("say",)))
                                            if any(k in self.data for k in keys)), self.id)


def clean(text: str) -> str:
    """Bỏ dấu câu, giữ dấu chấm, phẩy, hai chấm nằm giữa hai chữ số."""
    text = unicodedata.normalize("NFC", text)
    text = _TONE.sub(lambda m: _TONES[m.group().lower()] if m.group().islower() else m.group(), text)
    text = re.sub(r"[!?;\"“”…]+", " ", text)
    text = re.sub(r"(?<![0-9])[.,:]+|[.,:]+(?![0-9])", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def expand(pattern: str) -> str:
    """Thay {tên} bằng đoạn mẫu trong `macros`."""
    for _ in range(4):
        pattern = re.sub(r"\{([a-z]+)\}", lambda m: RULES["macros"][m.group(1)], pattern)
    return pattern


def _compile(pattern: str, plain: bool) -> Pattern[str]:
    pattern = re.sub(r"\(\?<([a-z]+)>", r"(?P<\1>", expand(pattern))
    return re.compile(calc.fold(pattern).replace("(?p<", "(?P<") if plain else pattern, re.IGNORECASE)


@lru_cache(maxsize=None)
def _shared(plain: bool) -> Dict[str, Pattern[str]]:
    return {
        "before": _compile("^" + RULES["before"] + " ", plain),
        "after": _compile(" " + RULES["after"] + "$", plain),
        "repeat": _compile("(?:^| )" + RULES["repeat"] + "(?: |$)", plain),
        "text_tail": _compile(RULES["text_tail"], plain),
        "not_app": _compile("(?:^| )" + RULES["not_app"] + "(?: |$)", plain),
        "asks": _compile(RULES["asks"], plain),
        **{f"other_{k}": _compile("(?:^| )" + v + "(?: |$)", plain) for k, v in RULES["other"].items()},
    }


@lru_cache(maxsize=None)
def _rules(platform: str, plain: bool) -> List[Tuple[Dict[str, Any], Dict[str, Any], Pattern[str]]]:
    return [
        (action, rule, _compile(rule["re"], plain))
        for action in RULES["actions"] if platform in action["on"]
        for rule in action["rules"] if platform in rule.get("on", action["on"])
    ]


def match(text: str, platform: str = "pc") -> Optional[Match]:
    """Tác vụ tại máy khớp với câu này, hoặc None để chuyển cho AI."""
    raw = unicodedata.normalize("NFC", text).strip()  # đường dẫn có dấu ? và dấu chấm nên xét trước khi bỏ dấu câu
    link = re.fullmatch(RULES["url"], raw, re.IGNORECASE)
    if link:
        return _fixed("59", "url", {"url": link[1]})
    site = _site(raw.rstrip("?!. "))
    if site:
        return _fixed("138", "", {"site": site})
    link = LINK.search(raw)  # `clean` bỏ dấu chấm và hai chấm nên cất link, địa chỉ email đi trước
    if link:
        text = text.replace(link[0], "a@b" if "@" in link[0] and "://" not in link[0] else "httpslink")
    if len(text) > MAX_LENGTH or "\n" in text.strip():
        return None
    said = clean(text)
    plain = calc.fold(said) == said.lower()
    shared = _shared(plain)
    # Thử cả câu gốc trước, vì "giúp", "cho tôi" đôi khi thuộc về nội dung cần nhắc.
    while said:
        found = _match(said, platform, plain, shared)
        if found:
            return _with_commas(_with_link(found, link[0]) if link else found, raw)
        shorter = shared["after"].sub("", shared["before"].sub("", said))
        if shorter == said:
            return None
        said = shorter
    return None


def _with_link(found: Match, link: str) -> Match:
    return replace(found, args={k: v.replace("a@b", link).replace("httpslink", link) for k, v in found.args.items()})


def _with_commas(found: Match, raw: str) -> Match:
    """Trả lại dấu phẩy mà `clean` đã bỏ, để tách được "sữa, trứng" thành hai món."""
    if "raw" in found.data and "text" in found.args:  # chữ ký, ghi chú: giữ nguyên mọi dấu câu người dùng đã gõ
        tidy = _TONE.sub(lambda m: _TONES[m.group().lower()] if m.group().islower() else m.group(), raw)
        spoken = re.search(r"[\s.,:!?;\"“”…]+".join(map(re.escape, found.args["text"].split())), tidy)
        return replace(found, args={**found.args, "text": spoken[0]}) if spoken and spoken[0] else found
    if found.id not in LISTS or "," not in raw:
        return found
    spoken = re.search(r"[\s,]+".join(map(re.escape, found.args.get("text", "").split())), clean(raw.replace(", ", " 0,0 ")).replace(" 0,0 ", ", "))
    return replace(found, args={**found.args, "text": spoken[0]}) if spoken and spoken[0] else found


def _fixed(action_id: str, op: str, args: Dict[str, str]) -> Match:
    found = next(a for a in RULES["actions"] if a["id"] == action_id)
    return Match(action_id, found["name"], found["tier"], op, args)


def _site(raw: str) -> str:
    """Tên miền trong câu "kiểm tra trang a.vn có sống không", chuỗi rỗng nếu câu nói việc khác."""
    if len(raw) > MAX_LENGTH:
        return ""
    plain = calc.fold(raw) == raw.lower()
    found = (_compile(rule, plain).fullmatch(raw) for rule in RULES["site"])
    return next((m[1].lower() for m in found if m and re.search(r"\.[a-z]{2,}(?:/|$)", m[1].lower())), "")


def _match(said: str, platform: str, plain: bool, shared: Dict[str, Pattern[str]]) -> Optional[Match]:
    for action, rule, pattern in _rules(platform, plain):
        m = pattern.fullmatch(said)
        if not m:
            continue
        groups = {k: v for k, v in m.groupdict().items() if v}
        # Câu nhắc tới máy khác thì không làm trên máy này, trừ khi chữ đó nằm trong nội dung cần nhắc.
        rest = said.replace(groups["text"], " ") if "text" in groups else said
        data, fixed = split(action, rule, platform)
        if not action.get("lan") and "here" not in data and shared[f"other_{platform}"].search(rest):
            return None
        args = _args(action["id"], rule.get("op", ""), groups, shared, sure=bool(fixed.pop("sure", "")))
        if args is not None:
            return Match(action["id"], action["name"], action["tier"], rule.get("op", ""), {**fixed, **args}, data)
    return None


def split(action: Dict[str, Any], rule: Dict[str, Any], platform: str) -> Tuple[Dict[str, str], Dict[str, str]]:
    """Tách phần dữ liệu cho hàm dùng chung và phần thông số. Chuỗi rỗng ở mục của nền tảng nghĩa là bỏ khóa đó."""
    base, extra = action.get("data", {}), rule.get("set", {})
    merged = {**base, **extra, **base.get(platform, {}), **extra.get(platform, {})}
    data = {k: v for k, v in merged.items() if k in DATA and k not in PLATFORMS and v != ""}
    return data, {k: v for k, v in merged.items() if k not in DATA}


def _lookup(name: str, table: Dict[str, List[str]]) -> Optional[Tuple[str, str]]:
    low = calc.fold(name)
    return next(((key, spoken) for key, names in table.items() for spoken in names if calc.fold(spoken) == low), None)


def _day(text: str) -> Optional[str]:
    text = re.sub(r"^(?:ngay|le) ", "", calc.fold(text))
    known = _lookup(text, RULES["days"]) or _lookup("ngay " + text, RULES["days"])
    if known:
        return known[0]
    m = re.fullmatch(r"([0-9]{1,2})(?:[/-]| thang )([0-9]{1,2})(?:(?:[/-]| nam )([0-9]{4}))?", text)
    if not m or not (1 <= int(m[1]) <= 31 and 1 <= int(m[2]) <= 12):
        return None
    return "/".join(str(int(x)) for x in m.groups() if x)


def _args(action: str, op: str, g: Dict[str, str], shared: Dict[str, Pattern[str]], *, sure: bool = False) -> Optional[Dict[str, str]]:
    """Đổi các đoạn bắt được thành thông số. None: đoạn bắt được không hợp lệ, coi như luật không khớp."""
    out: Dict[str, str] = {}
    if "n" in g:
        n = calc.number(g["n"])
        if n is None or n > 100:
            return None
        out["n"] = calc.plain(n)
    for key in ("px", "stamp"):
        if key in g:
            out[key] = g[key]
    for key in ("first", "last", "port", "work", "rest"):
        if key in g:
            whole = calc.number(g[key])
            if whole is None or whole != int(whole) or not 1 <= whole <= 65535:
                return None
            out[key] = str(int(whole))
    for key in ("cut", "end"):
        if key in g:
            mark = clock.mark(g[key])
            if mark is None:
                return None
            out[key] = calc.plain(mark)
    for key in ("vnd", "vndb"):
        if key in g:
            money = calc.money(g[key])
            if money is None:
                return None
            out[key] = str(money)
    for key in ("x", "y", "z"):
        if key in g:
            amount = calc.written(g[key].rstrip(".,")) if g[key][0].isdigit() else calc.number(g[key])
            if amount is None:
                return None
            out[key] = calc.plain(amount)
    for key in ("hex", "hexb"):
        if key in g:
            code = g[key].lstrip("#").upper()
            out[key] = code if len(code) == 6 else "".join(c * 2 for c in code)
    if "spot" in g:
        spot = _lookup(g["spot"], RULES["spots"])
        if not spot:
            return None
        out["spot"] = spot[0]
    if "a" in g:
        seconds = clock.duration(g)
        if seconds is None:
            return None
        out["sec"] = str(seconds)
    if "h" in g:
        time = clock.time_of_day(g)
        if time is None:
            return None
        out.update(time)
    if "text" in g:
        if action == "283" and shared["repeat"].search(g["text"]):
            return None
        out["text"] = shared["text_tail"].sub("", g["text"]).strip()
        if not out["text"] or action in ASKABLE and shared["asks"].fullmatch(out["text"]):
            return None
    if "cur" in g:
        out["cur"] = next(code for code, names in RULES["fx"].items() if calc.fold(g["cur"]) in map(calc.fold, names))
    if "place" in g:
        zone = _lookup(g["place"], RULES["zones"])
        if not zone:
            return None
        out.update(zone=zone[0], place=zone[1])
    if "when" in g:
        day = _day(g["when"])
        if not day:
            return None
        out["date"] = day
    if "tel" in g:
        out["tel"] = re.sub(r"[^0-9+]", "", g["tel"])
        if len(out["tel"].lstrip("+")) < 3:
            return None
    for key in ("q", "more"):
        if key in g:
            out[key] = g[key].lower()
    if "expr" in g:
        if op == "calc" and not sure and calc.looks_like_date(g["expr"]):
            return None
        value = calc.calculate(g["expr"])
        if value is None:
            return None
        out.update(expr=g["expr"].strip(), out=value)
    if "v" in g:
        minus, digits = g["v"].startswith("-"), g["v"].lstrip("-")
        amount = calc.written(digits) if digits[0].isdigit() else calc.number(digits)
        value = None if amount is None else calc.convert(-amount if minus else amount, g["from"], g["to"], RULES["units"], RULES["unit_names"])
        if value is None:
            return None
        out["out"] = value
    if "app" in g:
        name, shorter = "", g["app"]
        while name != shorter:
            name, shorter = shorter, shared["after"].sub("", shorter)
        if shared["not_app"].search(name):
            return None
        out["app"] = name
    return out
