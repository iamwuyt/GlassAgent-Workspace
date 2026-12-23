"""Bảng đăng ký tác vụ chạy tại máy. Thêm tác vụ mới: thêm luật vào rules.json và một hàm có @action trong tệp của nhóm đó."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, Dict, List

from .router import RULES, Match

PLATFORM = "pc"


class LocalError(RuntimeError):
    """Không làm được, kèm lời giải thích cho người dùng."""


class HandOver(Exception):
    """Máy không có thứ người dùng cần, để AI xử lý câu này."""


@dataclass
class Context:
    store: Any
    timers: Any


Handler = Callable[[Match, Context], str]
HANDLERS: Dict[str, Handler] = {}


def action(*ids: str) -> Callable[[Handler], Handler]:
    def register(handler: Handler) -> Handler:
        for action_id in ids:
            if action_id in HANDLERS:
                raise ValueError(f"Tác vụ {action_id} đăng ký hai lần")
            HANDLERS[action_id] = handler
        return handler
    return register


def catalog(platform: str = PLATFORM) -> List[Dict[str, Any]]:
    """Các tác vụ có trên nền tảng này."""
    return [{k: a[k] for k in ("id", "group", "name", "tier")} for a in RULES["actions"] if platform in a["on"]]


def run(match: Match, ctx: Context) -> str:
    """Chạy ngay và trả về câu báo kết quả. Có thể chờ Windows vài giây nên gọi trong luồng riêng."""
    return HANDLERS[match.id](match, ctx)


from . import apps, clocks, places, system, tools  # noqa: E402,F401  nạp các nhóm để chúng tự đăng ký
