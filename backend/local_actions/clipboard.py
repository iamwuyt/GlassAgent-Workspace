"""Nhóm 4: sửa nhanh đoạn chữ vừa copy và lịch sử clipboard."""
from __future__ import annotations

import asyncio
import base64
import io
import sys
import threading
from collections import deque
from typing import Any, Awaitable, Callable, Deque, List, Optional

from . import files, text, windows
from .registry import Context, LocalError, Reply, action
from .router import Match

KEEP = 10
MAX_CHARS = 200_000
MAX_QR = 1200
POLL_SEC = 0.7


class History:
    """10 đoạn chữ vừa copy, chỉ nằm trong bộ nhớ và mất khi tắt app. Bỏ qua mật khẩu do trình quản lý mật khẩu copy."""

    def __init__(self) -> None:
        self._items: Deque[str] = deque(maxlen=KEEP)
        self._lock = threading.Lock()
        self._task: Optional[asyncio.Task] = None

    def items(self) -> List[str]:
        """Đoạn mới nhất đứng đầu."""
        with self._lock:
            return list(self._items)

    def add(self, copied: str) -> bool:
        if not copied.strip() or len(copied) > MAX_CHARS:
            return False
        with self._lock:
            if copied in self._items:
                self._items.remove(copied)
            self._items.appendleft(copied)
        return True

    def forget(self, copied: Optional[str] = None) -> None:
        """Quên một đoạn, hoặc quên hết."""
        with self._lock:
            if copied is None:
                self._items.clear()
            elif copied in self._items:
                self._items.remove(copied)

    def read(self) -> str:
        copied = windows.read_clipboard()
        if not copied.strip():
            raise LocalError("Clipboard chưa có chữ nào. Bạn copy đoạn cần làm rồi ra lệnh lại nhé.")
        return copied

    def write(self, new: str, ctx: Context, label: str) -> None:
        old = windows.read_clipboard()
        windows.write_clipboard(new)
        self.add(new)
        if old:
            ctx.on_undo(label, lambda: windows.write_clipboard(old))

    def _look(self, last: int) -> tuple[int, Optional[str]]:
        serial = windows.clipboard_serial()
        if serial == last or windows.clipboard_secret():
            return serial, None
        copied = windows.read_clipboard()
        return serial, copied if copied not in self.items()[:1] and self.add(copied) else None

    async def _loop(self, on_copy: Callable[[List[List[str]]], Awaitable[None]]) -> None:
        serial = await asyncio.to_thread(windows.clipboard_serial)  # nội dung có từ trước khi mở app thì không tính
        while True:
            await asyncio.sleep(POLL_SEC)
            try:
                serial, copied = await asyncio.to_thread(self._look, serial)
                if copied:
                    await on_copy(text.suggest(copied))
            except OSError:  # phần mềm khác đang giữ clipboard, nhịp sau đọc lại
                pass

    def start(self, on_copy: Callable[[List[List[str]]], Awaitable[None]]) -> None:
        if sys.platform == "win32":
            self._task = asyncio.create_task(self._loop(on_copy))

    def stop(self) -> None:
        if self._task:
            self._task.cancel()


def _short(copied: str, limit: int = 160) -> str:
    line = " ".join(copied.split())
    return line if len(line) <= limit else line[:limit - 1] + "…"


def _swap(ctx: Context, label: str, change: Callable[[str], str], done: str, same: str) -> str:
    old = ctx.clips.read()
    new = change(old)
    if new == old:
        return same
    ctx.clips.write(new, ctx, label)
    return f"{done}\n{_short(new)}"


@action("31")
def unformat(_m: Match, ctx: Context) -> str:
    # Ghi lại dạng chữ thuần làm mất phông, màu và nền kể cả khi chữ không đổi.
    ctx.clips.write(text.plain(ctx.clips.read()), ctx, "Bỏ định dạng")
    return "Đã bỏ định dạng, bạn dán là ra chữ thuần."


@action("32")
def recase(m: Match, ctx: Context) -> str:
    name = {"upper": "CHỮ HOA", "lower": "chữ thường", "title": "Hoa Chữ Cái Đầu"}[m.op]
    return _swap(ctx, "Đổi chữ hoa, chữ thường", lambda t: text.recase(t, m.op), f"Đã đổi sang {name}, sẵn sàng để dán:", f"Đoạn vừa copy đã là {name} rồi.")


@action("33")
def tidy(_m: Match, ctx: Context) -> str:
    return _swap(ctx, "Xóa dòng trống", text.tidy, "Đã xóa dòng trống và khoảng trắng thừa, sẵn sàng để dán:", "Đoạn vừa copy đã gọn rồi.")


@action("34")
def count(_m: Match, ctx: Context) -> str:
    c = text.count(ctx.clips.read())
    return f"Đoạn vừa copy có {c['words']} từ, {c['chars']} ký tự ({c['solid']} nếu không tính khoảng trắng) và {c['lines']} dòng."


@action("35")
def ampersand(_m: Match, ctx: Context) -> str:
    return _swap(ctx, "Đổi & thành và", text.ampersand, "Đã đổi & thành và, sẵn sàng để dán:", "Đoạn vừa copy không có dấu & nào.")


@action("36")
def clean_links(_m: Match, ctx: Context) -> str:
    if not text.links(ctx.clips.read()):
        raise LocalError("Đoạn vừa copy không có link nào.")
    return _swap(ctx, "Bỏ mã theo dõi khỏi link", text.clean_links, "Đã bỏ mã theo dõi, sẵn sàng để dán:", "Link này không có mã theo dõi nào.")


@action("37")
def qr(_m: Match, ctx: Context) -> Reply:
    import qrcode

    copied = ctx.clips.read().strip()
    if len(copied) > MAX_QR:
        raise LocalError(f"Đoạn vừa copy dài quá, mã QR chỉ chứa gọn được khoảng {MAX_QR} ký tự.")
    code = qrcode.QRCode(box_size=10, border=4)
    code.add_data(copied.encode())
    out = io.BytesIO()
    code.make_image().get_image().convert("RGB").save(out, "JPEG", quality=92)
    return Reply(f"Mã QR của: {_short(copied)}", image=base64.b64encode(out.getvalue()).decode())


@action("38")
def note(_m: Match, ctx: Context) -> str:
    copied = ctx.clips.read()
    path = files.free_name(files.home() / f"Ghi chú {files.stamp()}.txt")
    path.write_text(copied, encoding="utf-8")
    ctx.on_undo("Lưu clipboard thành ghi chú", path.unlink)
    return f"Đã lưu vào {path}"


@action("39")
def merge(_m: Match, ctx: Context) -> str:
    parts: List[Any] = ctx.clips.items()[:3]
    if len(parts) < 2:
        raise LocalError("Mình cần ít nhất hai đoạn bạn copy kể từ lúc mở GlassAgent. Copy thêm rồi ra lệnh lại nhé.")
    ctx.clips.write("\n".join(part.strip("\r\n") for part in reversed(parts)), ctx, "Ghép các đoạn vừa copy")
    return f"Đã ghép {len(parts)} đoạn vừa copy theo đúng thứ tự, sẵn sàng để dán."


@action("40")
def history(m: Match, ctx: Context) -> str:
    found = ctx.clips.items()
    if not found:
        return "Chưa có đoạn nào kể từ lúc mở GlassAgent. Lịch sử chỉ nằm trong bộ nhớ và tự mất khi tắt app."
    if m.op == "pick":
        number = int(float(m.args["n"]))
        if not 1 <= number <= len(found):
            raise LocalError(f"Lịch sử đang có {len(found)} mục.")
        ctx.clips.write(found[number - 1], ctx, "Chép lại từ lịch sử")
        return f"Đã chép lại, sẵn sàng để dán:\n{_short(found[number - 1])}"
    return "Các đoạn vừa copy:\n" + "\n".join(f"{i}. {_short(t, 90)}" for i, t in enumerate(found, 1)) + "\nGõ \"chép lại mục 2\" để lấy lại đoạn bạn cần."
