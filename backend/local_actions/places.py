"""Nhóm 9: nhà, cơ quan và chỗ gần nhất trên bản đồ."""
from __future__ import annotations

from urllib.parse import quote

from . import windows
from .registry import Context, action
from .router import Match

MAPS = "https://www.google.com/maps/"


def _go(m: Match, ctx: Context, key: str, name: str) -> str:
    if m.op == "save":
        ctx.store.update_settings({key: m.args["text"][:200]})
        return f"Đã lưu địa chỉ {name}: {m.args['text']}. Địa chỉ chỉ nằm trên máy này."
    address = str(ctx.store.config["settings"].get(key) or "")
    if not address:
        return f"Mình chưa biết địa chỉ {name}. Bạn gõ một lần, ví dụ: \"địa chỉ {name} là 12 Lý Thường Kiệt, Hà Nội\"."
    windows.open_target(f"{MAPS}dir/?api=1&destination={quote(address)}")
    return f"Đã mở chỉ đường tới {address}."


@action("81")
def home(m: Match, ctx: Context) -> str:
    return _go(m, ctx, "home_address", "nhà")


@action("82")
def work(m: Match, ctx: Context) -> str:
    return _go(m, ctx, "work_address", "cơ quan")


@action("83")
def nearest(m: Match, _ctx: Context) -> str:
    windows.open_target(f"{MAPS}search/?api=1&query={quote(m.args['q'] + ' gần đây')}")
    return f"Đã mở bản đồ tìm {m.args['q']} gần đây."
