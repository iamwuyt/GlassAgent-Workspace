"""Điện thoại xem và gọi công cụ MCP đang nối trên PC, qua kết nối đã mã hóa.

Gói mcp_list, mcp_call và mcp_result: docs/giao-thuc-mobile-bridge.md mục 7.12.
Tầng an toàn do PC quyết định. Công cụ Tầng Cam: PC trả về câu hỏi kèm mã dùng một lần, người dùng bấm Cho phép trên
điện thoại thì điện thoại gửi lại đúng lượt gọi đó cùng mã. Tầng Đỏ không bao giờ chạy.
"""
from __future__ import annotations

import json
import secrets
import time
from typing import Any, Dict, List, Tuple

from mcp.client import McpError
from mcp.registry import McpRegistry, describe_call

ASK_SEC = 300.0
MAX_ASKS = 50
MAX_ARGS = 20_000
OFF = "PC đang tắt nhận lệnh từ điện thoại."
INSECURE = "Chỉ dùng được công cụ MCP của PC khi kết nối đã mã hóa. Hãy quét lại mã QR trên PC."


class McpOverLan:
    def __init__(self, registry: McpRegistry) -> None:
        self.registry = registry
        self._asks: Dict[str, Tuple[str, str, float]] = {}  # mã -> (máy hỏi, nội dung lượt gọi, hết hạn)

    def listing(self) -> Dict[str, Any]:
        """Máy chủ và công cụ dùng được, không có cấu hình hay mã truy cập nào."""
        servers: List[Dict[str, Any]] = [{"name": s["name"], "state": s["state"] if s["enabled"] else "off", "tools": []} for s in self.registry.public()]
        by_name = {s["name"]: s["tools"] for s in servers}
        for tool in self.registry.tools():
            by_name[tool["server"]].append({k: tool[k] for k in ("name", "description", "args", "tier")})
        return {"servers": servers}

    async def call(self, device_id: str, p: Dict[str, Any]) -> Dict[str, Any]:
        """Kết quả một lượt gọi: state là "done", "error", "ask" (cần người dùng cho phép) hoặc "red"."""
        reply = {"id": str(p.get("id") or "")[:64]}
        action = {"server": str(p.get("server") or ""), "tool": str(p.get("tool") or ""), "arguments": p.get("arguments") or {}}
        content = json.dumps(action, sort_keys=True, ensure_ascii=False)
        if len(content) > MAX_ARGS:
            return {**reply, "state": "error", "text": "Nội dung gửi cho công cụ dài quá."}
        problem = self.registry.problem_with(action)
        if problem:
            return {**reply, "state": "error", "text": problem}
        tier = self.registry.tier(action)
        if tier == "red":
            return {**reply, "state": "red", "text": "Công cụ này đụng tới tiền, mật khẩu hoặc quyền quản trị nên Lumi không được gọi."}
        if tier != "green" and not self._allowed(device_id, content, str(p.get("ask") or "")):
            return {**reply, "state": "ask", "ask": self._new_ask(device_id, content), "text": describe_call(action)}
        try:
            return {**reply, "state": "done", "text": await self.registry.call(action["server"], action["tool"], action["arguments"])}
        except McpError as exc:
            return {**reply, "state": "error", "text": str(exc)}

    def _new_ask(self, device_id: str, content: str) -> str:
        now = time.monotonic()
        self._asks = dict([(k, v) for k, v in self._asks.items() if v[2] > now][-MAX_ASKS + 1:])
        code = secrets.token_urlsafe(12)
        self._asks[code] = (device_id, content, now + ASK_SEC)
        return code

    def _allowed(self, device_id: str, content: str, code: str) -> bool:
        """Mã chỉ dùng một lần, cho đúng máy đã hỏi và đúng nội dung đã hiện cho người dùng xem."""
        asked = self._asks.pop(code, None)
        return asked is not None and asked[0] == device_id and asked[1] == content and asked[2] > time.monotonic()
