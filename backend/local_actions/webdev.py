"""Nhóm 43: thử trang web ngay trên máy. Việc trên trang chỉ làm ở cửa sổ Chrome do GlassAgent mở, như pages.py."""
from __future__ import annotations

import asyncio
import concurrent.futures
import functools
import html.parser
import http.server
import json
import os
import threading
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import quote

import websockets

from . import calc, dev, files, sums, windows
from .lines import swatch
from .pages import _js, page
from .registry import Context, LocalError, Plan, Reply, action, careful
from .router import Match

SERVER_PORT = 8080
MAX_SVG = 256 * 1024
SAMPLE = (
    "Buổi sáng ở phố nhỏ bắt đầu bằng tiếng rao xôi và mùi cà phê mới pha. Người đi chợ sớm chọn mớ rau còn đọng sương, mấy đứa trẻ chạy vội cho kịp giờ vào lớp.\n\n"
    "Đến trưa, nắng nghiêng qua mái hiên, quán cơm đầu ngõ đông dần. Ai cũng tranh thủ vài phút nghỉ, kể nhau nghe chuyện công việc và dự định cuối tuần.\n\n"
    "Chiều xuống, gió từ bờ sông thổi vào mát rượi. Đèn đường bật sáng, mọi nhà dọn mâm cơm, và con phố lại chậm rãi khép một ngày bình yên."
)


# ---------- máy chủ tĩnh ----------
class _Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *_args: Any) -> None:
        pass

    def end_headers(self) -> None:
        self.send_header("Cache-Control", "no-store")  # sửa tệp rồi tải lại là thấy ngay
        super().end_headers()


_server: Optional[http.server.ThreadingHTTPServer] = None


def _close_server() -> bool:
    global _server
    server, _server = _server, None
    if server:
        server.shutdown()
        server.server_close()
    return bool(server)


@action("421")
def serve(m: Match, ctx: Context) -> str:
    global _server
    if m.op == "off":
        return "Đã tắt máy chủ web." if _close_server() else "Mình không mở máy chủ web nào cả."
    folder, chosen = files.explorer()
    if len(chosen) == 1 and chosen[0].is_dir():
        folder = chosen[0]
    _close_server()
    handler = functools.partial(_Quiet, directory=str(folder))
    for port in (SERVER_PORT, 0):  # cổng quen đang bận thì lấy cổng trống bất kỳ
        try:
            _server = http.server.ThreadingHTTPServer(("127.0.0.1", port), handler)
            break
        except OSError:
            continue
    if not _server:
        raise LocalError("Không mở được cổng nào cho máy chủ web.")
    threading.Thread(target=_server.serve_forever, daemon=True).start()
    link = f"http://localhost:{_server.server_port}"
    ctx.on_undo("Mở máy chủ web", _close_server)
    windows.open_target(link)
    return f"Thư mục {folder} đang chạy ở {link}, chỉ máy này mở được. Nói \"tắt máy chủ web vừa mở\" khi xong."


@careful("430")
def stop_server(m: Match, _ctx: Context) -> Plan:
    import psutil

    wanted = [int(m.args["port"])] if "port" in m.args else list(dev.DEV_PORTS)
    ours = {os.getpid(), os.getppid()}
    try:
        owners = {c.pid: c.laddr.port for c in psutil.net_connections("inet") if c.status == psutil.CONN_LISTEN and c.laddr and c.laddr.port in wanted and c.pid}
    except psutil.AccessDenied as exc:
        raise LocalError("Windows không cho xem các cổng đang dùng.") from exc
    if _server and _server.server_port in wanted:
        return Plan("", lambda: serve(Match("421", "", "green", "off", {}), _ctx))
    if ours & set(owners):
        raise LocalError(f"Cổng {owners[next(iter(ours & set(owners)))]} là của chính GlassAgent nên mình không dừng.")
    if not owners:
        return Plan("", lambda: f"Cổng {wanted[0]} đang trống." if len(wanted) == 1 else "Không có máy chủ nào đang chạy ở các cổng hay dùng.")

    def name(pid: int) -> str:
        try:
            return psutil.Process(pid).name()
        except psutil.Error:
            return f"tiến trình {pid}"
    named = {pid: f"{name(pid)} ở cổng {port}" for pid, port in owners.items()}

    def do() -> str:
        for pid in owners:
            windows.kill(pid)
        return f"Đã dừng {', '.join(named.values())}."
    return Plan(f"Dừng {', '.join(named.values())}. Việc chưa lưu trong tiến trình đó sẽ mất.", do)


# ---------- giả lập trong trình duyệt ----------
_held: Dict[str, "concurrent.futures.Future[None]"] = {}  # Chrome bỏ giả lập ngay khi đóng kết nối, nên phải giữ kết nối mở


async def _hold(address: str, method: str, params: Dict[str, Any], ready: "concurrent.futures.Future[None]") -> None:
    try:
        async with websockets.connect(address, max_size=16 * 1024 * 1024) as line:
            await line.send(json.dumps({"id": 1, "method": method, "params": params}))
            async for raw in line:
                said = json.loads(raw)
                if said.get("id") == 1 and not ready.done():
                    if "error" in said:
                        raise OSError(said["error"].get("message", "Chrome từ chối"))
                    ready.set_result(None)
    except (OSError, websockets.WebSocketException) as exc:
        if not ready.done():
            ready.set_exception(LocalError(f"Chrome không giả lập được: {exc}"))


def _emulate(ctx: Context, name: str, method: str, params: Dict[str, Any]) -> None:
    tab = page(ctx)
    _release(name)
    ready: "concurrent.futures.Future[None]" = concurrent.futures.Future()
    assert ctx.loop
    _held[name] = asyncio.run_coroutine_threadsafe(_hold(tab["webSocketDebuggerUrl"], method, params, ready), ctx.loop)
    ready.result(12)


def _release(name: str) -> bool:
    job = _held.pop(name, None)
    return bool(job and not job.done() and job.cancel())


@action("422")
def screen_size(m: Match, ctx: Context) -> str:
    if m.op == "off":
        return "Trình duyệt đã về khung bình thường." if _release("size") else "Trình duyệt đang ở khung bình thường rồi."
    wide, high = int(m.args["x"]), int(m.args["y"])
    _emulate(ctx, "size", "Emulation.setDeviceMetricsOverride", {"width": wide, "height": high, "deviceScaleFactor": 0, "mobile": wide < 1000})
    ctx.on_undo("Đổi khung trình duyệt", lambda: _release("size"))
    return f"Trang đang hiện trong khung {wide} x {high}. Nói \"trả trình duyệt về bình thường\" khi xong."


@action("429")
def dark_page(m: Match, ctx: Context) -> str:
    if m.op == "off":
        return "Đã bỏ giả lập nền tối." if _release("dark") else "Trình duyệt đang không giả lập nền tối."
    _emulate(ctx, "dark", "Emulation.setEmulatedMedia", {"features": [{"name": "prefers-color-scheme", "value": "dark"}]})
    ctx.on_undo("Giả lập nền tối", lambda: _release("dark"))
    return "Trang đang thấy máy ở chế độ tối. Trang nào không có giao diện tối thì sẽ không đổi."


@action("428")
def load_time(_m: Match, ctx: Context) -> str:
    raw = _js(ctx, page(ctx), "(()=>{const n=performance.getEntriesByType('navigation')[0];if(!n)return '';const r=performance.getEntriesByType('resource');"
              "return JSON.stringify({first:n.responseStart,dom:n.domContentLoadedEventEnd,load:n.loadEventEnd,count:r.length+1,"
              "bytes:r.reduce((s,x)=>s+(x.transferSize||0),n.transferSize||0),host:location.host})})()")
    box = json.loads(raw or "{}")
    if not box.get("load"):
        raise LocalError("Trang chưa tải xong nên chưa có số đo. Bạn chờ một chút rồi thử lại nhé.")

    def ms(key: str) -> str:
        return f"{calc.pretty(round(box[key]))} ms"
    return f"{box['host'] or 'Trang này'}: máy chủ trả lời sau {ms('first')}, đọc xong trang {ms('dom')}, tải xong {ms('load')}. Tải {box['count']} tệp, {files.size(box['bytes'])} qua mạng."


# ---------- màu, mã và chữ ----------
@action("424")
def contrast(m: Match, _ctx: Context) -> Reply:
    pair = [sums.read_color(m.args[name]) for name in ("hex", "hexb")]
    if not all(pair):
        raise LocalError("Mình cần hai mã màu dạng #1A73E8.")
    return Reply(sums.contrast(*pair), image=swatch(pair))  # type: ignore[arg-type]


VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"}
LOOSE = {"p", "li", "dt", "dd", "option", "optgroup", "tr", "td", "th", "thead", "tbody", "tfoot", "colgroup", "rp", "rt", "html", "head", "body"}  # HTML cho phép bỏ thẻ đóng


class _Tags(html.parser.HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.open: List[Tuple[str, int]] = []
        self.wrong: List[str] = []
        self.count = 0

    def handle_starttag(self, tag: str, _attrs: Any) -> None:
        self.count += 1
        if tag not in VOID:
            self.open.append((tag, self.getpos()[0]))

    def handle_startendtag(self, tag: str, _attrs: Any) -> None:
        self.count += 1

    def handle_endtag(self, tag: str) -> None:
        at = next((i for i in range(len(self.open) - 1, -1, -1) if self.open[i][0] == tag), -1)
        if at < 0:
            if tag not in VOID:
                self.wrong.append(f"dòng {self.getpos()[0]}: </{tag}> không có thẻ mở")
            return
        self.wrong += [f"dòng {line}: <{name}> chưa đóng" for name, line in self.open[at + 1:] if name not in LOOSE]
        del self.open[at:]

    def finish(self) -> List[str]:
        self.close()
        return self.wrong + [f"dòng {line}: <{name}> chưa đóng" for name, line in self.open if name not in LOOSE]


def check_syntax(content: str, name: str) -> str:
    if content.lstrip()[:1] in ("{", "[") or name.lower().endswith(".json"):
        try:
            box = json.loads(content)
        except ValueError as exc:
            where = f" ở dòng {exc.lineno}, cột {exc.colno}" if isinstance(exc, json.JSONDecodeError) else ""
            return f"{name} sai cú pháp JSON{where}."
        return f"{name} là JSON đúng cú pháp, " + (f"{calc.pretty(len(box))} {'mục' if isinstance(box, list) else 'khóa'} ngoài cùng." if isinstance(box, (list, dict)) else "một giá trị.")
    tags = _Tags()
    tags.feed(content)
    wrong = tags.finish()
    if not tags.count:
        raise LocalError("Đoạn này không giống JSON hay HTML.")
    if wrong:
        return f"{name} có {len(wrong)} chỗ cần xem lại:\n" + "\n".join(wrong[:10]) + ("\n…" if len(wrong) > 10 else "")
    return f"{name} có {calc.pretty(tags.count)} thẻ, đóng mở đủ cả."


@action("425")
def syntax(_m: Match, ctx: Context) -> str:
    try:
        chosen = [p for p in files.explorer()[1] if p.suffix.lower() in (".json", ".html", ".htm")]
    except LocalError:
        chosen = []
    if len(chosen) > 1:
        raise LocalError("Bạn chọn một tệp thôi nhé.")
    if chosen:
        try:
            return check_syntax(chosen[0].read_text(encoding="utf-8-sig"), f"\"{chosen[0].name}\"")
        except UnicodeDecodeError as exc:
            raise LocalError(f"\"{chosen[0].name}\" không lưu bằng mã UTF-8.") from exc
    return check_syntax(ctx.clips.read(), "Đoạn vừa copy")


@action("426")
def svg_link(_m: Match, ctx: Context) -> str:
    path = files.pick_one((".svg",), "tệp SVG")
    if path.stat().st_size > MAX_SVG:
        raise LocalError(f"\"{path.name}\" nặng quá {files.size(MAX_SVG)}, nhúng vào CSS sẽ làm trang chậm. Bạn dùng tệp riêng nhé.")
    code = " ".join(path.read_text(encoding="utf-8-sig").split()).replace('"', "'")
    link = "data:image/svg+xml," + quote(code, safe=" ='/:;,()!*-_.~")
    ctx.clips.write(f'url("{link}")', ctx, "Đổi SVG thành Data URI")
    return f"Đã chép \"{path.name}\" thành Data URI ({files.size(len(link))}), dán thẳng vào background-image trong CSS."


@action("427")
def sample_text(_m: Match, ctx: Context) -> str:
    ctx.clips.write(SAMPLE, ctx, "Tạo văn bản mẫu")
    return "Đã chép ba đoạn văn mẫu tiếng Việt, đủ dấu để thử phông chữ và bố cục."
