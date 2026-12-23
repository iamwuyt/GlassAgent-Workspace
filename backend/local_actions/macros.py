"""Nhóm 10: chuỗi việc gộp nhiều tác vụ, khám máy và hoàn tác."""
from __future__ import annotations

import socket
import subprocess
import time
from typing import Callable, List

from . import browser, clock, lan, registry, tools, windows
from .registry import Context, HandOver, LocalError, Reply, action
from .router import RULES, Match

NAMES = {a["id"]: a["name"] for a in RULES["actions"]}
MEETING = ("zoom workplace", "zoom", "microsoft teams", "google meet")


def _do(action_id: str, op: str = "", **args: str) -> Callable[[Context], str]:
    match = Match(action_id, NAMES[action_id], "green", op, args)
    return lambda ctx: registry.HANDLERS[action_id](match, ctx)  # type: ignore[return-value]


def chain(ctx: Context, name: str, steps: List[Callable[[Context], str]]) -> str:
    """Chạy lần lượt, bước hỏng không chặn bước sau. Hoàn tác một lần là trả lại cả chuỗi."""
    start = ctx.undos[:]
    done: List[str] = []
    for step in steps:
        try:
            done.append(registry.call(ctx, name, lambda: step(ctx)).text)
        except HandOver:
            done.append("Chưa làm được: không tìm thấy ứng dụng.")
        except (RuntimeError, OSError, subprocess.SubprocessError) as exc:
            done.append(f"Chưa làm được: {exc}")
    mine = [back for _, back in ctx.undos if back and not any(back is old for _, old in start)]
    ctx.undos[:] = start
    if mine:
        def back() -> None:
            for one in reversed(mine):
                one()
        ctx.on_undo(name, back)
    return "\n".join(f"{i}. {line}" for i, line in enumerate(done, 1))


@action("91")
def start_day(m: Match, ctx: Context) -> str:
    if m.op == "save":
        ctx.store.update_settings({"work_app": m.args["app"][:80]})
        return f"Đã nhớ ứng dụng làm việc của bạn là {m.args['app']}. Mỗi lần nói \"bắt đầu ngày mới\" mình sẽ mở nó."
    app = str(ctx.store.config["settings"].get("work_app") or "")
    steps = [_do("08", "light"), _do("49")]
    done = chain(ctx, "Bắt đầu ngày mới", steps + ([_do("171", app=app)] if app else []))
    return "Chúc bạn ngày mới tốt lành.\n" + done + ("" if app else "\nMuốn mở thêm ứng dụng làm việc, bạn gõ một lần, ví dụ: \"app làm việc là Excel\".")


@action("92")
def deep_focus(m: Match, ctx: Context) -> Reply:
    return Reply(chain(ctx, "Tập trung sâu", [_do("41", sec=m.args["sec"], what="focus"), _do("04", "on")]), pill=True)


def _check_mic(_ctx: Context) -> str:
    with windows.Microphone() as mic:
        return "Micro đang tắt tiếng, nói \"bật micro\" khi cần phát biểu." if mic.muted else f"Micro đang bật, mức thu {mic.level}%."


def _open_meeting(ctx: Context) -> str:
    for app in MEETING:
        try:
            return _do("171", app=app)(ctx)
        except HandOver:
            continue
    windows.open_target("https://meet.google.com")
    return "Đã mở Google Meet."


@action("93")
def meeting(_m: Match, ctx: Context) -> str:
    return chain(ctx, "Vào cuộc họp", [_do("04", "on"), _check_mic, _open_meeting])


@action("94")
def lunch(m: Match, ctx: Context) -> str:
    seconds = int(m.args["sec"])

    def alarm(c: Context) -> str:
        c.timers.add("alarm", "Hết giờ nghỉ trưa", seconds=seconds, wake=True)
        return f"Mình gọi bạn dậy sau {clock.spoken_length(seconds)}, lúc đó loa tự bật tiếng lại."
    return chain(ctx, "Nghỉ trưa", [alarm, _do("02", "on"), _do("18")])


@action("95")
def leave_work(_m: Match, ctx: Context) -> str:
    base, found = browser.tabs(ctx)
    return chain(ctx, "Tan làm gọn máy", [
        lambda c: browser.save_tabs(c, found),
        lambda c: f"Đã đóng {browser.close_tabs(c, browser.spare(found, blank=True), base, 'Đóng tab thừa')} tab trùng hoặc tab trống.",
    ])


@action("96")
def night(m: Match, ctx: Context) -> str:
    on = m.op == "on"
    return chain(ctx, "Chế độ đêm", [_do("08", "dark" if on else "light"), _do("03", "down" if on else "up", n="25"), _do("04", m.op)])


@action("97")
def save_power(_m: Match, ctx: Context) -> str:
    glass = ctx.store.config["settings"].get("lumi_look") == "liquid"
    return chain(ctx, "Tiết kiệm pin tối đa", [_do("10", "on"), *([_do("08", "light")] if glass else []), _do("03", "set", n="30")])


def _internet() -> str:
    for host in ("1.1.1.1", "8.8.8.8"):
        started = time.perf_counter()
        try:
            socket.create_connection((host, 443), 1.5).close()
            return f"Internet phản hồi sau {round((time.perf_counter() - started) * 1000)} ms"
        except OSError:
            continue
    return "Không ra được Internet"


@action("98")
def health(_m: Match, ctx: Context) -> str:
    import psutil

    memory = psutil.virtual_memory()
    lines = [f"CPU đang dùng {round(psutil.cpu_percent(0.5))}%",
             f"RAM đang dùng {round(memory.percent)}% của {round(memory.total / 1024 ** 3)} GB", tools._disk(), tools._battery(), _internet()]
    phones = lan.latency(ctx)
    return ".\n".join(lines) + "." + (f"\nĐiện thoại:\n{phones}" if phones else "")


@action("100")
def undo(_m: Match, ctx: Context) -> str:
    if not ctx.undos:
        raise LocalError("Chưa có việc nào để hoàn tác kể từ lúc mở GlassAgent.")
    name, back = ctx.undos.pop()
    if back:
        back()
        return f"Đã hoàn tác: {name}."
    before = next((label for label, step in reversed(ctx.undos) if step), "")
    while ctx.undos and not ctx.undos[-1][1]:
        ctx.undos.pop()
    return f"Việc vừa rồi ({name}) không hoàn tác được." + (f" Nói \"hoàn tác\" lần nữa nếu bạn muốn trả lại việc trước đó: {before}." if before else "")
