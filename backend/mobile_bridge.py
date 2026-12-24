"""Cầu nối LAN giữa GlassAgent Desktop và app GlassAgent trên Android, iPhone.

App Android (bridge/PcLanWebSocketClient.kt) quét mã QR chứa
{"host", "port", "token", "pcName"} rồi mở ws://host:port/mobile-bridge.

Mọi gói tin là JSON {"type": ..., "payload": {...}}.

Android -> PC: auth_hello, ping, pong, clipboard_sync, remote_voice_cmd,
               remote_camera_frame, skill_sync, key_sync_request, key_sync, cmd_control, notice,
               mcp_list_request, mcp_call
PC -> Android: auth_ok, auth_error, ping, pong, clipboard_sync, skill_sync,
               agent_dispatch, file_push, file_cancel, key_sync_request, key_sync,
               mcp_list, mcp_result

Ảnh/video đi qua HTTP /files/* trên cùng cổng này (xem file_transfer.py).

Giao thức v2: nhiều máy cùng nối và ra lệnh cho nhau qua PC (mobile_hub.py), cùng nội dung được
mở thêm ở cổng+2 qua TLS (mobile_tls.py). API key chỉ đi qua TLS.

Server này chạy riêng trên 0.0.0.0:3777 (mặc định) để điện thoại trong
cùng mạng Wi-Fi gọi được. API nội bộ ở 127.0.0.1:8765 vẫn chỉ nghe localhost.
"""
from __future__ import annotations

import asyncio
import contextlib
import hashlib
import io
import ipaddress
import json
import re
import secrets
import socket
import time
import uuid
from pathlib import Path
from typing import Any, Awaitable, Callable, Dict, List, Optional, Set, Tuple

from fastapi import FastAPI, WebSocket, WebSocketDisconnect

import lan_doctor
from file_transfer import FileTransfers
from local_actions.windows import clipboard_secret
from bug_report import BugReports
from mobile_hub import ALL, CMD_ACTIONS, CONTROL_ERRORS, FINAL_STATES, KNOWN_CAPS, PC_ID, Hub, cmd_id
from mcp.registry import McpRegistry
from mobile_mcp import INSECURE as MCP_INSECURE, OFF as MCP_OFF, McpOverLan
from mobile_tls import TlsIdentity, ensure_identity

EmitFn = Callable[[Dict[str, Any]], Awaitable[None]]
StatusFn = Callable[..., Awaitable[None]]  # (state, message, **tiến độ) của cmd_status, xem CMD_EXTRA trong mobile_hub.py
StartAgentFn = Callable[..., Awaitable[Dict[str, Any]]]
ControlAgentFn = Callable[[str, str], Awaitable[bool]]  # (session_id, action) -> còn việc để điều khiển hay không
PlaybookPromptFn = Callable[[str], Optional[str]]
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
SEND_TIMEOUT_SEC = 8.0
SPEED_PART, SPEED_PARTS = 256 * 1024, 16  # gói thử băng thông, đủ nhỏ để iPhone nhận được
PIN_TTL_SEC = 600.0
PIN_MAX_TRIES = 5
CLOSE_REPLACED = 4409
INSECURE_KEYS = "Kết nối này chưa mã hóa nên không gửi API key. Hãy cập nhật app GlassAgent trên điện thoại rồi kết nối lại."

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
    "phone_notices": False,  # hiện thông báo của điện thoại lên góc màn hình PC
    "allow_relay": True,  # các điện thoại ra lệnh, gửi tệp, clipboard, key cho nhau qua PC
}


def _frame(msg_type: str, payload: Optional[Dict[str, Any]] = None, sender: Optional[Tuple[str, str]] = None) -> str:
    frame: Dict[str, Any] = {"type": msg_type, "payload": payload or {}}
    if sender:
        frame["from"], frame["fromName"] = sender
    return json.dumps(frame, ensure_ascii=False)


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


def card_address(ips: Optional[List[str]] = None) -> str:
    """Địa chỉ MAC của card đang nối mạng nhà, để điện thoại đánh thức máy từ xa. Chuỗi rỗng nếu không đọc được."""
    try:
        import psutil  # type: ignore

        cards = psutil.net_if_addrs().values()
    except Exception:
        return ""
    for ip in (list_lan_ipv4() if ips is None else ips):
        for addrs in cards:
            if any(a.address == ip for a in addrs):
                mac = next((a.address for a in addrs if a.family == psutil.AF_LINK), "").replace("-", ":").upper()
                if re.fullmatch(r"(?:[0-9A-F]{2}:){5}[0-9A-F]{2}", mac) and mac != "00:00:00:00:00:00":
                    return mac
    return ""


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


def _clip_ok(p: Dict[str, Any]) -> bool:
    text = p.get("text")
    return p.get("source") != "pc" and isinstance(text, str) and 0 < len(text) <= MAX_CLIPBOARD_CHARS


class _BridgeServer:
    """uvicorn.Server không chiếm tín hiệu Ctrl+C của server chính."""

    @staticmethod
    def build(app: FastAPI, host: str, port: int, tls: Optional[TlsIdentity] = None):
        import uvicorn

        class _Server(uvicorn.Server):
            def install_signal_handlers(self) -> None:  # uvicorn cũ
                return None

            @contextlib.contextmanager
            def capture_signals(self):  # uvicorn mới
                yield

        config = uvicorn.Config(
            app, host=host, port=port, log_config=None, lifespan="off", ws_max_size=16 * 1024 * 1024,
            proxy_headers=False,  # scheme phải đúng là của kết nối thật, không theo header X-Forwarded-Proto
            ssl_certfile=tls.cert_file if tls else None, ssl_keyfile=tls.key_file if tls else None,
        )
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
        if self.bridge.tls_port:
            reply["tlsPort"] = self.bridge.tls_port
        try:
            self.transport.sendto(json.dumps(reply, ensure_ascii=False).encode("utf-8"), addr)
        except Exception:
            pass


class MobileClient:
    def __init__(self, ws: WebSocket, info: Dict[str, Any], remote: str) -> None:
        # Máy v2 gửi deviceKey cố định nên id giữ nguyên qua các lần kết nối lại.
        key = str(info.get("deviceKey") or "")
        self.id = hashlib.sha256(key.encode("utf-8")).hexdigest()[:10] if 8 <= len(key) <= 128 else uuid.uuid4().hex[:10]
        self.ws = ws
        self.platform = "ios" if info.get("platform") == "ios" else "android"
        self.device_name = str(info.get("deviceName") or ("iPhone" if self.platform == "ios" else "Android"))[:80]
        self.android_version = str(info.get("osVersion") or info.get("androidVersion") or "")[:20]
        self.proto = 2 if isinstance(info.get("proto"), int) and info["proto"] >= 2 else 1
        caps = info.get("caps") if self.proto >= 2 else None
        self.caps = [c for c in caps if isinstance(c, str) and c in KNOWN_CAPS] if isinstance(caps, list) else []
        self.secure = getattr(ws, "url", None) is not None and ws.url.scheme == "wss"
        self.screen_ratio = info.get("screenRatio")
        self.remote = remote
        self.connected_at = time.time()
        self.last_seen = time.time()
        self.latency_ms: Optional[int] = None
        self.send_lock = asyncio.Lock()

    async def send(self, msg_type: str, payload: Optional[Dict[str, Any]] = None, sender: Optional[Tuple[str, str]] = None) -> bool:
        """[sender] = (id, tên) của máy gửi khi PC chuyển tiếp. Máy treo không được giữ chân các máy khác."""
        try:
            await asyncio.wait_for(self._send(_frame(msg_type, payload, sender)), SEND_TIMEOUT_SEC)
            return True
        except Exception:
            return False

    async def _send(self, text: str) -> None:
        async with self.send_lock:
            await self.ws.send_text(text)

    def peer(self) -> Dict[str, Any]:
        """Thông tin máy này cho các máy khác (gói peer_list)."""
        return {
            "id": self.id, "name": self.device_name, "platform": self.platform, "osVersion": self.android_version,
            "caps": self.caps, "proto": self.proto, "secure": self.secure,
        }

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
            "platform": self.platform,
            "proto": self.proto,
            "caps": self.caps,
            "secure": self.secure,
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
        playbook_prompt: Optional[PlaybookPromptFn] = None,
        control_agent: Optional[ControlAgentFn] = None,
        knows_local: Optional[Callable[[str], bool]] = None,
        bug_reports: Optional[BugReports] = None,
        mcp: Optional[McpRegistry] = None,
    ) -> None:
        self.mcp = McpOverLan(mcp) if mcp else None
        self.data_dir = Path(data_dir)
        self.emit = emit
        self.start_agent = start_agent
        self.skill_handler = skill_handler
        self.hello_frames = hello_frames
        self.key_export = key_export
        self.key_import = key_import
        self.playbook_prompt = playbook_prompt
        self.control_agent = control_agent
        self.bug_reports = bug_reports  # mã truy cập kho góp ý đi kèm lúc đồng bộ key
        self.knows_local = knows_local  # câu lệnh có trong bộ lệnh tại chỗ của PC không
        # Lệnh PC đang chạy hộ điện thoại: (id điện thoại, cmdId) -> phiên và câu hỏi duyệt đang chờ.
        self._commands: Dict[Tuple[str, str], Dict[str, str]] = {}
        # Yêu cầu lấy key đang chờ điện thoại trả lời (theo id điện thoại).
        self._key_waiters: Dict[str, asyncio.Future] = {}
        self._answers: Dict[str, asyncio.Future] = {}  # mã lệnh -> câu trả lời đang chờ
        self._pongs: Dict[int, asyncio.Future] = {}  # mốc của gói đo băng thông
        self.quiet_until = 0.0  # tạm không hiện thông báo của điện thoại tới lúc này
        self.settings_file = self.data_dir / "mobile_bridge.json"
        self.settings: Dict[str, Any] = dict(DEFAULT_SETTINGS)
        self.token = ""
        self.last_phone: Dict[str, str] = {}  # tên và IP của điện thoại nối gần nhất, để nhận ra lệch dải mạng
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
        self._background: Set[asyncio.Task] = set()
        self._last_camera_emit = 0.0
        self.tls: Optional[TlsIdentity] = None
        self.tls_error = ""
        self._tls_server = None
        self._tls_task: Optional[asyncio.Task] = None
        self.pin: Optional[Dict[str, Any]] = None  # mã PIN nhập tay đang hiện trên màn hình PC
        self.hub = Hub(self)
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
        if isinstance(raw.get("last_phone"), dict):
            self.last_phone = {k: str(raw["last_phone"].get(k) or "")[:80] for k in ("name", "ip")}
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
            data["last_phone"] = self.last_phone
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

    @property
    def tls_port(self) -> Optional[int]:
        """Cổng TLS đang mở; None nếu không mở được."""
        return self.port + 2 if self._tls_server is not None else None

    def pc_name(self) -> str:
        name = str(self.settings.get("pc_name") or "").strip()
        return name or socket.gethostname() or "GlassAgent PC"

    def pairing(self) -> Dict[str, Any]:
        hosts = list_lan_ipv4()
        host = str(self.settings.get("host") or "").strip()
        if not host or host not in hosts:
            host = hosts[0] if hosts else ""
        # "hosts" giống Xender: điện thoại thử lần lượt mọi IP của PC (Wi-Fi, LAN dây, hotspot).
        qr = {"host": host, "port": self.port, "token": self.token, "pcName": self.pc_name(), "hosts": hosts, **self.tls_info()}
        qr_json = json.dumps(qr, ensure_ascii=False, separators=(",", ":"))
        return {"hosts": hosts, "host": host, "qr": qr, "qr_json": qr_json, "qr_svg": make_qr_svg(qr_json) if host else ""}

    def _remember(self, client: MobileClient) -> None:
        ip = lan_doctor.lan_address(client.remote)
        phone = {"name": client.device_name, "ip": ip}
        if ip and phone != self.last_phone:
            self.last_phone = phone
            self._save()

    def subnet(self) -> Dict[str, Any]:
        """Đang có điện thoại nối vào thì chắc chắn cùng mạng, không cần so."""
        pair = self.pairing()
        hosts = sorted(pair["hosts"], key=lambda h: h != pair["host"])
        return lan_doctor.subnet(hosts, None if self.clients else self.last_phone)

    # ---------- ghép nối bằng địa chỉ và mã PIN, khi không quét được QR ----------
    def new_pin(self) -> Dict[str, Any]:
        self.pin = {"code": f"{secrets.randbelow(1_000_000):06d}", "expires_at": time.time() + PIN_TTL_SEC, "tries": 0}
        return {"code": self.pin["code"], "expires_at": self.pin["expires_at"]}

    def live_pin(self) -> Optional[Dict[str, Any]]:
        if self.pin and time.time() >= self.pin["expires_at"]:
            self.pin = None
        return {"code": self.pin["code"], "expires_at": self.pin["expires_at"]} if self.pin else None

    async def _pair_by_pin(self, ws: WebSocket, code: str, device: str) -> None:
        """Đổi mã PIN lấy mã ghép nối đầy đủ. Mỗi PIN dùng một lần, sai 5 lần thì bỏ, chỉ nhận qua kết nối mã hóa."""
        async def refuse(text: str) -> None:
            await ws.send_text(_frame("auth_error", {"message": text}))
            await ws.close(code=4401)

        with contextlib.suppress(Exception):
            if ws.url.scheme != "wss":
                return await refuse("Mã PIN chỉ dùng được qua kết nối mã hóa. Hãy cập nhật app trên điện thoại.")
            if not self.live_pin():
                return await refuse("Mã PIN đã hết hạn. Bấm Tạo mã PIN trên PC để lấy mã mới.")
            if not secrets.compare_digest(re.sub(r"\D", "", code), self.pin["code"]):
                self.pin["tries"] += 1
                if self.pin["tries"] >= PIN_MAX_TRIES:
                    self.pin = None
                    return await refuse("Sai mã PIN quá nhiều lần. Bấm Tạo mã PIN trên PC để lấy mã mới.")
                return await refuse("Sai mã PIN. Hãy xem lại 6 số đang hiện trên PC.")
            self.pin = None
            await ws.send_text(_frame("pin_ok", self.pairing()["qr"]))
            await ws.close(code=1000)
            await self._emit_log(f"{device or 'Điện thoại'} đã ghép nối bằng mã PIN")
            await self._emit_status()

    def tls_info(self) -> Dict[str, Any]:
        return {"tlsPort": self.tls_port, "fp": self.tls.fingerprint} if self.tls and self.tls_port else {}

    def status(self) -> Dict[str, Any]:
        pub = {k: v for k, v in self.settings.items()}
        return {
            "running": self.running,
            "error": self.error,
            "discovery_port": self.port + 1 if self._discovery is not None else None,
            "port": self.port,
            "tls_port": self.tls_port,
            "tls_error": self.tls_error,
            "pc_name": self.pc_name(),
            "settings": pub,
            "pin": self.live_pin(),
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
        await self.hub.send_peers()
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
        self.files.clean_relay_dir()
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
        await self._start_tls()
        self._clip_task = asyncio.create_task(self._clipboard_loop())
        self.running = True
        try:
            loop = asyncio.get_running_loop()
            self._discovery, _ = await loop.create_datagram_endpoint(
                lambda: _DiscoveryProtocol(self), local_addr=("0.0.0.0", self.port + 1), allow_broadcast=True
            )
        except Exception:
            self._discovery = None  # tìm tự động là tuỳ chọn; QR vẫn dùng được

    async def _start_tls(self) -> None:
        """Mở thêm cổng TLS; lỗi thì app cũ vẫn dùng được cổng thường, chỉ không gửi được API key."""
        self.tls_error = ""
        port = self.port + 2
        try:
            self.tls = await asyncio.to_thread(ensure_identity, self.data_dir)
            with contextlib.closing(socket.socket(socket.AF_INET, socket.SOCK_STREAM)) as probe:
                probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                probe.bind(("0.0.0.0", port))
            self._tls_server = _BridgeServer.build(self.app, "0.0.0.0", port, self.tls)
        except Exception as exc:
            self.tls_error = f"Không mở được kết nối mã hóa ở cổng {port}: {exc}"
            return
        self._tls_task = asyncio.create_task(self._serve_tls(self._tls_server))

    async def _serve_tls(self, server: Any) -> None:
        try:
            await server.serve()
        except BaseException as exc:
            if not isinstance(exc, asyncio.CancelledError):
                self.tls_error = f"Kết nối mã hóa dừng: {exc}"
        finally:
            if self._tls_server is server:
                self._tls_server = None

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
        for server in (self._server, self._tls_server):
            if server is not None:
                server.should_exit = True
        for task in (self._server_task, self._tls_task):
            if task:
                with contextlib.suppress(Exception):
                    await asyncio.wait_for(task, timeout=5)
        self._server = self._tls_server = None
        self._server_task = self._tls_task = None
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
        elif msg_type == "agent_dispatch":
            payload = {**payload, "cmdId": payload.get("cmdId") or uuid.uuid4().hex}
        # Chỉ gửi cho máy làm được: iPhone không có Kĩ Năng auto click.
        need = {"agent_dispatch": "skills" if payload.get("skillId") else "agent", "skill_sync": "skills"}.get(msg_type)
        if payload.get("local"):  # app cũ không hiểu cờ này và sẽ đưa câu lệnh cho AI
            targets = [c for c in targets if "local" in c.caps]
        else:
            targets = [c for c in targets if not need or c.proto < 2 or need in c.caps]
        return sum(await asyncio.gather(*(c.send(msg_type, payload) for c in targets)))

    async def ask(self, prompt: str, timeout: float = 8.0) -> Dict[str, str]:
        """Nhờ các điện thoại chạy một lệnh tại chỗ rồi chờ câu trả lời: {tên máy: câu trả lời}. Máy trả lời chậm thì bỏ qua."""
        async def one(client: MobileClient) -> Optional[Tuple[str, str]]:
            code = uuid.uuid4().hex
            answer = self._answers[code] = asyncio.get_running_loop().create_future()
            try:
                if not await client.send("agent_dispatch", {"prompt": prompt, "local": True, "cmdId": code}):
                    return None
                return client.device_name, await asyncio.wait_for(answer, timeout)
            except asyncio.TimeoutError:
                return None
            finally:
                self._answers.pop(code, None)
        found = await asyncio.gather(*(one(c) for c in list(self.clients.values()) if "local" in c.caps))
        return dict(pair for pair in found if pair)

    async def speed(self, client: MobileClient, timeout: float = 25.0) -> Optional[float]:
        """Đo số byte mỗi giây tới một điện thoại bằng các gói ping có độn thêm chữ. None nếu máy không trả lời."""
        async def trip(parts: int, size: int) -> float:
            first = int(time.time() * 1000) * 1000  # khác mốc của ping thường nên không lẫn vào độ trễ
            waits = {first + i: asyncio.get_running_loop().create_future() for i in range(parts)}
            self._pongs.update(waits)
            started = time.perf_counter()
            try:
                for ts in waits:
                    if not await client.send("ping", {"ts": ts, "pad": "x" * size}):
                        raise asyncio.TimeoutError
                await asyncio.wait_for(asyncio.gather(*waits.values()), timeout)
                return time.perf_counter() - started
            finally:
                for ts in waits:
                    self._pongs.pop(ts, None)
        try:
            empty = await trip(1, 0)
            full = await trip(SPEED_PARTS, SPEED_PART)
        except asyncio.TimeoutError:
            return None
        return SPEED_PART * SPEED_PARTS / max(full - empty, 0.001)

    # ---------- đồng bộ API key ----------
    async def request_keys(self, device_id: Optional[str] = None, timeout: float = KEY_SYNC_TIMEOUT_SEC) -> Dict[str, Any]:
        """PC bấm đồng bộ: lấy key của điện thoại, chỉ thêm key chưa có."""
        if not self.key_import:
            return {"ok": False, "error": "Bản này chưa hỗ trợ đồng bộ key."}
        if device_id:
            client = self.clients.get(device_id)
        else:
            ready = [c for c in self.clients.values() if c.secure and "keys" in c.caps]
            client = next(iter(ready or self.clients.values()), None)
        if client is None:
            return {"ok": False, "error": "Chưa có điện thoại nào kết nối."}
        if not client.secure:
            return {"ok": False, "error": INSECURE_KEYS}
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
            if self.bug_reports:
                self.bug_reports.adopt(payload.get("bugReport"))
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

            return None if clipboard_secret() else pyperclip.paste()  # mật khẩu không được đồng bộ sang máy khác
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
        if isinstance(msg, dict) and msg.get("type") == "pin_hello":
            await self._pair_by_pin(ws, str(payload.get("pin") or ""), str(payload.get("deviceName") or "")[:80])
            return
        tok = str(payload.get("token") or "")
        if msg.get("type") != "auth_hello" or not tok or not secrets.compare_digest(tok, self.token):
            with contextlib.suppress(Exception):
                await ws.send_text(_frame("auth_error", {"message": "Sai mã ghép nối. Hãy quét lại mã QR trên PC."}))
                await ws.close(code=4401)
            await self._emit_log(f"Từ chối kết nối từ {remote}: sai mã ghép nối")
            return

        client = MobileClient(ws, payload, remote)
        old = self.clients.get(client.id)
        self.clients[client.id] = client
        self._remember(client)
        if old:
            # Máy cũ rớt mạng chưa kịp báo: thay ngay, đóng ở nền vì đường truyền cũ có thể đã chết.
            self._spawn(self._close_replaced(old))
        await client.send("auth_ok", self._auth_ok(client))
        if self.hello_frames:
            # Gói gửi ngay sau khi ghép nối, ví dụ danh sách quy trình PC (playbook_list).
            try:
                frames = await asyncio.to_thread(self.hello_frames)
            except Exception:
                frames = []
            for f in frames or []:
                if isinstance(f, dict) and f.get("type") in OUTBOUND_TYPES:
                    await client.send(str(f["type"]), f.get("payload") or {})
        await self.hub.send_peers()
        await self.hub.flush_status(client)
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
                p = p if isinstance(p, dict) else {}
                kind, to = str(data.get("type") or ""), str(data.get("to") or "")
                if to in ("", PC_ID) or (to == ALL and kind == "clipboard_sync"):
                    await self._dispatch(client, kind, p)
                    if kind == "clipboard_sync" and to != PC_ID and self.settings.get("sync_clipboard") and _clip_ok(p):
                        await self.hub.share_clipboard(client, p)
                else:
                    await self.hub.route(client, kind, to, p)
                    if to == ALL and kind == "agent_dispatch":
                        await self._dispatch(client, kind, p)
        except WebSocketDisconnect:
            pass
        except Exception:
            pass
        finally:
            ping_task.cancel()
            if self.clients.get(client.id) is not client:
                return  # đã có kết nối mới của cùng máy
            self.clients.pop(client.id, None)
            waiter = self._key_waiters.pop(client.id, None)
            if waiter is not None and not waiter.done():
                waiter.set_result({"refused": True, "message": "Điện thoại đã ngắt kết nối giữa chừng."})
            await self.files.on_disconnect(client.id)
            await self._emit_log(f"{client.device_name} đã ngắt kết nối")
            await self._emit_status()
            await self.hub.send_peers()

    def _auth_ok(self, client: MobileClient) -> Dict[str, Any]:
        return {
            "pcName": self.pc_name(), "deviceId": client.id, "serverTime": int(time.time() * 1000),
            "proto": 2, "secure": client.secure, "mac": card_address(), **self.tls_info(),
        }

    @staticmethod
    async def _close_replaced(old: MobileClient) -> None:
        with contextlib.suppress(Exception):
            await asyncio.wait_for(old.ws.close(code=CLOSE_REPLACED), timeout=5)

    def _spawn(self, coro: Any) -> None:
        task = asyncio.create_task(coro)
        self._background.add(task)
        task.add_done_callback(self._background.discard)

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
            waiting = self._pongs.get(ts)
            if waiting:
                if not waiting.done():
                    waiting.set_result(None)
            elif ts > 0:
                before, client.latency_ms = client.latency_ms, max(1, int(time.time() * 1000) - ts)
                if before is None or abs(before - client.latency_ms) >= 5:  # số nhích vài ms thì không cần báo lại
                    await self._emit_status()
                self.hub.on_pong(client, ts)
        elif msg_type == "clipboard_sync":
            if p.get("source", "android") == "pc":
                return
            if not _clip_ok(p):
                return
            text = str(p["text"])
            applied = False
            if self.settings.get("sync_clipboard"):
                self._last_clip_text = text  # tránh đẩy ngược lại điện thoại
                applied = await asyncio.to_thread(self._write_clipboard, text)
            await self.emit({"type": "mobile_clipboard", "device": client.device_name, "text": text[:2000], "applied": applied})
        elif msg_type == "remote_voice_cmd":
            transcript = str(p.get("transcript") or "").strip()
            if not transcript:
                return
            if p.get("target", "agent") == "agent":
                await self._run_command(client, transcript, p)
        elif msg_type == "agent_dispatch":
            # Lệnh v2 cho PC: câu lệnh, hoặc id quy trình trong playbook_list.
            prompt = str(p.get("prompt") or "").strip()
            if p.get("playbookId"):
                prompt = (self.playbook_prompt(str(p["playbookId"])) if self.playbook_prompt else None) or ""
                if not prompt:
                    await self.hub.send_status(client.id, {**p, "state": "rejected", "message": "PC không còn quy trình này."})
                    return
            if prompt:
                await self._run_command(client, prompt, p)
            else:
                await self.hub.send_status(client.id, {**p, "state": "rejected", "message": "Lệnh trống."})
        elif msg_type in ("mcp_list_request", "mcp_call"):
            self._spawn(self._mcp(client, msg_type, p))  # công cụ có thể chạy lâu, không được giữ chân các gói khác
        elif msg_type == "cmd_control":
            await self._control_command(client, p)
        elif msg_type == "cmd_status":
            answer = self._answers.get(cmd_id(p))
            if answer:
                if p.get("state") in FINAL_STATES and not answer.done():
                    answer.set_result(str(p.get("message") or "")[:2000])
                return
            # Kết quả lệnh do chính PC gửi xuống điện thoại.
            await self.emit({
                "type": "mobile_cmd_status", "device": client.device_name, "device_id": client.id,
                "cmd_id": cmd_id(p), "state": str(p.get("state") or ""), "message": str(p.get("message") or "")[:2000],
            })
        elif msg_type == "notice":
            if self.settings.get("phone_notices") and time.time() >= self.quiet_until:
                box = {key: str(p.get(key) or "").strip()[:limit] for key, limit in (("app", 60), ("title", 120), ("text", 400))}
                if box["title"] or box["text"]:
                    await self.emit({"type": "phone_notice", "device": client.device_name, **box})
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
            if not client.secure:
                await client.send("key_sync", {"source": "pc", "refused": True, "message": INSECURE_KEYS})
                return
            try:
                keys = self.key_export()
            except Exception:
                keys = []
            bug = self.bug_reports.share() if self.bug_reports else None
            await client.send("key_sync", {"source": "pc", "keys": keys, **({"bugReport": bug} if bug else {})})
            await self._emit_log(f"{client.device_name} lấy {len(keys)} key API từ PC")
            with contextlib.suppress(Exception):
                await self.emit({"type": "mobile_keys", "device": client.device_name, "direction": "pc_to_phone", "result": {"sent": len(keys)}})
        elif msg_type == "key_sync":
            # Chỉ nhận key khi PC đã hỏi (bấm đồng bộ); gói tự gửi đến bị bỏ qua.
            fut = self._key_waiters.get(client.id)
            if fut is not None and not fut.done():
                fut.set_result(p)
        elif msg_type == "auth_hello":
            await client.send("auth_ok", self._auth_ok(client))

    async def _run_command(self, client: MobileClient, prompt: str, p: Dict[str, Any]) -> None:
        """Chạy Agent PC theo lệnh từ điện thoại; có cmdId thì báo lại tiến độ và câu trả lời cuối."""
        on_status: Optional[StatusFn] = None
        cid, requester = cmd_id(p), client.id
        run = {"session": "", "ask": ""}
        if cid:
            self._commands[(requester, cid)] = run

            async def on_status(state: str, message: str = "", **extra: Any) -> None:
                run["ask"] = str(extra.get("ask") or "")
                if extra.get("image") and not client.secure:  # ảnh màn hình không đi qua kết nối chưa mã hóa
                    extra.pop("image")
                    message += " Ảnh chỉ gửi qua kết nối mã hóa, bạn quét lại mã QR trên máy tính để xem ảnh nhé."
                if state in FINAL_STATES:
                    self._commands.pop((requester, cid), None)
                elif self.control_agent and client.secure:
                    extra["control"] = True
                await self.hub.send_status(requester, {**extra, "cmdId": cid, "state": state, "message": message})

        started: Dict[str, Any] = {"ok": False, "reason": "PC đang tắt nhận lệnh từ điện thoại"}
        if p.get("local") and not (self.knows_local and self.knows_local(prompt)):
            started["reason"] = "PC không có lệnh này trong bộ lệnh tại máy."
        elif self.settings.get("accept_voice_agent") and self.start_agent:
            started = await self.start_agent(prompt, on_status, **({"sure": True} if p.get("local") else {}))
            run["session"] = str(started.get("session_id") or "")
        if on_status and not started.get("ok"):
            await on_status("rejected", str(started.get("reason") or "PC không nhận lệnh"))
        await self.emit({"type": "mobile_voice", "device": client.device_name, "transcript": prompt, "started": started})

    async def _mcp(self, client: MobileClient, msg_type: str, p: Dict[str, Any]) -> None:
        listing = msg_type == "mcp_list_request"
        refused = MCP_INSECURE if not client.secure else MCP_OFF if not (self.mcp and self.settings.get("accept_voice_agent")) else ""
        if refused:
            await client.send("mcp_list" if listing else "mcp_result", {"servers": [], "message": refused} if listing else {"id": str(p.get("id") or "")[:64], "state": "error", "text": refused})
        elif self.mcp and listing:
            await client.send("mcp_list", self.mcp.listing())
        elif self.mcp:
            reply = await self.mcp.call(client.id, p)
            await client.send("mcp_result", reply)
            if reply["state"] == "done":
                await self._emit_log(f"{client.device_name} dùng công cụ MCP {p.get('tool')}")

    async def _control_command(self, client: MobileClient, p: Dict[str, Any]) -> None:
        """Điện thoại tạm dừng, dừng hẳn hoặc duyệt lệnh do chính nó gửi. Chỉ qua kết nối mã hóa."""
        action, run = str(p.get("action") or ""), self._commands.get((client.id, cmd_id(p)))
        code = ""
        if not client.secure:
            code = "insecure"
        elif action not in CMD_ACTIONS or not self.control_agent:
            code = "unsupported"
        elif not run or not run["session"]:
            code = "gone"
        elif action in ("allow", "deny") and (not run["ask"] or str(p.get("ask") or "") != run["ask"]):
            code = "gone"  # câu hỏi đã được trả lời trên PC, hoặc PC đang hỏi việc khác
        elif not await self.control_agent(run["session"], action):
            code = "gone"
        if code:
            await client.send("route_error", {"to": PC_ID, "type": "cmd_control", "cmdId": cmd_id(p), "code": code, "message": CONTROL_ERRORS[code]})
        elif action in ("allow", "deny"):
            run["ask"] = ""  # mỗi câu hỏi chỉ được trả lời một lần

