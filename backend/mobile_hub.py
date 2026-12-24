"""Nối chéo nhiều máy (iPhone, Android, PC) qua PC làm trung tâm, giao thức v2.

Điện thoại chỉ mở một kết nối tới PC. Gói có "to" khác "pc" được chuyển cho máy nhận, kèm "from" do PC điền.
Chi tiết gói tin: docs/giao-thuc-mobile-bridge.md mục 7.
"""
from __future__ import annotations

import asyncio
import time
from typing import TYPE_CHECKING, Any, Dict, List, Optional, Tuple

if TYPE_CHECKING:
    from mobile_bridge import MobileBridge, MobileClient

PC_ID = "pc"
ALL = "all"
# "local": chạy được lệnh có cờ `local` bằng bộ lệnh tại chỗ, không cần AI. "mcp": cho điện thoại gọi công cụ MCP đang nối trên PC.
PC_CAPS = ["agent", "playbooks", "files", "keys", "clipboard", "local", "mcp"]
KNOWN_CAPS = {"agent", "skills", "files", "keys", "clipboard", "local"}

# Loại gói được chuyển giữa các máy -> khả năng máy nhận phải có ("" = máy nào cũng nhận).
ROUTED: Dict[str, str] = {
    "agent_dispatch": "agent",
    "cmd_status": "",
    "clipboard_sync": "clipboard",
    "key_sync_request": "keys",
    "key_sync": "",
    "skill_list_request": "skills",
    "skill_list": "",
}
BROADCAST = {"agent_dispatch", "clipboard_sync"}
KEY_TYPES = {"key_sync_request", "key_sync"}

FINAL_STATES = {"done", "error", "rejected"}
CMD_STATES = FINAL_STATES | {"queued", "running", "approval", "paused"}
# Tiến độ gửi kèm khi lệnh chạy trên PC: số bước đã làm, tên bước, giây còn lại, giây cho phép, mã câu hỏi duyệt, có điều khiển từ xa được không, lý do tự dừng (red hoặc smart_stop), ảnh JPEG base64 của kết quả.
CMD_EXTRA = ("step", "action", "remaining", "limit", "ask", "control", "guard", "image")
CMD_ACTIONS = {"pause", "resume", "stop", "allow", "deny"}
CONTROL_ERRORS = {
    "insecure": "Chỉ duyệt và dừng từ xa được khi kết nối đã mã hóa. Hãy quét lại mã QR trên PC.",
    "unsupported": "PC không làm được thao tác này.",
    "gone": "Việc này đã xong hoặc đã được trả lời trên PC.",
}
MAX_STATUS_CHARS = 4000
MAX_CMD_ID = 64
STATUS_KEEP_SEC = 30 * 60
MAX_KEPT_STATUS = 200

ERRORS = {
    "offline": "Máy nhận không còn kết nối với PC.",
    "outdated": "Máy nhận đang dùng bản cũ. Hãy cập nhật app GlassAgent trên máy đó.",
    "unsupported": "Máy nhận không làm được việc này.",
    "insecure": "Chưa gửi được API key vì có máy chưa kết nối mã hóa. Hãy cập nhật app GlassAgent rồi kết nối lại.",
    "disabled": "PC đang tắt chuyển tiếp giữa các máy.",
}


class _Kept:
    def __init__(self, payload: Dict[str, Any], sender: Optional[Tuple[str, str]]) -> None:
        self.payload = payload
        self.sender = sender
        self.at = time.time()
        self.sent_ms = 0  # 0 = chưa gửi được lần nào


class Hub:
    def __init__(self, bridge: "MobileBridge") -> None:
        self.bridge = bridge
        # Trạng thái lệnh mới nhất mà máy ra lệnh chưa chắc đã nhận: (máy nhận, máy chạy, cmdId) -> gói.
        self._kept: Dict[Tuple[str, str, str], _Kept] = {}

    @property
    def enabled(self) -> bool:
        return bool(self.bridge.settings.get("allow_relay"))

    # ---------- danh sách máy ----------
    def peers_for(self, client: "MobileClient") -> Dict[str, Any]:
        pc = {
            "id": PC_ID, "name": self.bridge.pc_name(), "platform": "pc",
            "caps": PC_CAPS, "proto": 2, "secure": client.secure,
        }
        others = [c.peer() for c in self.bridge.clients.values() if c is not client] if self.enabled else []
        return {"self": client.id, "peers": [pc, *others]}

    async def send_peers(self) -> None:
        clients = [c for c in self.bridge.clients.values() if c.proto >= 2]
        await asyncio.gather(*(c.send("peer_list", self.peers_for(c)) for c in clients))

    # ---------- chuyển tiếp ----------
    def check(self, sender: "MobileClient", target: Optional["MobileClient"], cap: str, *, keys: bool = False) -> str:
        """Mã lỗi nếu không gửi được cho máy này; chuỗi rỗng nếu được."""
        if not self.enabled:
            return "disabled"
        if target is None:
            return "offline"
        if target.proto < 2:
            return "outdated"
        if cap and cap not in target.caps:
            return "unsupported"
        if keys and not (sender.secure and target.secure):
            return "insecure"
        return ""

    async def route(self, sender: "MobileClient", msg_type: str, to: str, payload: Dict[str, Any]) -> None:
        """Gói có "to" không phải PC."""
        if msg_type not in ROUTED or (to == ALL and msg_type not in BROADCAST):
            await self._fail(sender, to, msg_type, payload, "unsupported")
            return
        if msg_type == "cmd_status":
            await self.send_status(to, payload, sender)
            return
        cap = "local" if msg_type == "agent_dispatch" and payload.get("local") else ROUTED[msg_type]
        clients = self.bridge.clients
        if to == ALL:
            targets = [c for c in list(clients.values()) if c is not sender and not self.check(sender, c, cap)]
        else:
            target = clients.get(to)
            code = self.check(sender, target, cap, keys=msg_type in KEY_TYPES)
            if code or target is None:
                await self._fail(sender, to, msg_type, payload, code or "offline")
                return
            targets = [target]
        if msg_type == "clipboard_sync":
            payload = {**payload, "source": "pc"}  # app v1 chỉ nhận clipboard có source "pc"
        sent = await asyncio.gather(*(t.send(msg_type, payload, (sender.id, sender.device_name)) for t in targets))
        if to != ALL and not sent[0]:
            await self._fail(sender, to, msg_type, payload, "offline")

    async def share_clipboard(self, sender: "MobileClient", payload: Dict[str, Any]) -> None:
        """Clipboard từ một điện thoại tới mọi điện thoại khác, kể cả app v1 (vốn đã nhận clipboard của PC)."""
        if not self.enabled:
            return
        targets = [c for c in list(self.bridge.clients.values()) if c is not sender and (c.proto < 2 or "clipboard" in c.caps)]
        out = {"text": payload.get("text"), "timestamp": payload.get("timestamp") or int(time.time() * 1000), "source": "pc"}
        await asyncio.gather(*(c.send("clipboard_sync", out, (sender.id, sender.device_name)) for c in targets))

    async def _fail(self, sender: "MobileClient", to: str, msg_type: str, payload: Dict[str, Any], code: str) -> None:
        out = {"to": to, "type": msg_type, "code": code, "message": ERRORS[code]}
        if payload.get("cmdId"):
            out["cmdId"] = cmd_id(payload)
        await sender.send("route_error", out)

    # ---------- kết quả lệnh ----------
    async def send_status(self, to: str, payload: Dict[str, Any], runner: Optional["MobileClient"] = None) -> None:
        """Báo trạng thái một lệnh cho máy đã ra lệnh; máy đó đang mất kết nối thì giữ lại, nối lại sẽ gửi."""
        cid, state = cmd_id(payload), str(payload.get("state") or "")
        if not cid or state not in CMD_STATES:
            return
        clean = {"cmdId": cid, "state": state, "message": str(payload.get("message") or "")[:MAX_STATUS_CHARS]}
        if runner is None:
            clean.update({k: payload[k] for k in CMD_EXTRA if payload.get(k) not in (None, "")})
        key = (to, runner.id if runner else PC_ID, cid)
        self._kept.pop(key, None)
        self._kept[key] = _Kept(clean, (runner.id, runner.device_name) if runner else None)
        self._prune()
        client = self.bridge.clients.get(to)
        if client:
            await self._deliver(client, self._kept[key])

    @staticmethod
    async def _deliver(client: "MobileClient", kept: _Kept) -> None:
        sent_ms = int(time.time() * 1000)
        if await client.send("cmd_status", kept.payload, kept.sender):
            kept.sent_ms = sent_ms

    async def flush_status(self, client: "MobileClient") -> None:
        self._prune()
        for key, kept in list(self._kept.items()):
            if key[0] == client.id:
                await self._deliver(client, kept)

    def on_pong(self, client: "MobileClient", ts: int) -> None:
        """pong trả lời một ping gửi sau gói trạng thái: máy đó chắc chắn đã nhận trạng thái."""
        for key, kept in list(self._kept.items()):
            if key[0] == client.id and 0 < kept.sent_ms < ts:
                del self._kept[key]

    def _prune(self) -> None:
        old = time.time() - STATUS_KEEP_SEC
        for key in [k for k, v in self._kept.items() if v.at < old]:
            del self._kept[key]
        for key in list(self._kept)[: max(0, len(self._kept) - MAX_KEPT_STATUS)]:
            del self._kept[key]

    # ---------- ảnh, video ----------
    def file_targets(self, sender: Optional["MobileClient"], to: str) -> Tuple[bool, List["MobileClient"], str]:
        """Đọc "to" của /files/upload -> (có gửi cho PC không, các điện thoại nhận, mã lỗi của máy đầu tiên không nhận được)."""
        ids = [x.strip() for x in (to or PC_ID).split(",") if x.strip()] or [PC_ID]
        if ids == [PC_ID]:
            return True, [], ""
        if sender is None:
            return False, [], "offline"
        if ALL in ids:
            targets = [c for c in self.bridge.clients.values() if c is not sender and not self.check(sender, c, "files")]
            return bool(self.bridge.settings.get("receive_files")), targets, "" if self.enabled else "disabled"
        targets = []
        error = ""
        for pid in dict.fromkeys(ids):
            if pid in (PC_ID, sender.id):
                continue
            target = self.bridge.clients.get(pid)
            code = self.check(sender, target, "files")
            if target is not None and not code:
                targets.append(target)
            else:
                error = error or code
        return PC_ID in ids, targets, error


def cmd_id(payload: Dict[str, Any]) -> str:
    return str(payload.get("cmdId") or "")[:MAX_CMD_ID]
