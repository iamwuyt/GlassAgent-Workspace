"""Bảng đăng ký tác vụ chạy tại máy. Thêm tác vụ mới: thêm luật vào rules.json và một hàm có @action trong tệp của nhóm đó."""
from __future__ import annotations

import asyncio
import contextvars
import functools
import threading
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional, Set, Tuple, Union

from .router import RULES, Match, split

PLATFORM = "pc"


class LocalError(RuntimeError):
    """Không làm được, kèm lời giải thích cho người dùng."""


class HandOver(Exception):
    """Máy không có thứ người dùng cần, để AI xử lý câu này."""


@dataclass
class Reply:
    """Câu báo kết quả, có thể kèm ảnh (JPEG base64).

    `pill`: thu cửa sổ về Mini-Bar. `show`: thứ giao diện cần mở, ví dụ {"what": "clock"}.
    """
    text: str
    image: str = ""
    pill: bool = False
    show: Dict[str, Any] = field(default_factory=dict)


@dataclass
class Plan:
    """Việc Tầng Cam: nói rõ sắp làm gì rồi mới làm. `ask` rỗng: không có gì để làm, `do` chỉ trả lời."""
    ask: str
    do: Callable[[], Union[str, Reply]]


MAX_UNDO = 20
UNDO = "Hoàn tác"


@dataclass
class Context:
    store: Any
    timers: Any
    clips: Any = None  # clipboard.History
    bridge: Callable[[], Any] = lambda: None  # MobileBridge, None khi chưa bật
    runs: Any = None  # RunPool, để tạm dừng và chạy tiếp phiên Agent
    emit: Optional[Callable[[Dict[str, Any]], Any]] = None  # đẩy một gói tới giao diện
    loop: Optional[asyncio.AbstractEventLoop] = None
    undos: List[Tuple[str, Optional[Callable[[], Any]]]] = field(default_factory=list)

    def on_undo(self, label: str, back: Optional[Callable[[], Any]]) -> None:
        """Ghi cách trả lại việc vừa làm. None: việc này không trả lại được."""
        self.undos.append((label, back))
        del self.undos[:-MAX_UNDO]

    def wait(self, coro: Any, seconds: float = 20) -> Any:
        """Chờ một việc bất đồng bộ của backend từ luồng đang chạy tác vụ."""
        assert self.loop
        return asyncio.run_coroutine_threadsafe(coro, self.loop).result(seconds)


Handler = Callable[[Match, Context], Union[str, Reply]]
Planner = Callable[[Match, Context], Plan]
HANDLERS: Dict[str, Handler] = {}
SLOW: Dict[str, str] = {}  # tác vụ có thể mất vài phút: câu báo trong lúc chờ
STOP: contextvars.ContextVar[Optional[threading.Event]] = contextvars.ContextVar("STOP", default=None)  # người dùng bấm Dừng
PLANS: Dict[str, Planner] = {}


def action(*ids: str) -> Callable[[Handler], Handler]:
    def register(handler: Handler) -> Handler:
        for action_id in ids:
            if action_id in HANDLERS:
                raise ValueError(f"Tác vụ {action_id} đăng ký hai lần")
            HANDLERS[action_id] = handler
        return handler
    return register


def slow(action_id: str, waiting: str) -> Callable[[Handler], Handler]:
    """Tác vụ chạy lâu: làm ở nền, giao diện hiện `waiting` và nút Dừng."""
    SLOW[action_id] = waiting
    return action(action_id)


def stopped() -> bool:
    stop = STOP.get()
    return bool(stop and stop.is_set())


def careful(action_id: str) -> Callable[[Planner], Planner]:
    """Tác vụ Tầng Cam: hàm trả về Plan để hỏi người dùng trước."""
    def register(planner: Planner) -> Planner:
        action(action_id)(functools.partial(_run_plan, planner))
        PLANS[action_id] = planner
        return planner
    return register


def _run_plan(planner: Planner, match: Match, ctx: Context) -> Union[str, Reply]:
    return planner(match, ctx).do()


def catalog(platform: str = PLATFORM) -> List[Dict[str, Any]]:
    """Các tác vụ có trên nền tảng này."""
    return [{k: a[k] for k in ("id", "group", "name", "tier")} for a in RULES["actions"] if platform in a["on"]]


def acts(action_id: str, platform: str = PLATFORM) -> Set[str]:
    """Tên các hàm mà một tác vụ có thể chạy trên nền tảng này, tùy luật nào khớp."""
    item = next(a for a in RULES["actions"] if a["id"] == action_id)
    return {Match(action_id, "", "", "", {}, split(item, rule, platform)[0]).act
            for rule in item["rules"] or [{}] if platform in rule.get("on", item["on"])}


def call(ctx: Context, name: str, job: Callable[[], Union[str, Reply]]) -> Reply:
    """Chạy một việc. Hẹn giờ mới tạo ra tự có đường hoàn tác, việc khác tự gọi ctx.on_undo."""
    before, timers = ctx.undos[:], {i["id"] for i in ctx.timers.state()["items"]}
    out = job()
    added = [i["id"] for i in ctx.timers.state()["items"] if i["id"] not in timers]
    if ctx.undos == before and name != UNDO:
        ctx.on_undo(name, (lambda: [ctx.timers.cancel(item_id=i) for i in added]) if added else None)
    return out if isinstance(out, Reply) else Reply(out)


def run(match: Match, ctx: Context) -> Reply:
    """Chạy ngay và trả về kết quả. Có thể chờ Windows vài giây nên gọi trong luồng riêng."""
    return call(ctx, match.name, lambda: HANDLERS[match.act](match, ctx))


from . import (  # noqa: E402,F401  nạp các nhóm để chúng tự đăng ký
    admin, apps, browser, capture, clipboard, clips, clocks, comfort, common, daily, desktop, dev, docs, files, folders, gear, habits, images, lan, lines, macros, media, meetings,
    network, notes, pages, peers, pictures, places, privacy, purse, remote, repo, screens, study, system, tools, tuning, video, webdev,
)
