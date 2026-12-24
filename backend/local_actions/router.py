"""Nhận ra câu lệnh làm được ngay tại máy, không cần hỏi AI.

Luật nằm trong rules.json, dùng chung nguyên văn cho PC, Android và iPhone. Mỗi luật phải khớp TRỌN câu, nên câu phủ định,
câu hỏi và câu nhiều việc tự rơi về AI. Câu có dấu so với luật có dấu, câu gõ không dấu so với luật đã bỏ dấu.
"""
from __future__ import annotations

import datetime as dt
import json
import re
import unicodedata
from dataclasses import dataclass, field, replace
from functools import lru_cache
from pathlib import Path
from typing import TYPE_CHECKING, Any, Dict, List, Optional, Pattern, Tuple

from . import calc, clock

if TYPE_CHECKING:
    from .habits_store import HabitStore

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
    eg: str = ""  # câu nói mẫu đã điền thông số, trừ {time}, xem `label`
    risk: str = ""  # state: đổi trạng thái máy, wipe: dọn xóa, lan: điều khiển máy khác

    @property
    def act(self) -> str:
        """Hàm sẽ chạy: tác vụ có sẵn mà luật trỏ tới, một hàm dùng chung, hoặc hàm riêng của tác vụ."""
        return self.data.get("as") or next((name for name, keys in (("do", ("do", "then")), ("open", ("open",)), ("say", ("say",)))
                                            if any(k in self.data for k in keys)), self.id)


@dataclass(frozen=True)
class Guess:
    """Điều Lumi hiểu từ một câu. `best` đứng đầu, `others` là tối đa hai lệnh gần nghĩa khác."""
    best: Match
    others: Tuple[Match, ...] = ()
    confidence: int = 100
    exact: bool = True  # False: không luật nào khớp trọn câu, `best` chỉ là lệnh có lời nói giống nhất
    learned: bool = False  # `best` lấy từ thói quen của người dùng, xem habits_store.py

    def must_ask(self, mode: str, orange_asks: bool = True) -> bool:
        """Có hỏi lại trước khi chạy không. Việc Tầng Cam đã có câu hỏi riêng nên chỉ hỏi thêm khi câu dễ nhầm."""
        if self.learned and self.best.tier == "green":
            return mode == "always"
        unsure = self.confidence < SURE
        if not self.exact:
            return True
        if mode == "off":
            return False
        if self.best.tier == "orange" and orange_asks:
            return unsure
        return mode == "always" or unsure or bool(self.best.risk) or self.best.tier == "orange"


MODES = ("auto", "always", "off")  # chỉ hỏi khi dễ nhầm, luôn xác nhận, chạy ngay lệnh an toàn
SURE = 80
NEAR = 80  # điểm giống tối thiểu để đoán một câu không luật nào khớp
TIMED = {"44": False, "283": True, "358": True, "362": False}  # việc hẹn theo giờ, giá trị là `guess` mà hàm của việc đó dùng
KIN = 62  # điểm giống tối thiểu để đứng vào các lệnh gần nghĩa khác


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
    return next(iter(matches(text, platform)), None)


def guess(text: str, platform: str = "pc", now: Optional[dt.datetime] = None, *, near: bool = True, habits: Optional[HabitStore] = None) -> Optional[Guess]:
    """Như `match` nhưng kèm độ tin cậy và các lệnh gần nghĩa. `near`: đoán cả câu chưa luật nào khớp trọn.

    `habits`: thói quen nói của người dùng, được xét trước mọi luật. Câu đã học là để AI thì trả về None.
    """
    habit = habits.find(text) if habits else None
    if habits and habit:
        if habit.ai:
            return None
        known = habits.match(habit, text)
        if known:
            usual = guess(text, platform, now, near=near)
            return Guess(known, tuple(_apart([known, *((usual.best, *usual.others) if usual else ())])[1:3]), learned=True)
    found = matches(text, platform)
    said = clean(text)
    if not found:
        tries = _missing(said, platform) if near else []
        if tries:
            return Guess(tries[0], tuple(tries[1:3]), 50, False)
        close = _near(said, platform, NEAR) if near else []
        return Guess(close[0][0], tuple(m for m, _ in close[1:3]), close[0][1] - 21, False) if close else None
    best, rest = found[0], _apart(found)[1:3]
    score = 100 - 25 * len(rest)
    if "vague" in best.args and best.id in TIMED:
        score -= 25
        at = _due(best, now or dt.datetime.now())
        rest = [_at_hour(best, at + dt.timedelta(hours=12)), *rest]
        best = _at_hour(best, at)
    if _unmarked(said) and not _same_with_marks(said, best, platform):
        score -= 30
    kin = [m for m, _ in _near(said, platform, KIN, skip=best)] if score < SURE or best.risk else []
    return Guess(best, tuple(_apart([best, *rest, *kin])[1:3]), score)


def _at_hour(m: Match, at: dt.datetime) -> Match:
    """Câu nói "6 giờ" chưa rõ sáng hay chiều, giờ đã chọn một nửa ngày."""
    return replace(m, args={**{k: v for k, v in m.args.items() if k != "vague"}, "time": f"{at:%H:%M}"})


def _due(m: Match, now: dt.datetime) -> dt.datetime:
    return clock.when(m.args, now, guess=TIMED.get(m.id, False))


def _missing(said: str, platform: str) -> List[Match]:
    """Câu thiếu thông số, như "hẹn giờ": vài lệnh đủ thông số để người dùng chọn."""
    plain = _unmarked(said)
    said = _bare(said, _shared(plain))
    rows = (row for row in RULES["missing"] if _compile(row["re"], plain).fullmatch(said))
    return [m for row in rows for m in (match(t, platform) for t in row["try"]) if m][:3]


def _bare(said: str, shared: Dict[str, Pattern[str]]) -> str:
    """Bỏ mọi lời đưa đẩy ở đầu và cuối câu."""
    while said and said != (shorter := shared["after"].sub("", shared["before"].sub("", said))):
        said = shorter
    return said


def plain_ask(text: str) -> str:
    """Câu nhờ sau khi bỏ dấu câu và lời đưa đẩy ("Lumi ơi", "giúp mình với")."""
    said = clean(text)
    return _bare(said, _shared(False)) or said


def _unmarked(said: str) -> bool:
    return calc.fold(said) == said.lower()


def _same_with_marks(said: str, best: Match, platform: str) -> bool:
    """Câu vốn không cần dấu, như "15*23" hay "ping": luật có dấu cũng nhận ra đúng việc đó."""
    if best.id in ("59", "138"):
        return True
    again = next(iter(_try(said, platform, False)), None)
    return bool(again and (again.id, again.op) == (best.id, best.op))


def _apart(found: List[Match]) -> List[Match]:
    """Bỏ các lệnh trùng, và bỏ "mở ứng dụng" khi đã có lệnh khớp hơn: luật đó nhận mọi câu bắt đầu bằng "mở"."""
    out: List[Match] = []
    for m in found:
        same = any((m.id, m.op, m.args.get("time")) == (o.id, o.op, o.args.get("time")) or (m.eg.lower(), m.args) == (o.eg.lower(), o.args) for o in out)
        if not same and not (out and m.id == "171"):
            out.append(m)
    return out


@lru_cache(maxsize=None)
def _samples(platform: str) -> Tuple[List[Tuple[Match, List[str], List[str]]], Dict[str, int]]:
    """Các câu mẫu chạy được ngay (không cần thông số), kèm trọng số từng tiếng: tiếng càng hiếm càng nặng."""
    rows, count = [], {}
    for action, rule, _ in _rules(platform, False):
        m = match(rule["eg"], platform) if "{" not in rule["eg"] else None
        if not m or (m.id, m.op) != (action["id"], rule.get("op", "")) or any((o.id, o.op, o.eg) == (m.id, m.op, m.eg) for o, _, _ in rows):
            continue
        marked = clean(m.eg).lower().split()
        folded = sorted({calc.fold(w) for w in marked})
        rows.append((m, folded, marked))
        for w in folded:
            count[w] = count.get(w, 0) + 1
    return rows, {w: max(2, 10 - n.bit_length()) for w, n in count.items()}


def _near(said: str, platform: str, least: int, skip: Optional[Match] = None) -> List[Tuple[Match, int]]:
    """Các lệnh có câu mẫu giống câu này, điểm từ 0 đến 100, giống nhất đứng trước."""
    plain = _unmarked(said)
    if _shared(plain)[f"other_{platform}"].search(said):
        return []
    words = _bare(said, _shared(plain)).lower().split()
    mine = sorted({calc.fold(w) for w in words})
    if not 2 <= len(words) <= 10:
        return []
    rows, weight = _samples(platform)
    guard, heavy = ({calc.fold(w) if plain else w for w in RULES[k]} for k in ("guard", "heavy"))
    total = sum(weight.get(w, 10) for w in mine)
    out = []
    for m, folded, marked in rows:
        theirs = set(folded if plain else marked)
        if skip and (m.id, m.op) == (skip.id, skip.op) or any(w in guard and w not in theirs for w in words):
            continue
        if not skip and any(w in heavy and w not in words for w in theirs):  # không đoán "hẹn giờ" thành "dừng hẹn giờ"
            continue
        both = sum(weight[w] for w in folded if w in mine)
        score = 200 * both // (total + sum(weight[w] for w in folded))
        if score >= least:
            out.append((m, score))
    return sorted(out, key=lambda x: -x[1])


def label(m: Match, now: dt.datetime) -> str:
    """Việc sắp làm, viết thành lời: "đặt báo thức 06:30 ngày mai"."""
    if not m.eg:
        return m.name[0].lower() + m.name[1:]
    return m.eg.replace("{time}", clock.spoken_time(_due(m, now), now)) if "time" in m.args else m.eg


def name(action_id: str) -> str:
    """Tên tác vụ, rỗng khi không có mã này."""
    return next((a["name"] for a in RULES["actions"] if a["id"] == action_id), "")


def question(m: Match, now: dt.datetime) -> str:
    return f"Ý bạn là {label(m, now)} phải không?"


def answer(text: str) -> str:
    """Câu trả lời bằng lời cho câu hỏi của Lumi: "yes", "no", "ai", hoặc rỗng khi không rõ."""
    said = clean(text)
    plain = _unmarked(said)
    shared = _shared(plain)
    while said:
        for kind in ("ai", "no", "yes"):
            if _compile(RULES["answers"][kind], plain).fullmatch(said):
                return kind
        shorter = shared["after"].sub("", shared["before"].sub("", said))
        if shorter == said:
            break
        said = shorter
    return ""


def matches(text: str, platform: str = "pc") -> List[Match]:
    """Mọi tác vụ có luật khớp trọn câu, theo thứ tự ưu tiên."""
    raw = unicodedata.normalize("NFC", text).strip()  # đường dẫn có dấu ? và dấu chấm nên xét trước khi bỏ dấu câu
    link = re.fullmatch(RULES["url"], raw, re.IGNORECASE)
    if link:
        return [_fixed("59", "url", {"url": link[1]}, "mở " + link[1])]
    site = _site(raw.rstrip("?!. "))
    if site:
        return [_fixed("138", "", {"site": site}, f"kiểm tra trang {site} còn sống không")]
    link = LINK.search(raw)  # `clean` bỏ dấu chấm và hai chấm nên cất link, địa chỉ email đi trước
    if link:
        text = text.replace(link[0], "a@b" if "@" in link[0] and "://" not in link[0] else "httpslink")
    if len(text) > MAX_LENGTH or "\n" in text.strip():
        return []
    said = clean(text)
    found = _try(said, platform, _unmarked(said))
    return [_with_commas(_with_link(m, link[0]) if link else m, raw) for m in found]


def _try(said: str, platform: str, plain: bool) -> List[Match]:
    shared = _shared(plain)
    # Thử cả câu gốc trước, vì "giúp", "cho tôi" đôi khi thuộc về nội dung cần nhắc.
    while said:
        found = _match(said, platform, plain, shared)
        if found:
            return found
        shorter = shared["after"].sub("", shared["before"].sub("", said))
        if shorter == said:
            break
        said = shorter
    return []


def _with_link(found: Match, link: str) -> Match:
    def back(text: str) -> str:
        return text.replace("a@b", link).replace("httpslink", link)
    return replace(found, args={k: back(v) for k, v in found.args.items()}, eg=back(found.eg))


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


def _fixed(action_id: str, op: str, args: Dict[str, str], eg: str) -> Match:
    found = next(a for a in RULES["actions"] if a["id"] == action_id)
    return Match(action_id, found["name"], found["tier"], op, args, eg=eg)


def _site(raw: str) -> str:
    """Tên miền trong câu "kiểm tra trang a.vn có sống không", chuỗi rỗng nếu câu nói việc khác."""
    if len(raw) > MAX_LENGTH:
        return ""
    plain = calc.fold(raw) == raw.lower()
    found = (_compile(rule, plain).fullmatch(raw) for rule in RULES["site"])
    return next((m[1].lower() for m in found if m and re.search(r"\.[a-z]{2,}(?:/|$)", m[1].lower())), "")


def _match(said: str, platform: str, plain: bool, shared: Dict[str, Pattern[str]]) -> List[Match]:
    out: List[Match] = []
    for action, rule, pattern in _rules(platform, plain):
        m = pattern.fullmatch(said)
        if not m:
            continue
        groups = {k: v for k, v in m.groupdict().items() if v}
        # Câu nhắc tới máy khác thì không làm trên máy này, trừ khi chữ đó nằm trong nội dung cần nhắc.
        rest = said.replace(groups["text"], " ") if "text" in groups else said
        data, fixed = split(action, rule, platform)
        if not action.get("lan") and "here" not in data and shared[f"other_{platform}"].search(rest):
            return out
        args = _args(action["id"], rule.get("op", ""), groups, shared, sure=bool(fixed.pop("sure", "")))
        if args is not None:
            out.append(Match(action["id"], action["name"], action["tier"], rule.get("op", ""), {**fixed, **args}, data, _told(rule["eg"], groups, args), rule.get("risk", "")))
    return out


def _told(eg: str, groups: Dict[str, str], args: Dict[str, str]) -> str:
    """Điền thông số đã hiểu vào câu mẫu. {time} để lại cho `label` vì còn tùy lúc đó là mấy giờ."""
    known = {**groups, **{k: args[k] for k in ("text", "app") if k in args}}
    if "time" in args:
        known["clock"] = args["time"]
    if "sec" in args:
        known["len"] = clock.spoken_length(int(args["sec"]))
    return re.sub(r"\{([a-z]+)\}", lambda m: m[0] if m[1] == "time" else known.get(m[1], ""), eg)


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
