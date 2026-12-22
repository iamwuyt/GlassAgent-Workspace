"""Cầu nối LAN giữa GlassAgent Desktop và app GlassAgent Android.

App Android (bridge/PcLanWebSocketClient.kt) quét mã QR chứa
{"host", "port", "token", "pcName"} rồi mở ws://host:port/mobile-bridge.

Mọi gói tin là JSON {"type": ..., "payload": {...}}.

Android -> PC: auth_hello, ping, pong, clipboard_sync, remote_voice_cmd,
               remote_camera_frame, skill_sync, key_sync_request, key_sync
PC -> Android: auth_ok, auth_error, ping, pong, clipboard_sync, skill_sync,
               agent_dispatch, file_push, file_cancel, key_sync_request, key_sync

Ảnh/video đi qua HTTP /files/* trên cùng cổng này (xem file_transfer.py).

Server này chạy riêng trên 0.0.0.0:3777 (mặc định) để điện thoại trong
cùng mạng Wi-Fi gọi được. API nội bộ ở 127.0.0.1:8765 vẫn chỉ nghe localhost.
"""
from __future__ import annotations

import asyncio
import contextlib
import io
import ipaddress
import json
import re
import secrets
import socket
import time
import uuid
from pathlib import Path
from typing import Any, Awaitable, Callable, Dict, List, Optional

from fastapi import FastAPI, WebSocket, WebSocketDisconnect

from file_transfer import FileTransfers

EmitFn = Callable[[Dict[str, Any]], Awaitable[None]]
StartAgentFn = Callable[[str], Awaitable[Dict[str, Any]]]
SkillHandlerFn = Callable[[Dict[str, Any]], Any]
HelloFramesFn = Callable[[], List[Dict[str, Any]]]
KeyExportFn = Callable[[], List[Dict[str, Any]]]
KeyImportFn = Callable[[List[Dict[str, Any]], str], Dict[str, Any]]

DEFAULT_PORT = 3777
AUTH_TIMEOUT_SEC = 10.0
SERVER_PING_SEC = 10.0
CLIPBOARD_POLL_SEC = 1.0
MAX_CLIPBOARD_CHARS = 100_000
MAX_CAMERA_B64 = 4 * 1024 * 1024
KEY_SYNC_TIMEOUT_SEC = 15.0

# Loại gói tin PC được phép chủ động gửi xuống điện thoại qua API nội bộ.
OUTBOUND_TYPES = {"clipboard_sync", "skill_sync", "agent_dispatch", "file_push", "playbook_list"}

DEFAULT_SETTINGS: Dict[str, Any] = {
    "enabled": True,
    "port": DEFAULT_PORT,
    "host": "",  # IP LAN in vào QR; để trống = tự chọn
    "pc_name": "",
    "sync_clipboard": True,
    "accept_voice_agent": True,
    "receive_files": True,
    "receive_dir": "",  # nơi lưu ảnh/video từ điện thoại; để trống = Downloads/GlassAgent
}


def _frame(msg_type: str, payload: Optional[Dict[str, Any]] = None) -> str:
    return json.dumps({"type": msg_type, "payload": payload or {}}, ensure_ascii=False)


def list_lan_ipv4() -> List[str]:
    """Liệt kê IPv4 LAN của máy, IP ra mạng chính đứng đầu."""
    found: List[str] = []
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            s.connect(("10.255.255.255", 1))  # không gửi gói nào, chỉ để hệ điều hành chọn card mạng
            found.append(s.getsockname()[0])
        finally:
            s.close()
    except Exception:
        pass
    try:
        import psutil  # type: ignore

        for addrs in psutil.net_if_addrs().values():
            for a in addrs:
                if a.family == socket.AF_INET:
                    found.append(a.address)
    except Exception:
        pass
    out: List[str] = []
    for ip in found:
        try:
            obj = ipaddress.ip_address(ip)
        except ValueError:
            continue
        if obj.is_loopback or obj.is_link_local or obj.is_unspecified:
            continue
        if ip not in out:
            out.append(ip)
    out.sort(key=lambda ip: 0 if ipaddress.ip_address(ip).is_private else 1)
    return out


def make_qr_svg(text: str) -> str:
    """Trả về SVG của mã QR, hoặc chuỗi rỗng nếu chưa cài thư viện qrcode."""
    try:
        import qrcode  # type: ignore
        import qrcode.image.svg  # type: ignore
    except Exception:
        return ""
    try:
        qr = qrcode.QRCode(border=2, error_correction=qrcode.constants.ERROR_CORRECT_M)
        qr.add_data(text)
        qr.make(fit=True)
        img = qr.make_image(image_factory=qrcode.image.svg.SvgPathImage)
        buf = io.BytesIO()
        img.save(buf)
        svg = buf.getvalue().decode("utf-8")
        svg = svg[svg.find("<svg"):]
        # Bỏ kích thước mm cố định để giao diện tự co giãn; nền trắng cho dễ quét.
        svg = re.sub(r'\s(width|height)="[^"]*"', "", svg, count=2)
        return svg.replace("<svg", '<svg width="100%" height="100%" style="background:#fff"', 1)
    except Exception:
        return ""


class _BridgeServer:
    """uvicorn.Server không chiếm tín hiệu Ctrl+C của server chính."""

    @staticmethod
    def build(app: FastAPI, host: str, port: int):
        import uvicorn

        class _Server(uvicorn.Server):
            def install_signal_handlers(self) -> None:  # uvicorn cũ
                return None

            @contextlib.contextmanager
            def capture_signals(self):  # uvicorn mới
                yield

        config = uvicorn.Config(app, host=host, port=port, log_config=None, lifespan="off", ws_max_size=16 * 1024 * 1024)
        return _Server(config)


DISCOVERY_MAGIC = b"GLASSAGENT_DISCOVER"


class _DiscoveryProtocol(asyncio.DatagramProtocol):
    """Trả lời gói UDP broadcast tìm PC trong mạng LAN (không lộ token)."""

    def __init__(self, bridge: "MobileBridge") -> None:
        self.bridge = bridge
        self.transport = None

    def connection_made(self, transport) -> None:
        self.transport = transport

    def datagram_received(self, data: bytes, addr) -> None:
        if not data.startswith(DISCOVERY_MAGIC) or self.transport is None:
            return
        reply = {
            "type": "discover_reply",
            "pcName": self.bridge.pc_name(),
            "port": self.bridge.port,
            "hosts": list_lan_ipv4(),
            "needsToken": True,
        }
        try:
            self.transport.sendto(json.dumps(reply, ensure_ascii=False).encode("utf-8"), addr)
        except Exception:
            pass


class MobileClient:
    def __init__(self, ws: WebSocket, info: Dict[str, Any], remote: str) -> None:
        self.id = uuid.uuid4().hex[:10]
        self.ws = ws
        self.device_name = str(info.get("deviceName") or "Android")[:80]
        self.android_version = str(info.get("androidVersion") or "")[:20]
        self.screen_ratio = info.get("screenRatio")
        self.remote = remote
        self.connected_at = time.time()
        self.last_seen = time.time()
        self.latency_ms: Optional[int] = None
        self.send_lock = asyncio.Lock()

    async def send(self, msg_type: str, payload: Optional[Dict[str, Any]] = None) -> bool:
        try:
            async with self.send_lock:
                await self.ws.send_text(_frame(msg_type, payload))
            return True
        except Exception:
            return False

    def public(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "device_name": self.device_name,
            "android_version": self.android_version,
            "screen_ratio": self.screen_ratio,
            "remote": self.remote,
            "connected_at": self.connected_at,
            "last_seen": self.last_seen,
            "latency_ms": self.latency_ms,
        }


class MobileBridge:
    def __init__(
        self,
        data_dir: Path,
        emit: EmitFn,
        start_agent: Optional[StartAgentFn] = None,
        skill_handler: Optional[SkillHandlerFn] = None,
        hello_frames: Optional[HelloFramesFn] = None,
        key_export: Optional[KeyExportFn] = None,
        key_import: Optional[KeyImportFn] = None,
    ) -> None:
        self.data_dir = Path(data_dir)
        self.emit = emit
        self.start_agent = start_agent
        self.skill_handler = skill_handler
        self.hello_frames = hello_frames
        self.key_export = key_export
        self.key_import = key_import
        # Yêu cầu lấy key đang chờ điện thoại trả lời (theo id điện thoại).
        self._key_waiters: Dict[str, asyncio.Future] = {}
        self.settings_file = self.data_dir / "mobile_bridge.json"
        self.settings: Dict[str, Any] = dict(DEFAULT_SETTINGS)
        self.token = ""
        self._load()

        self.clients: Dict[str, MobileClient] = {}
        self.running = False
        self.error = ""
        self._server = None
        self._server_task: Optional[asyncio.Task] = None
        self._clip_task: Optional[asyncio.Task] = None
        self._discovery = None
        self._last_clip_text: Optional[str] = None
        self.latest_camera: Optional[Dict[str, Any]] = None
        self._last_camera_emit = 0.0
        self.files = FileTransfers(self)
        self.app = self._build_app()

    # ---------- cấu hình ----------
    def _load(self) -> None:
        raw: Dict[str, Any] = {}
        try:
            if self.settings_file.exists():
                raw = json.loads(self.settings_file.read_text(encoding="utf-8"))
        except Exception:
            raw = {}
        for k in DEFAULT_SETTINGS:
            if k in raw:
                self.settings[k] = raw[k]
        tok = str(raw.get("token") or "").strip()
        if len(tok) < 16:
            tok = secrets.token_urlsafe(24)
        self.token = tok
        self._save()

    def _save(self) -> None:
        try:
            self.data_dir.mkdir(parents=True, exist_ok=True)
            data = dict(self.settings)
            data["token"] = self.token
            self.settings_file.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        except Exception:
            pass

    @property
    def port(self) -> int:
        try:
            p = int(self.settings.get("port") or DEFAULT_PORT)
        except Exception:
            p = DEFAULT_PORT
        return p if 1 <= p <= 65535 else DEFAULT_PORT

    def pc_name(self) -> str:
        name = str(self.settings.get("pc_name") or "").strip()
        return name or socket.gethostname() or "GlassAgent PC"

    def pairing(self) -> Dict[str, Any]:
        hosts = list_lan_ipv4()
        host = str(self.settings.get("host") or "").strip()
        if not host or host not in hosts:
            host = hosts[0] if hosts else ""
        # "hosts" giống Xender: điện thoại thử lần lượt mọi IP của PC (Wi-Fi, LAN dây, hotspot).
        qr = {"host": host, "port": self.port, "token": self.token, "pcName": self.pc_name(), "hosts": hosts}
        qr_json = json.dumps(qr, ensure_ascii=False, separators=(",", ":"))
        return {"hosts": hosts, "host": host, "qr": qr, "qr_json": qr_json, "qr_svg": make_qr_svg(qr_json) if host else ""}

    def status(self) -> Dict[str, Any]:
        pub = {k: v for k, v in self.settings.items()}
        return {
            "running": self.running,
            "error": self.error,
            "discovery_port": self.port + 1 if self._discovery is not None else None,
            "port": self.port,
            "pc_name": self.pc_name(),
            "settings": pub,
            "clients": [c.public() for c in self.clients.values()],
            "camera": {"ts": self.latest_camera["ts"], "device_id": self.latest_camera["device_id"]} if self.latest_camera else None,
            **self.pairing(),
        }

    async def update_settings(self, patch: Dict[str, Any]) -> Dict[str, Any]:
        old_port = self.port
        old_enabled = bool(self.settings.get("enabled"))
        for k, v in patch.items():
            if k in DEFAULT_SETTINGS and v is not None:
                self.settings[k] = v
        self._save()
        if bool(self.settings.get("enabled")) != old_enabled or self.port != old_port:
            await self.stop()
            if self.settings.get("enabled"):
                await self.start()
        await self._emit_status()
        return self.status()

    async def regenerate_token(self) -> Dict[str, Any]:
        self.token = secrets.token_urlsafe(24)
        self._save()
        for c in list(self.clients.values()):
            with contextlib.suppress(Exception):
                await c.ws.close(code=4401)
        self.clients.clear()
        await self._emit_status()
        return self.status()

    # ---------- vòng đời server ----------
    async def start(self) -> None:
        if self.running or not self.settings.get("enabled"):
            return
        self.error = ""
        # Thử bind trước để báo lỗi rõ ràng khi cổng đã bị chiếm.
        try:
            probe = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            probe.bind(("0.0.0.0", self.port))
            probe.close()
        except OSError as exc:
            self.error = f"Không mở được cổng {self.port}: {exc}"
            return
        self._server = _BridgeServer.build(self.app, "0.0.0.0", self.port)
        self._server_task = asyncio.create_task(self._serve())
        self._clip_task = asyncio.create_task(self._clipboard_loop())
        self.running = True
        try:
            loop = asyncio.get_running_loop()
            self._discovery, _ = await loop.create_datagram_endpoint(
                lambda: _DiscoveryProtocol(self), local_addr=("0.0.0.0", self.port + 1), allow_broadcast=True
            )
        except Exception:
            self._discovery = None  # tìm tự động là tuỳ chọn; QR vẫn dùng được

    async def _serve(self) -> None:
        try:
            await self._server.serve()
        except BaseException as exc:  # uvicorn gọi sys.exit khi bind lỗi
            if not isinstance(exc, asyncio.CancelledError):
                self.error = f"Cầu nối điện thoại dừng: {exc}"
        finally:
            self.running = False

    async def stop(self) -> None:
        for c in list(self.clients.values()):
            with contextlib.suppress(Exception):
                await c.ws.close(code=1001)
        self.clients.clear()
        await self.files.shutdown()
        if self._clip_task:
            self._clip_task.cancel()
            self._clip_task = None
        if self._discovery is not None:
            with contextlib.suppress(Exception):
                self._discovery.close()
            self._discovery = None
        if self._server is not None:
            self._server.should_exit = True
        if self._server_task:
            with contextlib.suppress(Exception):
                await asyncio.wait_for(self._server_task, timeout=5)
        self._server = None
        self._server_task = None
        self.running = False

    # ---------- gửi xuống điện thoại ----------
    async def send(self, msg_type: str, payload: Dict[str, Any], device_id: Optional[str] = None) -> int:
        if msg_type not in OUTBOUND_TYPES and msg_type not in ("ping", "pong"):
            raise ValueError(f"Loại gói tin không được phép: {msg_type}")
        targets = [self.clients[device_id]] if device_id and device_id in self.clients else list(self.clients.values())
        if device_id and device_id not in self.clients:
            return 0
        if msg_type in ("clipboard_sync", "skill_sync", "playbook_list"):
            payload = {**payload, "source": payload.get("source") or "pc"}
        sent = 0
        for c in targets:
            if await c.send(msg_type, payload):
                sent += 1
        return sent

    # ---------- đồng bộ API key ----------
    async def request_keys(self, device_id: Optional[str] = None, timeout: float = KEY_SYNC_TIMEOUT_SEC) -> Dict[str, Any]:
        """PC bấm đồng bộ: lấy key của điện thoại, chỉ thêm key chưa có."""
        if not self.key_import:
            return {"ok": False, "error": "Bản này chưa hỗ trợ đồng bộ key."}
        if device_id:
            client = self.clients.get(device_id)
        else:
            client = next(iter(self.clients.values()), None)
        if client is None:
            return {"ok": False, "error": "Chưa có điện thoại nào kết nối."}
        old = self._key_waiters.pop(client.id, None)
        if old and not old.done():
            old.cancel()
        fut: asyncio.Future = asyncio.get_running_loop().create_future()
        self._key_waiters[client.id] = fut
        try:
            if not await client.send("key_sync_request", {"from": "pc"}):
                return {"ok": False, "error": "Không gửi được yêu cầu tới điện thoại."}
            try:
                payload = await asyncio.wait_for(fut, timeout=timeout)
            except asyncio.TimeoutError:
                return {"ok": False, "error": "Điện thoại không trả lời. Hãy cập nhật app GlassAgent trên điện thoại lên bản mới nhất."}
        finally:
            if self._key_waiters.get(client.id) is fut:
                self._key_waiters.pop(client.id, None)
        if payload.get("refused"):
            return {"ok": False, "error": str(payload.get("message") or "Điện thoại đang tắt đồng bộ API Key.")}
        try:
            result = self.key_import(payload.get("keys") or [], client.device_name)
        except Exception as exc:
            return {"ok": False, "error": f"Lỗi khi lưu key: {str(exc)[:200]}"}
        result = dict(result or {})
        result["device"] = client.device_name
        await self._emit_log(f"Lấy key từ {client.device_name}: thêm {result.get('added', 0)}, bỏ qua {result.get('skipped', 0)} key trùng")
        with contextlib.suppress(Exception):
            await self.emit({"type": "mobile_keys", "device": client.device_name, "direction": "phone_to_pc", "result": {k: v for k, v in result.items() if k != "added_keys"}})
        return result

    async def _emit_status(self) -> None:
        with contextlib.suppress(Exception):
            await self.emit({"type": "mobile_status", "clients": [c.public() for c in self.clients.values()], "running": self.running})

    # ---------- clipboard PC -> Android ----------
    @staticmethod
    def _read_clipboard() -> Optional[str]:
        try:
            import pyperclip  # type: ignore

            return pyperclip.paste()
        except Exception:
            return None

    @staticmethod
    def _write_clipboard(text: str) -> bool:
        try:
            import pyperclip  # type: ignore

            pyperclip.copy(text)
            return True
        except Exception:
            return False

    async def _clipboard_loop(self) -> None:
        try:
            while True:
                await asyncio.sleep(CLIPBOARD_POLL_SEC)
                if not self.clients or not self.settings.get("sync_clipboard"):
                    continue
                text = await asyncio.to_thread(self._read_clipboard)
                if text is None:
                    continue
                if self._last_clip_text is None:
                    self._last_clip_text = text  # lần đầu chỉ ghi nhớ, không đẩy nội dung cũ
                    continue
                if text == self._last_clip_text or not text.strip():
                    continue
                self._last_clip_text = text
                if len(text) > MAX_CLIPBOARD_CHARS:
                    continue
                await self.send("clipboard_sync", {"text": text, "timestamp": int(time.time() * 1000), "source": "pc"})
        except asyncio.CancelledError:
            pass

    # ---------- WebSocket ----------
    def _build_app(self) -> FastAPI:
        app = FastAPI(title="GlassAgent Mobile Bridge", docs_url=None, redoc_url=None, openapi_url=None)

        @app.get("/")
        async def root() -> Dict[str, Any]:
            return {"ok": True, "service": "glassagent-mobile-bridge"}

        @app.websocket("/mobile-bridge")
        async def mobile_ws(websocket: WebSocket) -> None:
            await self._handle_socket(websocket)

        self.files.register(app)
        return app

    async def _handle_socket(self, ws: WebSocket) -> None:
        await ws.accept()
        remote = f"{ws.client.host}:{ws.client.port}" if ws.client else ""
        try:
            first = await asyncio.wait_for(ws.receive_text(), timeout=AUTH_TIMEOUT_SEC)
            msg = json.loads(first)
        except Exception:
            with contextlib.suppress(Exception):
                await ws.close(code=4400)
            return
        payload = msg.get("payload") if isinstance(msg, dict) else None
        payload = payload if isinstance(payload, dict) else {}
        tok = str(payload.get("token") or "")
        if msg.get("type") != "auth_hello" or not tok or not secrets.compare_digest(tok, self.token):
            with contextlib.suppress(Exception):
                await ws.send_text(_frame("auth_error", {"message": "Sai mã ghép nối. Hãy quét lại mã QR trên PC."}))
                await ws.close(code=4401)
            await self._emit_log(f"Từ chối kết nối từ {remote}: sai mã ghép nối")
            return

        client = MobileClient(ws, payload, remote)
        self.clients[client.id] = client
        await client.send("auth_ok", {"pcName": self.pc_name(), "deviceId": client.id, "serverTime": int(time.time() * 1000)})
        if self.hello_frames:
            # Gói gửi ngay sau khi ghép nối, ví dụ danh sách quy trình PC (playbook_list).
            try:
                frames = await asyncio.to_thread(self.hello_frames)
            except Exception:
                frames = []
            for f in frames or []:
                if isinstance(f, dict) and f.get("type") in OUTBOUND_TYPES:
                    await client.send(str(f["type"]), f.get("payload") or {})
        await self._emit_log(f"Đã ghép nối {client.device_name} ({remote})")
        await self._emit_status()
        ping_task = asyncio.create_task(self._server_ping(client))
        try:
            while True:
                text = await ws.receive_text()
                client.last_seen = time.time()
                try:
                    data = json.loads(text)
                except Exception:
                    continue
                if not isinstance(data, dict):
                    continue
                p = data.get("payload")
                await self._dispatch(client, str(data.get("type") or ""), p if isinstance(p, dict) else {})
        except WebSocketDisconnect:
            pass
        except Exception:
            pass
        finally:
            ping_task.cancel()
            self.clients.pop(client.id, None)
            waiter = self._key_waiters.pop(client.id, None)
            if waiter is not None and not waiter.done():
                waiter.set_result({"refused": True, "message": "Điện thoại đã ngắt kết nối giữa chừng."})
            await self.files.on_disconnect(client.id)
            await self._emit_log(f"{client.device_name} đã ngắt kết nối")
            await self._emit_status()

    async def _server_ping(self, client: MobileClient) -> None:
        try:
            while True:
                await asyncio.sleep(SERVER_PING_SEC)
                if not await client.send("ping", {"ts": int(time.time() * 1000)}):
                    return
        except asyncio.CancelledError:
            pass

    async def _emit_log(self, text: str) -> None:
        with contextlib.suppress(Exception):
            await self.emit({"type": "mobile_log", "message": text, "ts": time.time()})

    async def _dispatch(self, client: MobileClient, msg_type: str, p: Dict[str, Any]) -> None:
        if msg_type == "ping":
            await client.send("pong", {"ts": p.get("ts", int(time.time() * 1000))})
        elif msg_type == "pong":
            try:
                ts = int(p.get("ts") or 0)
            except Exception:
                ts = 0
            if ts > 0:
                client.latency_ms = max(1, int(time.time() * 1000) - ts)
        elif msg_type == "clipboard_sync":
            if p.get("source", "android") == "pc":
                return
            text = str(p.get("text") or "")
            if not text or len(text) > MAX_CLIPBOARD_CHARS:
                return
            applied = False
            if self.settings.get("sync_clipboard"):
                self._last_clip_text = text  # tránh đẩy ngược lại điện thoại
                applied = await asyncio.to_thread(self._write_clipboard, text)
            await self.emit({"type": "mobile_clipboard", "device": client.device_name, "text": text[:2000], "applied": applied})
        elif msg_type == "remote_voice_cmd":
            transcript = str(p.get("transcript") or "").strip()
            if not transcript:
                return
            started: Dict[str, Any] = {"ok": False, "reason": "Đang tắt nhận lệnh giọng nói từ điện thoại"}
            if p.get("target", "agent") == "agent" and self.settings.get("accept_voice_agent") and self.start_agent:
                started = await self.start_agent(transcript)
            await self.emit({"type": "mobile_voice", "device": client.device_name, "transcript": transcript, "started": started})
        elif msg_type == "remote_camera_frame":
            b64 = str(p.get("jpegBase64") or "")
            if not b64 or len(b64) > MAX_CAMERA_B64:
                return
            now = time.time()
            self.latest_camera = {"jpegBase64": b64, "ts": now, "device_id": client.id, "device": client.device_name}
            if now - self._last_camera_emit >= 1.0:
                self._last_camera_emit = now
                await self.emit({"type": "mobile_camera_frame", "device": client.device_name, "ts": now})
        elif msg_type == "skill_sync":
            if p.get("source") == "pc":
                return
            skill = p.get("skill") if isinstance(p.get("skill"), dict) else p
            result: Any = None
            if self.skill_handler:
                try:
                    result = await asyncio.to_thread(self.skill_handler, p)
                except Exception as exc:
                    result = {"ok": False, "error": str(exc)[:200]}
            await self.emit({"type": "mobile_skill", "device": client.device_name, "skill": skill, "result": result})
        elif msg_type == "key_sync_request":
            # Điện thoại bấm đồng bộ: gửi key của PC xuống, điện thoại tự thêm key chưa có.
            if not self.key_export:
                await client.send("key_sync", {"source": "pc", "refused": True, "message": "PC chưa hỗ trợ đồng bộ key."})
                return
            try:
                keys = self.key_export()
            except Exception:
                keys = []
            await client.send("key_sync", {"source": "pc", "keys": keys})
            await self._emit_log(f"{client.device_name} lấy {len(keys)} key API từ PC")
            with contextlib.suppress(Exception):
                await self.emit({"type": "mobile_keys", "device": client.device_name, "direction": "pc_to_phone", "result": {"sent": len(keys)}})
        elif msg_type == "key_sync":
            # Chỉ nhận key khi PC đã hỏi (bấm đồng bộ); gói tự gửi đến bị bỏ qua.
            fut = self._key_waiters.get(client.id)
            if fut is not None and not fut.done():
                fut.set_result(p)
        elif msg_type == "auth_hello":
            await client.send("auth_ok", {"pcName": self.pc_name(), "deviceId": client.id})
