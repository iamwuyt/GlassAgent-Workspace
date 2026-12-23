"""Các hàm dùng chung cho tác vụ chỉ cần dữ liệu trong rules.json: mở một địa chỉ, trả lời sẵn, chuỗi lệnh và đồ người dùng đã lưu."""
from __future__ import annotations

import re
import time
from typing import Any, Callable, Dict, List
from urllib.parse import quote

from . import clock, files, macros, registry, router, windows
from .clipboard import _short
from .daily import _change, _listed, read_book
from .registry import Context, LocalError, Reply, action
from .router import Match

MAX_KEPT = 50


def _length(m: Match) -> str:
    return clock.spoken_length(int(m.args["sec"])) if "sec" in m.args else ""


def _fill(template: str, m: Match, ctx: Context, coded: bool) -> str:
    """Điền {text}, {q}, {time}, {len}, {clip}. Chữ nằm trong ngoặc nhọn mà không phải tên thông số là chữ cần mã hóa cho link."""
    def one(found: "re.Match[str]") -> str:
        name = found[1]
        value = _length(m) if name == "len" else ctx.clips.read().strip()[:1500] if name == "clip" else m.args.get(name, None if coded else found[0])
        value = name if value is None else value
        return quote(value, safe="") if coded else value
    return re.sub(r"\{([^{}]+)\}", one, template)


@action("open")
def open_it(m: Match, ctx: Context) -> str:
    windows.open_target(_fill(m.data["open"], m, ctx, True))
    return _fill(m.data.get("say", f"Đã mở {m.name}."), m, ctx, False)


@action("say")
def say(m: Match, ctx: Context) -> str:
    return _fill(m.data["say"], m, ctx, False)


def step(phrase: str) -> Callable[[Context], Any]:
    """Một câu lệnh Tầng Xanh đã viết sẵn thành một bước của chuỗi."""
    found = router.match(phrase, registry.PLATFORM)
    if not found or found.tier != "green":
        raise ValueError(f"Chuỗi lệnh có câu không chạy được: {phrase}")
    return lambda ctx: registry.HANDLERS[found.act](found, ctx)


@action("do")
def do(m: Match, ctx: Context) -> Reply:
    """`do`: các câu lệnh làm ngay, cách nhau bằng dấu chấm phẩy. `then`: câu lệnh chạy sau `sec` giây."""
    steps = [step(_fill(p.strip(), m, ctx, False)) for p in m.data.get("do", "").split(";") if p.strip()]
    lines = [_fill(m.data["say"], m, ctx, False)] if "say" in m.data else []
    out = Reply("")
    if len(steps) == 1:
        out = registry.call(ctx, m.name, lambda: steps[0](ctx))
        lines.append(out.text)
    elif steps:
        lines.append(macros.chain(ctx, m.name, steps))
    if "then" in m.data:
        step(m.data["then"])
        ctx.timers.cancel(label=m.name)
        ctx.timers.add("later", m.name, seconds=int(m.args["sec"]), then=m.data["then"])
        if steps:
            lines.append(f"{_length(m)} nữa mình làm tiếp: {m.data['then']}.")
        elif not lines:
            lines.append(f"{_length(m)} nữa mình {m.data['then']}.")
    return Reply("\n".join(lines), out.image, out.pill, out.show)


def run_later(phrase: str, ctx: Context) -> str:
    """Làm câu lệnh đã hẹn. Chỉ nhận câu Tầng Xanh, vì lúc đó có thể không ai ngồi trước máy."""
    try:
        return registry.call(ctx, phrase, lambda: step(phrase)(ctx)).text
    except (RuntimeError, OSError, ValueError) as exc:
        return f"Chưa làm được \"{phrase}\": {exc}"


# ---------- đồ đã lưu ----------
def kept(ctx: Context, key: str) -> Any:
    return read_book(ctx)["kept"].get(key)


def keep(ctx: Context, label: str, key: str, value: Any, said: str) -> str:
    def edit(book: Dict[str, Any]) -> str:
        book["kept"][key] = value
        return said
    return _change(ctx, label, edit)


@action("saved")
def saved(m: Match, ctx: Context) -> str:
    """Lưu một mẩu chữ một lần rồi lấy ra dùng: chữ ký, số tài khoản, địa chỉ email, link hay mở."""
    key, name, how = m.data["key"], m.data["name"], m.data.get("how", "copy")
    now = kept(ctx, key)
    if m.op == "save":
        value = (ctx.clips.read() if m.args.get("clip") else m.args["text"]).strip()[:2000]
        if how == "open" and not re.match(r"https?://", value, re.I):
            raise LocalError("Mình chỉ lưu link bắt đầu bằng http:// hoặc https://.")
        if m.data.get("many"):
            items: List[str] = [*(now or []), value][-MAX_KEPT:]
            return keep(ctx, f"Lưu {name}", key, items, f"Đã ghi {value}. Bảng {name} có {len(items)} dòng.")
        return keep(ctx, f"Lưu {name}", key, value, f"Đã lưu {name}: {_short(value)}. Nội dung chỉ nằm trên máy này.")
    if not now:
        raise LocalError(f"Bạn chưa lưu {name}. " + _example(m))
    if how == "open":
        windows.open_target(now)
        return f"Đã mở {name}."
    if how == "mail":
        windows.open_target(f"mailto:{quote(now, safe='@')}")
        return f"Đã mở khung soạn email gửi {now}."
    if how == "show":
        return f"{name[0].upper()}{name[1:]}:\n" + _listed(now)
    ctx.clips.write(now, ctx, f"Chép {name}")
    return f"Đã chép {name}, sẵn sàng để dán:\n{_short(now)}"


def _example(m: Match) -> str:
    """Câu mẫu để lưu, lấy từ `hint` của rules.json."""
    return f"Bạn gõ một lần, ví dụ: \"{m.data['hint']}\"." if "hint" in m.data else ""


def note_path(folder: str, name: str) -> Any:
    path = files.home() / folder
    path.mkdir(parents=True, exist_ok=True)
    return path / name


def today_name() -> str:
    return time.strftime("%Y-%m-%d")
