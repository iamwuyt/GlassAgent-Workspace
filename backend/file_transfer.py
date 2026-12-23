"""Chuyển ảnh và video hai chiều PC ⇄ điện thoại qua Wi-Fi (kiểu Xender).

WebSocket chỉ báo tin (file_push, file_cancel); dữ liệu đi bằng HTTP trên cùng cổng cầu nối
(mặc định 3777) nên không giới hạn dung lượng và không làm nghẽn clipboard/lệnh Agent.

  POST /files/upload?id=&name=&size=&to=   điện thoại -> PC và/hoặc máy khác, thân gói là byte của tệp
  GET  /files/download/{id}            PC -> điện thoại, hỗ trợ "Range: bytes=N-" để tải tiếp
  POST /files/status/{id}              điện thoại báo {state, message}

Mọi yêu cầu phải có header X-Glass-Token = mã ghép nối trong QR.
"""
from __future__ import annotations

import asyncio
import contextlib
import io
import os
import re
import secrets
import shutil
import time
import uuid
from pathlib import Path
from typing import TYPE_CHECKING, Any, Dict, List, Optional, Set, Tuple

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, StreamingResponse
from starlette.requests import ClientDisconnect

from mobile_hub import ERRORS

if TYPE_CHECKING:
    from mobile_bridge import MobileBridge, MobileClient

# Bảng riêng thay cho mimetypes: trên Windows mimetypes đọc Registry nên kết quả khác nhau giữa các máy.
MEDIA_TYPES: Dict[str, str] = {
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".gif": "image/gif",
    ".webp": "image/webp",
    ".bmp": "image/bmp",
    ".heic": "image/heic",
    ".heif": "image/heif",
    ".avif": "image/avif",
    ".tif": "image/tiff",
    ".tiff": "image/tiff",
    ".dng": "image/x-adobe-dng",
    ".mp4": "video/mp4",
    ".m4v": "video/x-m4v",
    ".mov": "video/quicktime",
    ".mkv": "video/x-matroska",
    ".webm": "video/webm",
    ".avi": "video/x-msvideo",
    ".3gp": "video/3gpp",
    ".mpg": "video/mpeg",
    ".mpeg": "video/mpeg",
    ".ts": "video/mp2ts",
    ".mts": "video/mp2ts",
    ".wmv": "video/x-ms-wmv",
    ".flv": "video/x-flv",
}

BLOCK = 1024 * 1024
EMIT_EVERY_SEC = 0.4
ACK_TIMEOUT_SEC = 20.0
MAX_HISTORY = 60
MAX_BATCH = 500
FREE_SPACE_MARGIN = 50 * 1024 * 1024
RELAY_KEEP_SEC = 600.0  # máy nhận bị lỗi còn ngần này thời gian để tải lại bản tạm
ACTIVE_STATES = {"sent", "waiting", "running", "saving"}

_ID = re.compile(r"^[A-Za-z0-9_-]{6,40}$")
_BAD_CHARS = re.compile(r'[<>:"/\\|?*\x00-\x1f\x7f]')
_RESERVED = re.compile(r"^(con|prn|aux|nul|com[0-9]|lpt[0-9])(\.|$)", re.IGNORECASE)


def media_type(name: str) -> str:
    """MIME của ảnh/video theo đuôi tệp; chuỗi rỗng nếu không phải ảnh/video."""
    return MEDIA_TYPES.get(Path(name).suffix.lower(), "")


def safe_name(raw: str) -> str:
    """Tên tệp an toàn trên Windows: bỏ đường dẫn, ký tự cấm, tên thiết bị; giữ tiếng Việt và đuôi tệp."""
    name = str(raw or "").replace("\\", "/").rsplit("/", 1)[-1]
    name = _BAD_CHARS.sub("_", name).strip(" .")
    if _RESERVED.match(name):
        name = "_" + name
    stem, ext = os.path.splitext(name)
    return f"{stem[:120].rstrip(' .') or 'tep'}{ext[:10]}"


def unique_path(folder: Path, name: str) -> Path:
    """Không bao giờ ghi đè tệp có sẵn: trùng tên thì thêm (1), (2)..."""
    target = folder / name
    stem, ext = os.path.splitext(name)
    i = 1
    while target.exists():
        target = folder / f"{stem} ({i}){ext}"
        i += 1
    return target


def parse_range(header: str, size: int) -> int:
    """Vị trí bắt đầu của "bytes=N-"; dạng khác coi như tải từ đầu. -1 nếu vượt quá tệp."""
    m = re.match(r"^bytes=(\d+)-$", (header or "").strip())
    if not m:
        return 0
    start = int(m.group(1))
    return start if start < size else -1


class Transfer:
    def __init__(self, tid: str, direction: str, name: str, size: int, device: str, device_id: str = "", path: str = "") -> None:
        self.id = tid
        self.direction = direction  # "in" = điện thoại -> PC, "out" = PC -> điện thoại
        self.name = name
        self.size = size
        self.done = 0
        self.state = "waiting"  # sent, waiting, running, saving, done, error, canceled
        self.error = ""
        self.device = device
        self.device_id = device_id
        self.path = path
        self.created_at = time.time()
        self.last_emit = 0.0
        # Tệp chuyển từ điện thoại này sang điện thoại khác qua PC.
        self.origin: Optional[Tuple[str, str, str]] = None  # (id lúc upload, id máy gửi, tên máy gửi)
        self.relay_to: List[str] = []  # tên các máy nhận, với tệp "in"
        self.reported = ""

    @property
    def active(self) -> bool:
        return self.state in ACTIVE_STATES

    def public(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "direction": self.direction,
            "name": self.name,
            "size": self.size,
            "done": self.done,
            "state": self.state,
            "error": self.error,
            "device": self.device,
            "kind": media_type(self.name).split("/")[0],
            "path": self.path,
            "created_at": self.created_at,
            "from_name": self.origin[2] if self.origin else "",
            "relay_to": self.relay_to,
        }


class _Canceled(Exception):
    pass


class FileTransfers:
    def __init__(self, bridge: "MobileBridge") -> None:
        self.bridge = bridge
        self.items: Dict[str, Transfer] = {}
        self._relays: Dict[str, List[Transfer]] = {}  # tệp tạm -> các lượt gửi còn cần nó
        self._tasks: Set[asyncio.Task] = set()

    def _spawn(self, coro: Any) -> None:
        task = asyncio.create_task(coro)
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    # ---------- trạng thái ----------
    def receive_dir(self) -> Path:
        custom = str(self.bridge.settings.get("receive_dir") or "").strip()
        return Path(custom) if custom else Path.home() / "Downloads" / "GlassAgent"

    def public(self) -> Dict[str, Any]:
        return {
            "receive_dir": str(self.receive_dir()),
            "receive_files": bool(self.bridge.settings.get("receive_files")),
            "transfers": [t.public() for t in reversed(list(self.items.values()))],
        }

    def _add(self, t: Transfer) -> None:
        self.items.pop(t.id, None)
        self.items[t.id] = t
        finished = [x.id for x in self.items.values() if not x.active]
        for tid in finished[: max(0, len(self.items) - MAX_HISTORY)]:
            self.items.pop(tid, None)

    async def _emit(self, t: Transfer, force: bool = True) -> None:
        now = time.time()
        if not force and now - t.last_emit < EMIT_EVERY_SEC:
            return
        t.last_emit = now
        with contextlib.suppress(Exception):
            await self.bridge.emit({"type": "mobile_file", "transfer": t.public()})

    async def _set(self, t: Transfer, state: str, error: str = "") -> None:
        t.state = state
        t.error = error
        self._settled(t)
        await self._emit(t)

    def clear_finished(self) -> None:
        self.items = {k: t for k, t in self.items.items() if t.active}

    # ---------- PC -> điện thoại ----------
    async def send_paths(self, paths: List[str], client: "MobileClient") -> Dict[str, Any]:
        sent: List[Dict[str, Any]] = []
        rejected: List[Dict[str, str]] = []
        for raw in paths[:MAX_BATCH]:
            p = Path(str(raw))
            mime = media_type(p.name)
            try:
                size = p.stat().st_size if p.is_file() else -1
            except OSError:
                size = -1
            if size < 0:
                rejected.append({"name": p.name, "reason": "Không đọc được tệp"})
                continue
            if not mime:
                rejected.append({"name": p.name, "reason": "Không phải ảnh hoặc video"})
                continue
            if size == 0:
                rejected.append({"name": p.name, "reason": "Tệp rỗng"})
                continue
            t = Transfer(uuid.uuid4().hex, "out", p.name, size, client.device_name, client.id, str(p))
            t.state = "sent"
            self._add(t)
            if await self._offer(t, client):
                sent.append(t.public())
            else:
                rejected.append({"name": p.name, "reason": t.error})
        for raw in paths[MAX_BATCH:]:
            rejected.append({"name": Path(str(raw)).name, "reason": f"Mỗi lần gửi tối đa {MAX_BATCH} tệp"})
        if sent:
            self._spawn(self._watch_ack([x["id"] for x in sent]))
        return {"ok": bool(sent), "sent": sent, "rejected": rejected}

    async def _offer(self, t: Transfer, client: "MobileClient") -> bool:
        """Mời một điện thoại tải tệp."""
        payload = {"id": t.id, "name": t.name, "size": t.size, "mime": media_type(t.name), "url": f"/files/download/{t.id}"}
        if await client.send("file_push", payload, t.origin[1:] if t.origin else None):
            await self._emit(t)
            return True
        await self._set(t, "error", "Không gửi được tới điện thoại")
        return False

    # ---------- điện thoại -> điện thoại khác ----------
    def relay_dir(self) -> Path:
        return self.bridge.data_dir / "relay"

    async def _relay(self, src: Transfer, path: Path, targets: List["MobileClient"], temporary: bool) -> List[str]:
        """Phát tệp vừa nhận cho từng máy; bản tạm được xóa khi mọi máy đã xong."""
        items: List[Transfer] = []
        for client in targets:
            t = Transfer(uuid.uuid4().hex, "out", src.name, src.size, client.device_name, client.id, str(path))
            t.state = "sent"
            t.origin = (src.id, src.device_id, src.device)
            items.append(t)
            self._add(t)
        if temporary:
            self._relays[str(path)] = items
        await asyncio.gather(*(self._offer(t, client) for t, client in zip(items, targets)))
        self._spawn(self._watch_ack([t.id for t in items]))
        return [t.device_id for t in items]

    def _settled(self, t: Transfer) -> None:
        """Gọi mỗi khi trạng thái đổi: báo kết quả cho máy gửi và dọn bản tạm."""
        if t.origin is None or t.active or t.reported == t.state:
            return
        t.reported = t.state
        self._spawn(self._report_relay(t))
        siblings = self._relays.get(t.path)
        if siblings is None or any(x.active for x in siblings):
            return
        if any(x.state == "error" for x in siblings):
            self._spawn(self._drop_relay_later(t.path))
        else:
            self._drop_relay(t.path)

    async def _report_relay(self, t: Transfer) -> None:
        upload_id, sender_id, _ = t.origin or ("", "", "")
        client = self.bridge.clients.get(sender_id)
        if client:
            await client.send("file_status", {"id": upload_id, "to": t.device_id, "toName": t.device, "state": t.state, "message": t.error})

    def _drop_relay(self, path: str) -> None:
        self._relays.pop(path, None)
        self._remove(Path(path))

    async def _drop_relay_later(self, path: str) -> None:
        await asyncio.sleep(RELAY_KEEP_SEC)
        if not any(x.active for x in self._relays.get(path, [])):
            self._drop_relay(path)

    def clean_relay_dir(self) -> None:
        """Bản tạm không dùng lại được sau khi cầu nối khởi động lại."""
        self._relays.clear()
        shutil.rmtree(self.relay_dir(), ignore_errors=True)

    async def _watch_ack(self, ids: List[str]) -> None:
        """App điện thoại bản cũ chỉ ghi log khi nhận file_push, không bao giờ tải tệp."""
        await asyncio.sleep(ACK_TIMEOUT_SEC)
        for tid in ids:
            t = self.items.get(tid)
            if t and t.state == "sent":
                await self._set(t, "error", "Điện thoại không phản hồi. Hãy cập nhật app GlassAgent trên điện thoại.")

    async def cancel(self, tid: str) -> bool:
        t = self.items.get(tid)
        if t is None or not t.active:
            return False
        await self._set(t, "canceled")
        client = self.bridge.clients.get(t.device_id)
        if client:
            await client.send("file_cancel", {"id": tid})
        return True

    async def cancel_all(self) -> int:
        ids = [t.id for t in self.items.values() if t.active]
        for tid in ids:
            await self.cancel(tid)
        return len(ids)

    async def on_disconnect(self, client_id: str) -> None:
        # Tệp đang chạy ("running") có kết nối HTTP riêng, tự báo lỗi khi đứt.
        for t in list(self.items.values()):
            if t.device_id == client_id and t.direction == "out" and t.state in ("sent", "waiting", "saving"):
                await self._set(t, "error", "Điện thoại đã ngắt kết nối")

    async def shutdown(self) -> None:
        for task in list(self._tasks):
            task.cancel()
        self.clean_relay_dir()

    # ---------- HTTP cho điện thoại ----------
    def _client_for(self, request: Request) -> Optional["MobileClient"]:
        return self.bridge.clients.get(request.headers.get("X-Glass-Device", ""))

    def _authorized(self, request: Request) -> bool:
        tok = request.headers.get("X-Glass-Token", "")
        return bool(tok) and secrets.compare_digest(tok.encode("utf-8"), self.bridge.token.encode("utf-8"))

    def register(self, app: FastAPI) -> None:
        def fail(status: int, message: str) -> JSONResponse:
            return JSONResponse(status_code=status, content={"ok": False, "error": message})

        unauthorized = "Sai mã ghép nối. Hãy quét lại mã QR trên PC."

        @app.post("/files/upload")
        async def upload(request: Request):
            if not self._authorized(request):
                return fail(401, unauthorized)
            q = request.query_params
            client = self._client_for(request)
            for_pc, targets, code = self.bridge.hub.file_targets(client, q.get("to") or "")
            if not for_pc and not targets:
                return fail(409, ERRORS.get(code) or "Không có máy nào nhận được tệp này.")
            if for_pc and not self.bridge.settings.get("receive_files"):
                if not targets:
                    return fail(403, "PC đang tắt nhận ảnh, video từ điện thoại.")
                for_pc = False
            tid = q.get("id") or uuid.uuid4().hex
            name = safe_name(q.get("name") or "")
            try:
                size = int(q.get("size") or 0)
            except ValueError:
                size = 0
            if not _ID.match(tid):
                return fail(400, "Mã tệp không hợp lệ.")
            # Bản quét giấy tờ là PDF: chỉ máy tính nhận, điện thoại không có chỗ chứa PDF trong thư viện ảnh.
            if not media_type(name) and not (name.lower().endswith(".pdf") and for_pc and not targets):
                return fail(415, "Chỉ nhận ảnh, video và bản quét PDF.")
            old = self.items.get(tid)
            if old and (old.active or old.direction != "in"):
                return fail(409, "Tệp này đang được gửi.")
            folder = self.receive_dir() if for_pc else self.relay_dir()
            try:
                folder.mkdir(parents=True, exist_ok=True)
                free = shutil.disk_usage(folder).free
            except OSError as exc:
                return fail(500, f"Không mở được thư mục nhận {folder}: {exc.strerror or exc}")
            if size > 0 and free < size + FREE_SPACE_MARGIN:
                return fail(507, "Ổ đĩa PC không đủ chỗ trống.")
            t = Transfer(tid, "in", name, max(size, 0), client.device_name if client else "Điện thoại", client.id if client else "")
            t.state = "running"
            t.relay_to = [c.device_name for c in targets]
            self._add(t)
            await self._emit(t)
            return await self._receive(request, t, folder, fail, targets, for_pc)

        @app.get("/files/download/{tid}")
        async def download(tid: str, request: Request):
            if not self._authorized(request):
                return fail(401, unauthorized)
            t = self.items.get(tid)
            if t is None or t.direction != "out":
                return fail(404, "Không tìm thấy tệp.")
            if t.state == "canceled":
                return fail(410, "PC đã hủy gửi tệp này.")
            src = Path(t.path)
            try:
                size = src.stat().st_size
            except OSError:
                size = -1
            if size != t.size:
                await self._set(t, "error", "Tệp trên PC đã bị xóa hoặc thay đổi")
                return fail(410, t.error)
            start = parse_range(request.headers.get("Range", ""), size)
            if start < 0:
                return fail(416, "Vị trí tải tiếp không hợp lệ.")
            headers = {"Content-Length": str(size - start), "Accept-Ranges": "bytes"}
            if start:
                headers["Content-Range"] = f"bytes {start}-{size - 1}/{size}"
            return StreamingResponse(
                self._stream(t, src, start),
                status_code=206 if start else 200,
                media_type=media_type(t.name),
                headers=headers,
            )

        @app.post("/files/status/{tid}")
        async def status(tid: str, request: Request):
            if not self._authorized(request):
                return fail(401, unauthorized)
            t = self.items.get(tid)
            if t is None:
                return fail(404, "Không tìm thấy tệp.")
            try:
                body = await request.json()
            except ValueError:
                body = None
            body = body if isinstance(body, dict) else {}
            state = str(body.get("state") or "")
            allowed = {"waiting", "done", "error", "canceled"} if t.direction == "out" else {"canceled"}
            if state not in allowed:
                return fail(400, "Trạng thái không hợp lệ.")
            if t.state in ("done", "canceled") or (state == "waiting" and t.state != "sent"):
                return {"ok": True, "state": t.state}
            if state == "done":
                t.done = t.size
                await self.bridge._emit_log(f"Đã gửi {t.name} tới {t.device}")
            await self._set(t, state, str(body.get("message") or "")[:200] if state == "error" else "")
            return {"ok": True, "state": t.state}

    async def _receive(
        self, request: Request, t: Transfer, folder: Path, fail, targets: List["MobileClient"], for_pc: bool
    ) -> Any:
        """Ghi vào tệp .part rồi mới đổi tên, nên thư mục nhận không bao giờ có tệp dở dang mang tên thật."""
        part = folder / f".{t.id}.part"
        try:
            with open(part, "wb") as out:
                buf = bytearray()
                async for chunk in request.stream():
                    if t.state == "canceled":
                        raise _Canceled
                    buf += chunk
                    t.done += len(chunk)
                    if t.size and t.done > t.size:
                        raise ValueError("Tệp gửi lên dài hơn dung lượng đã báo")
                    if len(buf) >= BLOCK:
                        await asyncio.to_thread(out.write, bytes(buf))
                        buf.clear()
                    await self._emit(t, force=False)
                if buf:
                    await asyncio.to_thread(out.write, bytes(buf))
            if t.state == "canceled":
                raise _Canceled
            if t.done == 0 or (t.size and t.done != t.size):
                raise ValueError(f"Chỉ nhận được {t.done}/{t.size} byte")
            # Không có await giữa hai lệnh này nên hai tệp trùng tên không giẫm lên nhau.
            final = unique_path(folder, t.name)
            os.replace(part, final)
        except _Canceled:
            self._remove(part)
            return fail(409, "PC đã hủy nhận tệp này.")
        except ClientDisconnect:
            self._remove(part)
            if t.state != "canceled":
                await self._set(t, "error", "Điện thoại ngắt giữa chừng")
            return fail(400, "Mất kết nối giữa chừng.")
        except (OSError, ValueError) as exc:
            self._remove(part)
            await self._set(t, "error", f"Không lưu được: {getattr(exc, 'strerror', None) or exc}")
            return fail(500, t.error)
        except BaseException:  # server đang tắt
            self._remove(part)
            t.state, t.error = "error", "Cầu nối đã dừng"
            raise
        t.size = t.done
        if for_pc:
            t.path = str(final)
            t.name = final.name
        await self._set(t, "done")
        if for_pc:
            await self.bridge._emit_log(f"Đã nhận {t.name} từ {t.device}")
        relayed: List[str] = []
        if targets:
            relayed = await self._relay(t, final, targets, temporary=not for_pc)
            await self.bridge._emit_log(f"Chuyển {t.name} từ {t.device} sang {', '.join(t.relay_to)}")
        return {"ok": True, "id": t.id, "name": t.name, "size": t.size, "relayed": relayed}

    @staticmethod
    def _remove(path: Path) -> None:
        with contextlib.suppress(OSError):
            path.unlink()

    async def _stream(self, t: Transfer, src: Path, start: int):
        t.done = start
        await self._set(t, "running")
        finished = False
        try:
            with open(src, "rb") as f:
                f.seek(start)
                while t.done < t.size:
                    if t.state == "canceled":
                        return  # thiếu byte so với Content-Length nên điện thoại biết tệp chưa đủ
                    data = await asyncio.to_thread(f.read, min(BLOCK, t.size - t.done))
                    if not data:
                        return
                    yield data
                    t.done += len(data)
                    await self._emit(t, force=False)
            finished = True
        finally:
            if t.state == "running":
                # Điện thoại còn phải ghi vào thư viện ảnh rồi mới báo "done"; đứt giữa chừng thì nó tự tải tiếp.
                if finished:
                    t.state = "saving"
                elif t.device_id in self.bridge.clients:
                    t.state = "waiting"
                else:
                    t.state, t.error = "error", "Mất kết nối với điện thoại"
                t.last_emit = 0.0
                self._settled(t)
        await self._emit(t)

    # ---------- ảnh thu nhỏ cho giao diện PC ----------
    def thumbnail(self, tid: str) -> Optional[bytes]:
        t = self.items.get(tid)
        if t is None or not t.path or not media_type(t.name).startswith("image/"):
            return None
        try:
            from PIL import Image, ImageOps

            with Image.open(t.path) as im:
                im.draft("RGB", (320, 320))
                im = ImageOps.exif_transpose(im)
                im.thumbnail((160, 160))
                out = io.BytesIO()
                im.convert("RGB").save(out, "JPEG", quality=80)
                return out.getvalue()
        except Exception:
            return None  # HEIC/DNG... Pillow không đọc được: giao diện hiện biểu tượng
