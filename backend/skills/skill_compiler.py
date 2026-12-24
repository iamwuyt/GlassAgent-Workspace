"""Biến chuỗi thao tác AI vừa làm xong thành Kĩ Năng: bỏ bước thừa, tách chỗ thay đổi, chặn việc Tầng Đỏ. Không gọi AI."""
from __future__ import annotations

import re
from typing import Any, Callable, Dict, List, Optional
from urllib.parse import quote, unquote_plus, urlsplit

import safety
import ui_tree
from local_actions import router

from .skill_store import MIN_FIXED_WORDS, SLOT, fixed_words

MIN_STEPS = 3
LONG_ANSWER = 400  # trả lời dài là việc tra cứu, chạy lại không ra được câu trả lời
LONG_TEXT = 120  # chữ dài do AI tự soạn, lần sau gõ lại y nguyên là sai
LOOKING = {"wait", "move_mouse", "list_dir", "read_file", "cdp_read", "cdp_scroll"}  # chỉ để AI nhìn, chạy lại không cần
ONE_OFF = {"cdp_switch_tab", "write_file", "create_dir", "move_file", "delete_file"}  # lần sau không còn đúng
FILLED = ("text", "arguments", "mark", "label", "window")  # nơi giá trị thay đổi được phép nằm
KEEP = ("type", "text", "press_enter", "url", "key", "keys", "target", "amount", "to_x", "to_y", "command", "server", "tool", "arguments", "label")


def note(action: Dict[str, Any], *, page: Optional[Dict[str, Any]] = None, view: Optional[Dict[str, Any]] = None,
         target: Optional[Dict[str, Any]] = None, screen: Any = None) -> Dict[str, Any]:
    """Một thao tác vừa thành công, kèm cách nhận lại đúng nút đó lần sau."""
    step = {k: action[k] for k in KEEP if action.get(k) not in (None, "", [], {})}
    if str(action.get("type")).startswith("cdp_"):
        found = safety.element_of(page, action)
        if found:
            step["mark"] = web_mark(page or {}, found)
            step["label"] = str(found.get("text") or "")[:60] or step.get("label", "")
        step["page"] = str((page or {}).get("url") or "")
    elif action.get("type") in safety.TOUCH | {"scroll"}:
        if view:
            step.update(program=view["program"], window=view["window"])
        if target:
            step["mark"] = ui_tree.anchor(view, target)
            step["password"] = target["password"]
        if action.get("x") is not None and screen:
            step["rel"] = relative(action, view, screen)
    return step


def relative(action: Dict[str, Any], view: Optional[Dict[str, Any]], screen: Any) -> List[float]:
    """Điểm bấm tính theo cửa sổ (0 đến 1), để cửa sổ dời chỗ vẫn dùng được; không biết cửa sổ thì theo màn hình."""
    px = action.get("px") or [float(action["x"]) / 1000 * screen[0], float(action["y"]) / 1000 * screen[1]]
    left, top, width, height = view["rect"] if view else (0, 0, *screen)
    return [round((px[0] - left) / max(1, width), 4), round((px[1] - top) / max(1, height), 4)]


def web_mark(page: Dict[str, Any], found: Dict[str, Any]) -> Dict[str, Any]:
    mark = {k: found[k] for k in ("tag", "text", "inputType", "field", "href") if found.get(k)}
    alike = [e for e in page.get("elements", []) if e.get("tag") == found.get("tag") and e.get("text") == found.get("text")]
    nth = next((i for i, e in enumerate(alike) if e.get("id") == found.get("id")), 0)
    return {**mark, "nth": nth} if nth else mark


def find_web(page: Optional[Dict[str, Any]], mark: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Tìm lại phần tử trên trang: đúng chữ, rồi đúng địa chỉ liên kết, rồi ô nhập duy nhất cùng loại."""
    items = (page or {}).get("elements") or []
    exact = [e for e in items if e.get("tag") == mark.get("tag") and (e.get("text") or "") == mark.get("text", "")]
    if exact and (mark.get("text") or len(exact) == 1):
        return exact[min(int(mark.get("nth") or 0), len(exact) - 1)]
    text = mark.get("text", "").lower()
    tries = [[e for e in items if text and str(e.get("text") or "").lower() == text], [e for e in items if mark.get("href") and e.get("href") == mark["href"]]]
    if mark.get("tag") in ("input", "textarea"):
        tries.append([e for e in items if e.get("tag") in ("input", "textarea") and e.get("inputType") == mark.get("inputType") and e.get("field") == mark.get("field")])
    return next((found[0] for found in tries if len(found) == 1), None)


def _clean(trace: List[Dict[str, Any]]) -> Optional[List[Dict[str, Any]]]:
    """Bỏ bước chỉ để nhìn, bước đi nhầm rồi quay lại và lần gõ bị gõ đè. None nếu có bước không lặp lại được."""
    steps: List[Dict[str, Any]] = []
    for step in trace:
        kind, last = step["type"], steps[-1] if steps else {}
        if kind in LOOKING:
            continue
        if kind in ONE_OFF:
            return None
        if kind == "cdp_back":
            if last.get("type") not in ("cdp_click", "cdp_goto"):
                return None
            steps.pop()
            continue
        if kind == "cdp_goto" and last.get("type") == "cdp_goto":
            steps.pop()  # vừa mở đã sang trang khác thì trang trước không cần
        elif kind in safety.TYPING and last.get("type") == kind and last.get("mark") and last.get("mark") == step.get("mark") and not last.get("press_enter"):
            steps.pop()
        steps.append(dict(step))
    if steps and steps[0]["type"] in ("cdp_click", "cdp_type"):  # lúc đó trang đã mở sẵn, lần sau phải tự mở
        if not steps[0]["page"].startswith("http"):
            return None
        steps.insert(0, {"type": "cdp_goto", "url": steps[0]["page"]})
    return steps


def _red(steps: List[Dict[str, Any]], mcp_tier: Callable[[Dict[str, Any]], str]) -> bool:
    for step in steps:
        field = "password" if step.get("password") else str((step.get("mark") or {}).get("field") or "")
        if safety.red_reason(step, label=str(step.get("label") or ""), field=field, url=str(step.get("page") or ""), window=str(step.get("window") or "")):
            return True
        if step["type"] == "mcp_call" and mcp_tier(step) == "red":
            return True
    return False


def _word(value: str) -> "re.Pattern[str]":
    return re.compile(r"(?<!\w)" + r"\W+".join(map(re.escape, value.split())) + r"(?!\w)", re.IGNORECASE)


class _Slots:
    """Các chỗ thay đổi: chữ đã gõ mà người dùng có nói trong câu nhờ."""

    def __init__(self, prompt: str) -> None:
        self.phrase = router.plain_ask(prompt)
        self.params: List[Dict[str, str]] = []

    def _title(self, label: str) -> str:
        base = "từ khóa" if re.search(r"tìm|search|tra cứu", label.lower()) else "nội dung"
        used = [p["name"] for p in self.params]
        return next(n for n in (base, *(f"{base} {i}" for i in range(2, 99))) if n not in used)

    def add(self, value: str, label: str = "", least: int = 2) -> bool:
        """Đưa giá trị này thành chỗ thay đổi nếu nó nằm trọn trong câu nhờ và câu còn đủ chữ để nhận ra."""
        said = router.clean(value)
        if any(router.clean(p["example"]).lower() == said.lower() for p in self.params):
            return True
        if len(said) < least:
            return False
        name = self._title(label)
        after, count = _word(said).subn(lambda _m: f"{{{{{name}}}}}", self.phrase, count=1)
        if not count or fixed_words(after) < MIN_FIXED_WORDS or re.search(r"\}\}\s*\{\{", after):
            return False
        self.phrase = after
        self.params.append({"name": name, "example": value.strip()})
        return True

    def put(self, text: str) -> str:
        """Thay mọi giá trị đã biết trong chữ này bằng {{tên}}."""
        for p in sorted(self.params, key=lambda p: -len(p["example"])):
            parts = re.split(r"(\{\{.*?\}\})", text)
            text = "".join(part if part.startswith("{{") else _word(p["example"]).sub(lambda _m, n=p["name"]: f"{{{{{n}}}}}", part) for part in parts)
        return text


def _url_parts(url: str) -> List[str]:
    """Các đoạn có thể là từ khóa: giá trị sau dấu = và từng đoạn đường dẫn."""
    parts = urlsplit(url)
    return [p.partition("=")[2] for p in parts.query.split("&") if "=" in p] + [p for p in parts.path.split("/") if p]


def _put_in_url(url: str, slots: _Slots) -> str:
    for raw in _url_parts(url):
        put = slots.put(unquote_plus(raw))
        if put != unquote_plus(raw):
            url = url.replace(raw, "".join(p if p.startswith("{{") else quote(p, safe="") for p in re.split(r"(\{\{.*?\}\})", put)))
    return url


def _each_text(value: Any, change: Callable[[str], str]) -> Any:
    if isinstance(value, str):
        return change(value)
    if isinstance(value, dict):
        return {k: _each_text(v, change) for k, v in value.items()}
    return [_each_text(v, change) for v in value] if isinstance(value, list) else value


def known_slots(values: Dict[str, str]) -> _Slots:
    slots = _Slots("")
    slots.params = [{"name": k, "example": v} for k, v in values.items()]
    return slots


def masked(step: Dict[str, Any], slots: _Slots) -> Dict[str, Any]:
    """Bước với mọi giá trị thay đổi được viết thành {{tên}}."""
    done = {k: _each_text(v, slots.put) if k in FILLED else v for k, v in step.items()}
    if "url" in done:
        done["url"] = _put_in_url(str(done["url"]), slots)
    return done


def build(prompt: str, trace: List[Dict[str, Any]], *, tokens: int = 0, mcp_tier: Callable[[Dict[str, Any]], str] = lambda _a: "orange") -> Optional[Dict[str, Any]]:
    """Kĩ Năng từ chuỗi bước đã chạy; None nếu quá ngắn, không lặp lại được hoặc đụng Tầng Đỏ."""
    steps = _clean(trace)
    if not steps or len(steps) < MIN_STEPS or _red(steps, mcp_tier) or fixed_words(prompt) < MIN_FIXED_WORDS or SLOT.search(prompt):
        return None
    slots = _Slots(prompt)
    for step in steps:
        if step["type"] in safety.TYPING:
            text = str(step.get("text") or "")
            if not slots.add(text, str(step.get("label") or "")) and len(text) > LONG_TEXT:
                return None
    for step in steps:
        if step["type"] in ("cdp_goto", "open_url"):
            for raw in _url_parts(str(step["url"])):
                slots.add(unquote_plus(raw), "tìm", least=3)
        elif step["type"] == "mcp_call":
            for value in (step.get("arguments") or {}).values():
                if isinstance(value, str):
                    slots.add(value)
    steps = [masked({k: v for k, v in step.items() if k != "page"}, slots) for step in steps]
    name = router.plain_ask(prompt)[:60]
    return {"name": name[:1].upper() + name[1:], "phrase": slots.phrase, "params": slots.params, "steps": steps, "tokens": tokens}


def fill(step: Dict[str, Any], values: Dict[str, str]) -> Dict[str, Any]:
    """Bước với giá trị của lần chạy này. Lệnh máy tính và tên phím không bao giờ có chỗ thay đổi."""
    def put(text: str, coded: bool = False) -> str:
        return SLOT.sub(lambda m: quote(values[m.group(1)], safe="") if coded else values[m.group(1)], text) if values else text
    done = {k: _each_text(v, put) if k in FILLED else v for k, v in step.items()}
    if "url" in done:
        done["url"] = put(str(done["url"]), True)
    return done
