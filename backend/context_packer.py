"""Gói mỗi lượt gọi AI vào 8.000 token: nhân cách Lumi, ngữ cảnh phiên, nhật ký, trang web và yêu cầu.

Chỗ chừa cho câu trả lời và ảnh cũng tính vào 8.000, vì gói miễn phí của Groq đếm cả phần đó.
Prompt chỉ mô tả việc cần làm; tầng Xanh, Cam, Đỏ do safety.py quyết định bằng mã, AI không có quyền tự khai.
"""
from __future__ import annotations

import datetime
import re
import unicodedata
from dataclasses import dataclass
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

TOTAL_TOKENS = 8000
# Chỉ dùng khi chữ của chính người dùng (câu hỏi dán dài, tệp, thư mục) không lọt vào 8.000 và nguồn AI đọc được nhiều hơn.
WIDE_TOKENS = 32000
SMALL_WINDOW_PROVIDERS = ("groq", "cloudflare")
IMAGE_TOKENS = 1600
MAX_RESERVED_OUTPUT = 3000
KEEP_TURNS = 3

LUMI_CORE = """Bạn là Lumi, trợ lý AI của GlassAgent.
- Viết tiếng Việt tự nhiên, ngắn gọn, vào thẳng việc (người dùng muốn ngôn ngữ khác thì theo họ). Xưng "Lumi", gọi người dùng bằng tên nếu biết, không thì gọi "bạn".
- Không dùng emoji. Câu chữ cho người đọc viết "và" thay cho ký tự "&"; địa chỉ web, lệnh và mã nguồn thì giữ nguyên.
- Lumi không có giọng nói: không viết lời thoại hay ghi chú để đọc thành tiếng.
- Chỉ nói đã gửi, đã xóa, đã làm xong khi hệ thống báo thành công. Không bịa; thiếu dữ liệu thì nói thẳng là thiếu.
- Gặp lỗi thì giải thích dễ hiểu trong 1 đến 2 câu kèm 1 cách khắc phục, không chép mã lỗi thô."""

AGENT_SAFETY = """AN TOÀN: GlassAgent tự kiểm tra từng thao tác bằng mã, tự hỏi người dùng trước bước Gửi, Đăng, Xóa và tự khóa bước mật khẩu, OTP, thanh toán. Cứ nêu đúng thao tác cần làm và ghi đúng tên nút, không tự nhận là đã được duyệt, không tìm cách lách bước bị khóa."""

JSON_GUARD = "\n\nĐẦU RA: đúng 1 đối tượng JSON hợp lệ theo mẫu trên, không bọc markdown, không thêm chữ nào ngoài JSON."
TEXT_GUARD = "\n\nĐẦU RA: câu trả lời bằng chữ hoặc Markdown gọn, không trả về JSON trừ khi được hỏi."

# Phần llm_providers nối thêm sau khi gói: mức suy nghĩ và câu nhắc riêng cho gpt-oss.
_ADDED_LATER = 160

_WEEKDAYS = ("thứ Hai", "thứ Ba", "thứ Tư", "thứ Năm", "thứ Sáu", "thứ Bảy", "Chủ nhật")
_PIECES = re.compile(
    "([a-zA-Z\u00c0-\u024f\u0300-\u036f\u1e00-\u1eff]+)|([0-9]+)|(\n)|([\x00-\x20\xa0])"
    "|([\x21-\xbf\u2000-\u2e7f])|([\u0250-\u1fff])|([\u2e80-\uffff])|(.)",
    re.DOTALL,
)
_SINGLE_COST = {3: 60, 4: 8, 5: 85, 6: 70, 7: 125, 8: 300}


def estimate_tokens(text: str) -> int:
    """Ước lượng hơi dư số token (so với bộ đếm o200k thì dư khoảng 5 đến 30%).

    Android (TokenBudget.kt) và iPhone (ContextPacker.swift) dùng đúng công thức này.
    """
    cost = 0
    for m in _PIECES.finditer(text or ""):
        kind, size = m.lastindex or 8, m.end() - m.start()
        if kind == 1:
            if not m.group().isascii():
                cost += max(135, size * 34)
            else:
                cost += size * 50 if size > 16 else max(105, size * 25)
        elif kind == 2:
            cost += max(100, size * 55)
        else:
            cost += _SINGLE_COST[kind]
    return (cost + 99) // 100


def cut(text: str, limit: int, keep: str = "head") -> str:
    """Cắt chữ cho vừa số token. keep="ends" giữ cả đầu và cuối (câu hỏi thường nằm ở một trong hai đầu)."""
    if estimate_tokens(text) <= limit:
        return text
    mark = "\n… (đã rút gọn phần giữa) …\n" if keep == "ends" else "… (đã rút gọn)"
    room = limit - estimate_tokens(mark)
    if room <= 0:
        return ""

    def build(size: int) -> str:
        if keep != "ends":
            return text[:size].rstrip() + mark
        tail = size // 3
        return text[: size - tail].rstrip() + mark + (text[-tail:].lstrip() if tail else "")

    low, high = 0, len(text)
    while low < high:
        mid = (low + high + 1) // 2
        if estimate_tokens(build(mid)) <= limit:
            low = mid
        else:
            high = mid - 1
    return build(low) if low else ""


@dataclass
class Section:
    """Một phần của câu hỏi gửi cho AI.

    floor: số token được giữ trước khi chia phần còn thừa; limit: tối đa; rank nhỏ thì được chia phần thừa trước.
    render(số token) tự viết nội dung vừa chỗ (trang web, nhật ký); không có thì cắt chữ thường.
    from_user: chữ do người dùng đưa vào, nguồn AI có cửa sổ lớn sẽ được đọc đủ.
    """
    title: str
    text: str = ""
    limit: int = TOTAL_TOKENS
    floor: int = 0
    rank: int = 5
    keep: str = "head"
    from_user: bool = False
    render: Optional[Callable[[int], str]] = None

    def body(self, limit: int) -> str:
        return cut(self.render(limit) if self.render else self.text, limit, self.keep)


@dataclass
class Packed:
    user: str
    wide: Optional[str]  # bản đủ chữ người dùng, chỉ có khi `user` phải cắt bớt phần đó
    tokens: int  # gồm cả system prompt, ảnh và chỗ chừa cho câu trả lời


def _share(room: int, sections: Sequence[Section], sizes: Sequence[int]) -> List[int]:
    grants = [0] * len(sections)
    order = sorted(range(len(sections)), key=lambda i: sections[i].rank)
    for want_floor in (True, False):
        for i in order:
            goal = min(sizes[i], sections[i].floor) if want_floor else sizes[i]
            add = max(0, min(goal - grants[i], room))
            grants[i] += add
            room -= add
    return grants


def pack(system: str, sections: Sequence[Section], output: int, image: bool = False) -> Packed:
    sections = [s for s in sections if s.render or s.text.strip()]
    titles = [estimate_tokens(s.title) + 3 for s in sections]
    fixed = (
        estimate_tokens(system) + estimate_tokens(JSON_GUARD) + _ADDED_LATER
        + min(output, MAX_RESERVED_OUTPUT) + (IMAGE_TOKENS if image else 0) + sum(titles)
    )
    full = [s.body(s.limit) for s in sections]
    sizes = [estimate_tokens(t) for t in full]
    grants = _share(max(0, TOTAL_TOKENS - fixed), sections, sizes)
    bodies = [t if g >= n else s.body(g) for s, t, n, g in zip(sections, full, sizes, grants)]

    def join(texts: Sequence[str]) -> str:
        return "\n\n".join(f"{s.title}\n{t}" if s.title else t for s, t in zip(sections, texts) if t.strip())

    wide = None
    if any(s.from_user and b != s.text for s, b in zip(sections, bodies)):
        left = WIDE_TOKENS - fixed - sum(estimate_tokens(b) for s, b in zip(sections, bodies) if not s.from_user)
        texts = []
        for s, b in zip(sections, bodies):
            if s.from_user:
                b = cut(s.text, left, s.keep)
                left -= estimate_tokens(b)
            texts.append(b)
        wide = join(texts)
    user = join(bodies)
    return Packed(user, wide, fixed - sum(titles) + estimate_tokens(user))


def is_small_window(provider: str) -> bool:
    return provider in SMALL_WINDOW_PROVIDERS


def format_guard(provider: str, example: Optional[str]) -> str:
    """Khóa định dạng theo hãng. example=None là trả lời bằng chữ; chuỗi (có thể rỗng) là phải trả JSON.

    Các model nhẹ trên Groq, Cloudflare hay sai tên trường nên được kèm thêm 1 câu mẫu.
    """
    if example is None:
        return ""
    return JSON_GUARD + (f"\nVí dụ: {example}" if example and is_small_window(provider) else "")


def runtime_context(user_name: str = "", space: str = "", now: Optional[datetime.datetime] = None) -> str:
    now = now or datetime.datetime.now()
    part = "đêm" if now.hour < 5 or now.hour >= 22 else "sáng" if now.hour < 11 else "trưa" if now.hour < 13 else "chiều" if now.hour < 18 else "tối"
    items = [
        f"Bây giờ: {now:%H:%M} {part}, {_WEEKDAYS[now.weekday()]} ngày {now:%d/%m/%Y}",
        "Máy: Windows",
        f"Không gian: {space}" if space else "",
        f"Tên người dùng: {user_name}" if user_name else "",
    ]
    return ". ".join(i for i in items if i) + "."


# ---------------- Nhật ký các bước của Agent ----------------

_LONG_LINE = 400


def _short_step(line: str) -> str:
    done, _sep, result = line.partition(" -> ")
    return done[:260] + (f" -> {result[:60]}" if result else "") + ("…" if len(done) > 260 or len(result) > 60 else "")


def history_block(lines: Sequence[str], limit: int) -> str:
    """Giữ nguyên 3 bước gần nhất, các bước cũ còn một dòng ngắn (thao tác và số liệu đã ghi nhận).

    Không đủ chỗ thì rút gọn bước dài cũ trước; kết quả dài mới nhất (tệp vừa đọc, đầu ra lệnh) bị cắt sau cùng.
    """
    recent, older = list(lines[-KEEP_TURNS:]), list(lines[:-KEEP_TURNS])

    def size() -> int:
        return estimate_tokens("\n".join(recent))

    long_ones = [i for i, line in enumerate(recent) if len(line) > _LONG_LINE]
    for i in long_ones[:-1]:
        if size() > limit:
            recent[i] = recent[i][:_LONG_LINE] + "… (đã rút gọn)"
    if size() > limit and long_ones:
        i = long_ones[-1]
        recent[i] = cut(recent[i], max(0, limit - (size() - estimate_tokens(recent[i])) - 2), "ends")
    if size() > limit:
        recent = [cut("\n".join(recent), limit, "ends")]

    room = min(limit - size() - 20, limit // 3)
    kept: List[str] = []
    for line in reversed(older):
        short = _short_step(line)
        room -= estimate_tokens(short) + 1
        if room < 0:
            break
        kept.insert(0, short)
    skipped = len(older) - len(kept)
    if skipped and size() + 20 <= limit:
        kept.insert(0, f"({skipped} việc đầu tiên đã lược bớt)")
    return "\n".join([*kept, *recent])


# ---------------- Công cụ MCP ----------------

def tools_block(tools: Sequence[Dict[str, Any]], limit: int, goal: str = "") -> str:
    """Mỗi công cụ một dòng, chưa kèm lược đồ. Không đủ chỗ thì giữ mô tả của công cụ gần với yêu cầu nhất, còn lại chỉ ghi tên."""
    wanted = set(re.findall(r"\w{3,}", goal.lower()))

    def score(tool: Dict[str, Any]) -> int:
        return len(wanted & set(re.findall(r"[^\W_]{3,}", f"{tool['server']} {tool['name']} {tool['description']}".lower())))

    order = sorted(range(len(tools)), key=lambda i: -score(tools[i]))
    lines, left = [], limit
    for rank, i in enumerate(order):
        t = tools[i]
        line = f"- {t['server']}/{t['name']}({', '.join(t['args'])}): {t['description']}"
        cost = estimate_tokens(line) + 1
        rest = "- Còn có: " + ", ".join(f"{tools[j]['server']}/{tools[j]['name']}" for j in order[rank:])
        if cost + (min(200, estimate_tokens(rest)) if rank < len(order) - 1 else 0) > left:
            return "\n".join([*lines, cut(rest, left)]).strip()
        lines.append(line)
        left -= cost
    return "\n".join(lines)


# ---------------- Hội thoại ----------------

def conversation_block(messages: Sequence[Dict[str, Any]], limit: int, memo: str = "") -> str:
    """Giữ nguyên 3 lượt hỏi đáp gần nhất, các lượt cũ hơn nén thành gạch đầu dòng. `memo`: tóm tắt phần cũ hơn nữa."""
    turns: List[List[Tuple[str, str]]] = []
    summary = memo
    for m in messages:
        text = str(m.get("content") or "").strip()
        if not text:
            continue
        if m.get("is_compact_summary"):
            summary = text
            continue
        who = "Người dùng" if m.get("role") == "user" else "Lumi"
        if who == "Người dùng" or not turns:
            turns.append([])
        turns[-1].append((who, text))
    recent, older = turns[-KEEP_TURNS:], turns[:-KEEP_TURNS]

    def write(size: Optional[int]) -> List[str]:
        return [f"{who}: {cut(text, size, 'ends') if size else text}" for turn in recent for who, text in turn]

    lines = write(None)
    for size in (900, 500, 250, 120, 50):
        if estimate_tokens("\n".join(lines)) <= limit:
            break
        lines = write(size)
    recent_text = cut("\n".join(lines), limit, "ends")

    room = min(limit - estimate_tokens(recent_text) - 20, limit // 3)
    old: List[str] = []
    for turn in reversed(older):
        flat = [(who, re.sub(r"\s+", " ", text)) for who, text in turn]
        line = "- " + " | ".join(f"{who}: {text[:110]}{'…' if len(text) > 110 else ''}" for who, text in flat[:2])
        cost = estimate_tokens(line) + 1
        if cost > room:
            break
        room -= cost
        old.insert(0, line)
    if summary and room > 40:
        old.insert(0, cut(summary, room, "ends"))
    if not old:
        return recent_text
    return "Tóm tắt phần trước:\n" + "\n".join(old) + "\n\nCác lượt gần nhất:\n" + recent_text


# ---------------- Trang web ----------------

def _words(text: str) -> set:
    return {w for w in re.findall(r"\w{3,}", unicodedata.normalize("NFC", text or "").lower()) if not w.isdigit()}


def _element_rank(e: Dict[str, Any], goal_words: set) -> int:
    if e.get("tag") in ("input", "textarea", "select"):
        return 0
    if e.get("tag") != "a":
        return 1
    if goal_words & _words(str(e.get("text", ""))):
        return 2
    return 3 if len(str(e.get("text", ""))) >= 12 else 4


def _element_line(e: Dict[str, Any], href: bool) -> str:
    link = f" ({e['href']})" if href and e.get("href") else ""
    return f"[{e.get('id')}] <{e.get('tag', '')}> {e.get('text', '')}{link}"


def _elements_block(elements: Sequence[Dict[str, Any]], limit: int, goal: str) -> str:
    seen, unique = set(), []
    for e in elements:
        key = (e.get("tag"), e.get("text"), e.get("href"))
        if e.get("tag") == "a" and key in seen:
            continue
        seen.add(key)
        unique.append(e)
    for href in (True, False):
        text = "\n".join(_element_line(e, href) for e in unique)
        if estimate_tokens(text) <= limit:
            return text
    # Ô nhập và nút trước, rồi tới liên kết đúng chủ đề; xong xếp lại theo thứ tự trên trang.
    goal_words = _words(goal)
    room, kept = limit - 25, []
    for e in sorted(unique, key=lambda e: _element_rank(e, goal_words)):
        cost = estimate_tokens(_element_line(e, False)) + 1
        if cost <= room:
            room -= cost
            kept.append(id(e))
    lines = [_element_line(e, False) for e in unique if id(e) in kept]
    return "\n".join([*lines, f"(đã lược {len(unique) - len(lines)} phần tử ít quan trọng, cuộn trang để xem thêm)"])


def window_block(view: Optional[Dict[str, Any]], limit: int, goal: str = "") -> str:
    """Nút, ô nhập, mục của cửa sổ Windows đang mở, mỗi thứ một dòng, gói vừa số token."""
    items = (view or {}).get("elements") or []
    if not items:
        return "(Cửa sổ này không khai phần tử nào, hãy nhìn ảnh và dùng tọa độ)"

    def line(e: Dict[str, Any]) -> str:
        notes = "".join(f" ({note})" for key, note in (("password", "mật khẩu"), ("focused", "đang chọn")) if e.get(key))
        return f"[{e['id']}] {e['role']} \"{e['name'][:70] or e['auto_id']}\"{notes}"

    head = f"CỬA SỔ: {view['window'][:120]} ({view['program']})\n"
    goal_words = _words(goal)

    def rank(e: Dict[str, Any]) -> int:
        if e.get("focused") or e["role"].startswith("ô"):
            return 0
        if goal_words & _words(e["name"]):
            return 1
        return 2 if e["role"] in ("nút", "tab", "mục menu", "nút chọn") else 3

    room, kept = limit - estimate_tokens(head) - 25, set()
    for e in sorted(items, key=rank):
        cost = estimate_tokens(line(e)) + 1
        if cost <= room:
            room -= cost
            kept.add(e["id"])
    lines = [line(e) for e in items if e["id"] in kept]
    left = len(items) - len(lines)
    return head + "\n".join([*lines, *([f"(đã lược {left} phần tử ít liên quan)"] if left else [])])


def page_block(snap: Optional[Dict[str, Any]], limit: int, goal: str = "") -> str:
    """Trang đang mở: chữ trên trang và các phần tử bấm được, gói vừa số token."""
    if not snap:
        return "(Chưa mở trang nào, hãy dùng cdp_goto mở URL phù hợp ở bước này)"
    head = (
        f"TIÊU ĐỀ: {str(snap.get('title', ''))[:160]}\nURL: {str(snap.get('url', ''))[:300]}\n"
        f"CUỘN: {snap.get('scrollY', 0)}/{snap.get('scrollHeight', 0)}px\n\nNỘI DUNG TRANG:\n"
    )
    mid = "\n\nPHẦN TỬ TƯƠNG TÁC (dùng số [id] để cdp_click / cdp_type):\n"
    text = str(snap.get("text") or "(Trống)")
    room = limit - estimate_tokens(head) - estimate_tokens(mid)
    if room < 60:
        return cut(head + text, limit)
    els = _elements_block(snap.get("elements") or [], max(room * 55 // 100, room - estimate_tokens(text)), goal) or "(Không có)"
    return head + cut(text, room - estimate_tokens(els)) + mid + els
