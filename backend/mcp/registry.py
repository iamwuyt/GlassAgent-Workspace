"""Các máy chủ MCP đã nối: cấu hình, công cụ, gọi công cụ và tự mở lại khi máy chủ tắt.

Cấu hình nằm ở ~/.glassagent/mcp_servers.json theo khung `mcpServers` phổ biến, chép từ tài liệu MCP sang là chạy.
Mã truy cập (env, headers) được khóa bằng secret_box, không bao giờ đi vào câu hỏi gửi AI, khung chat, nhật ký hay điện thoại.
"""
from __future__ import annotations

import asyncio
import json
import os
import re
import shlex
from pathlib import Path
from typing import Any, Dict, List, Optional
from urllib.parse import urlsplit

import secret_box
from config_store import _atomic_write_json
from glass_home import glass_home

from .client import McpClient, McpError, McpLost
from .safety_adapter import GREEN, ORANGE, RED, tier_of, tier_of_call

RESULT_CHARS = 6000
SECRET_NAME = re.compile(r"KEY|TOKEN|SECRET|PASS|AUTH|COOKIE|CREDENTIAL|SESSION", re.I)
FIELDS = ("type", "command", "args", "env", "cwd", "url", "headers", "disabled", "askFirst")


def _split_args(args: Any) -> List[str]:
    if isinstance(args, str):  # bản cũ lưu tham số thành một dòng; posix=False để giữ dấu \ của đường dẫn Windows
        return [a.strip("\"'") for a in shlex.split(args, posix=False)]
    return [str(a) for a in args or []]


def clean_server(raw: Dict[str, Any]) -> Dict[str, Any]:
    """Đưa một mục cấu hình về đúng khung, báo McpError nếu thiếu cả lệnh lẫn địa chỉ."""
    cfg = {k: raw[k] for k in FIELDS if raw.get(k) not in (None, "", [], {})}
    url = raw.get("url") or raw.get("serverUrl") or raw.get("httpUrl")
    if url:
        cfg["url"] = str(url).strip()
        cfg["type"] = "sse" if raw.get("type") == "sse" else "http"
        parts = urlsplit(cfg["url"])
        if parts.scheme not in ("http", "https") or not parts.hostname:
            raise McpError("Địa chỉ máy chủ MCP phải bắt đầu bằng https://")
    elif raw.get("command"):
        cfg.pop("type", None)
        cfg["command"], cfg["args"] = str(raw["command"]).strip(), _split_args(raw.get("args"))
    else:
        raise McpError("Cấu hình MCP cần có “command” hoặc “url”.")
    for box in ("env", "headers"):
        if box in cfg:
            if not isinstance(cfg[box], dict):
                raise McpError(f"Mục “{box}” trong cấu hình MCP chưa đúng dạng.")
            cfg[box] = {str(k): str(v) for k, v in cfg[box].items()}
    cfg["askFirst"] = [str(t) for t in cfg.get("askFirst") or []] if isinstance(cfg.get("askFirst") or [], list) else []
    return cfg


def _clean_name(name: Any) -> str:
    return re.sub(r"[\s/]+", " ", str(name or "")).strip()[:40]


def parse_config(text: str) -> Dict[str, Dict[str, Any]]:
    """Đọc JSON chép từ tài liệu MCP: có hoặc không có khung mcpServers, hoặc chỉ một máy chủ."""
    raw = re.sub(r"^```(?:json)?\s*|\s*```$", "", text.strip())
    try:
        data = json.loads(raw)
    except ValueError:
        try:
            data = json.loads("{" + raw.strip().strip(",") + "}")  # nhiều tài liệu chỉ in phần ruột
        except ValueError:
            raise McpError("Nội dung dán vào chưa đúng dạng JSON.") from None
    if isinstance(data, dict):
        inner = data.get("mcpServers") or data.get("servers") or (data.get("mcp") or {}).get("servers") if isinstance(data.get("mcp") or {}, dict) else None
        data = inner or data
    if not isinstance(data, dict) or not data:
        raise McpError("Không thấy máy chủ MCP nào trong nội dung dán vào.")
    if "command" in data or "url" in data:
        name = data.get("name") or (urlsplit(str(data.get("url") or "")).hostname or "") or Path(str(data.get("command") or "mcp")).stem
        data = {name: data}
    found = {_clean_name(n): clean_server(c) for n, c in data.items() if isinstance(c, dict) and _clean_name(n)}
    if not found:
        raise McpError("Không thấy máy chủ MCP nào trong nội dung dán vào.")
    return found


def _change_secrets(cfg: Dict[str, Any], change: Any) -> Dict[str, Any]:
    return {**cfg, **{box: {k: change(v) for k, v in cfg[box].items()} for box in ("env", "headers") if cfg.get(box)}}


def result_text(result: Dict[str, Any]) -> str:
    """Kết quả của công cụ thành chữ cho AI đọc; ảnh và âm thanh chỉ ghi là có."""
    parts = []
    for item in result.get("content") or []:
        if not isinstance(item, dict):
            continue
        kind = item.get("type")
        if kind == "text":
            parts.append(str(item.get("text") or ""))
        elif kind == "resource":
            res = item.get("resource") or {}
            parts.append(str(res.get("text") or f"(tệp {res.get('uri', '')})"))
        elif kind == "resource_link":
            parts.append(f"(liên kết {item.get('name', '')}: {item.get('uri', '')})")
        elif kind in ("image", "audio"):
            parts.append("(ảnh)" if kind == "image" else "(âm thanh)")
    text = "\n".join(p for p in parts if p.strip())
    if not text and result.get("structuredContent") is not None:
        text = json.dumps(result["structuredContent"], ensure_ascii=False)
    return text or "(Xong, không có nội dung trả về)"


class _Server:
    def __init__(self, cfg: Dict[str, Any]) -> None:
        self.cfg = cfg
        self.client: Optional[McpClient] = None
        self.tools: List[Dict[str, Any]] = []
        self.state = "off" if cfg.get("disabled") else "idle"
        self.error = ""
        self.lock = asyncio.Lock()


class McpRegistry:
    def __init__(self, store: Any = None) -> None:
        self.path = glass_home() / "mcp_servers.json"
        self.problem = ""
        self._warming: set = set()
        self._servers = {name: _Server(cfg) for name, cfg in self._load().items()}
        old = (store.config.get("mcp_servers") or []) if store else []
        if old:  # bản cũ giữ MCP trong cấu hình chung, mã truy cập để chữ thường
            for raw in old:
                try:
                    self._servers.setdefault(_clean_name(raw.get("name")) or "mcp", _Server(clean_server({**raw, "disabled": raw.get("enabled") is False})))
                except (McpError, AttributeError):
                    continue
            self._save()
            store.set_mcp_servers([])

    # ---------- tệp cấu hình ----------
    def _load(self) -> Dict[str, Dict[str, Any]]:
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8-sig"))
        except FileNotFoundError:
            return {}
        except (OSError, ValueError):
            self.problem = f"Tệp {self.path.name} bị hỏng nên chưa đọc được máy chủ MCP nào."
            return {}
        found, open_secret = {}, False
        for name, cfg in ((raw.get("mcpServers") or {}) if isinstance(raw, dict) else {}).items():
            try:
                cfg = clean_server(cfg)
            except (McpError, AttributeError):
                continue
            open_secret |= secret_box.available() and any(v and not secret_box.locked(v) for box in ("env", "headers") for v in (cfg.get(box) or {}).values())
            found[_clean_name(name)] = _change_secrets(cfg, secret_box.unlock)
        if open_secret:  # người dùng tự dán tệp cấu hình: khóa mã truy cập lại ngay
            self._write(found)
        return found

    def _write(self, servers: Dict[str, Dict[str, Any]]) -> None:
        _atomic_write_json(self.path, {"mcpServers": {n: _change_secrets(c, secret_box.lock) for n, c in servers.items()}})

    def _save(self) -> None:
        if self.problem and self.path.exists():  # giữ lại tệp hỏng để người dùng tự cứu
            os.replace(self.path, self.path.with_suffix(".broken.json"))
        self.problem = ""
        self._write({n: s.cfg for n, s in self._servers.items()})

    # ---------- quản lý ----------
    def add(self, servers: Dict[str, Dict[str, Any]]) -> List[str]:
        """Thêm hoặc thay máy chủ cùng tên, rồi nối ở phía sau."""
        for name, cfg in servers.items():
            old = self._servers.get(name)
            self._servers[name] = _Server(cfg)
            if old:
                self._later(self._drop(old))
        self._save()
        self.warm(list(servers))
        return list(servers)

    async def update(self, name: str, *, enabled: Optional[bool] = None, tool: str = "", ask: Optional[bool] = None) -> None:
        server = self._get(name)
        if tool and ask is not None:
            server.cfg["askFirst"] = [*(t for t in server.cfg["askFirst"] if t != tool), *([tool] if ask else [])]
        if enabled is not None:
            server.cfg["disabled"] = not enabled
            if enabled:
                self.warm([name])
            else:
                await self._drop(server)
                server.state, server.error = "off", ""
        self._save()

    async def remove(self, name: str) -> None:
        await self._drop(self._get(name))
        del self._servers[name]
        self._save()

    def export(self, with_secrets: bool) -> List[Dict[str, Any]]:
        """Cho bản sao lưu; không kèm mã truy cập trừ khi người dùng chọn kèm key."""
        return [{"name": n, **(s.cfg if with_secrets else {k: v for k, v in s.cfg.items() if k not in ("env", "headers")})} for n, s in self._servers.items()]

    def restore(self, servers: List[Dict[str, Any]]) -> int:
        fresh = {}
        for raw in servers:
            name = _clean_name(raw.get("name")) if isinstance(raw, dict) else ""
            if name and name not in self._servers:
                try:
                    fresh[name] = clean_server({**raw, "disabled": raw.get("disabled") or raw.get("enabled") is False})
                except McpError:
                    continue
        if fresh:
            self.add(fresh)
        return len(fresh)

    def _get(self, name: str) -> _Server:
        server = self._servers.get(name) or next((s for n, s in self._servers.items() if n.lower() == str(name).strip().lower()), None)
        if not server:
            raise McpError(f"Không có máy chủ MCP nào tên “{name}”.")
        return server

    # ---------- xem ----------
    def public(self) -> List[Dict[str, Any]]:
        """Cho màn hình Cài đặt và điện thoại: không có giá trị env, headers, tham số hay phần sau dấu ? của địa chỉ."""
        return [{
            "name": name, "kind": "http" if s.cfg.get("url") else "stdio",
            "where": self.scrub(urlsplit(s.cfg["url"]).hostname or "" if s.cfg.get("url") else Path(s.cfg["command"]).name),
            "enabled": not s.cfg.get("disabled"), "state": self._state(s), "error": s.error,
            "tools": [{"name": t["name"], "description": _one_line(t), "tier": tier_of(t, s.cfg["askFirst"]), "raised": t["name"] in s.cfg["askFirst"],
                       "schema": t.get("inputSchema") or {}} for t in s.tools],
        } for name, s in self._servers.items()]

    @staticmethod
    def _state(server: _Server) -> str:
        if server.state == "on" and not (server.client and server.client.alive):
            return "idle"  # máy chủ tự tắt, lần gọi sau sẽ mở lại
        return server.state

    def tools(self) -> List[Dict[str, Any]]:
        """Công cụ dùng được lúc này, bỏ công cụ Tầng Đỏ."""
        return [
            {"server": name, "name": t["name"], "description": _one_line(t), "args": _arg_names(t), "tier": tier}
            for name, s in self._servers.items() if not s.cfg.get("disabled")
            for t in s.tools if (tier := tier_of(t, s.cfg["askFirst"])) != RED
        ]

    def _tool(self, server: str, tool: str) -> tuple[str, _Server, Dict[str, Any]]:
        """Tìm đúng máy chủ và công cụ; AI ghi nhầm tên máy chủ mà tên công cụ chỉ có ở một nơi thì vẫn nhận."""
        live = {n: s for n, s in self._servers.items() if not s.cfg.get("disabled")}
        hits = [(n, s, t) for n, s in live.items() for t in s.tools if t["name"] == tool]
        exact = [h for h in hits if h[0].lower() == str(server).strip().lower()]
        if exact or len(hits) == 1:
            return (exact or hits)[0]
        names = ", ".join(f"{t['server']}/{t['name']}" for t in self.tools()[:30])
        raise McpError(f"Không có công cụ MCP “{server}/{tool}”." + (f" Đang có: {names}" if names else " Chưa nối máy chủ MCP nào."))

    def problem_with(self, action: Dict[str, Any]) -> str:
        """Lượt gọi còn thiếu gì, kèm lược đồ đầy đủ của đúng công cụ đó để AI gọi lại. Chuỗi rỗng là gọi được."""
        try:
            _name, _s, tool = self._tool(str(action.get("server") or ""), str(action.get("tool") or ""))
        except McpError as exc:
            return str(exc)
        args = action.get("arguments")
        if args is not None and not isinstance(args, dict):
            return "“arguments” phải là một đối tượng JSON. " + schema_text(tool)
        missing = [r for r in (tool.get("inputSchema") or {}).get("required") or [] if r not in (args or {})]
        return f"Công cụ {tool['name']} còn thiếu {', '.join(missing)}. " + schema_text(tool) if missing else ""

    def tier(self, action: Dict[str, Any]) -> str:
        """Tầng an toàn của một lượt gọi; công cụ lạ coi như Cam."""
        try:
            _name, server, tool = self._tool(str(action.get("server") or ""), str(action.get("tool") or ""))
        except McpError:
            return tier_of_call({"name": action.get("tool")}, action.get("arguments")) if action.get("tool") else ORANGE
        return tier_of_call(tool, action.get("arguments"), server.cfg["askFirst"])

    def scrub(self, text: str) -> str:
        """Che mã truy cập nếu máy chủ lỡ in ra."""
        for server in self._servers.values():
            values = [v for k, v in (server.cfg.get("env") or {}).items() if SECRET_NAME.search(k)]
            values += [part for v in (server.cfg.get("headers") or {}).values() for part in [v, *v.split()]]
            for value in values:
                if len(value) >= 8:
                    text = text.replace(value, "•••")
        return text

    # ---------- nối và gọi ----------
    def _later(self, job: Any) -> None:
        task = asyncio.get_running_loop().create_task(job)
        self._warming.add(task)
        task.add_done_callback(self._warming.discard)

    def warm(self, names: Optional[List[str]] = None) -> None:
        """Nối sẵn ở phía sau để AI biết có những công cụ nào."""
        for name in names if names is not None else list(self._servers):
            server = self._servers[name]
            if not server.cfg.get("disabled"):
                server.state = "connecting"
                self._later(self._quiet_open(server))

    async def _quiet_open(self, server: _Server) -> None:
        try:
            await self._open(server)
        except McpError:
            pass  # đã ghi vào server.error

    async def _open(self, server: _Server) -> McpClient:
        async with server.lock:
            if server.client and server.client.alive:
                return server.client
            if server.client:
                await server.client.close()
                server.client = None
            server.state, server.error = "connecting", ""
            client = McpClient({**server.cfg, "env": server.cfg.get("env") or {}})
            try:
                server.tools = await client.connect()
            except asyncio.CancelledError:
                server.state = "idle"
                raise
            except Exception as exc:
                server.state = "error"
                server.error = self.scrub(str(exc) if isinstance(exc, McpError) else f"Không nối được máy chủ MCP ({type(exc).__name__}).")[:300]
                raise McpError(server.error) from exc
            if server.cfg.get("disabled") or not any(s is server for s in self._servers.values()):  # vừa bị tắt hoặc xóa trong lúc nối
                await client.close()
                raise McpError("Máy chủ MCP này đang tắt.")
            server.client, server.state = client, "on"
            return client

    async def _drop(self, server: _Server) -> None:
        client, server.client = server.client, None
        server.tools = []
        if client:
            await client.close()

    async def test(self, name: str) -> None:
        """Nối lại từ đầu để kiểm tra."""
        server = self._get(name)
        if server.cfg.get("disabled"):
            raise McpError("Máy chủ MCP này đang tắt.")
        async with server.lock:
            if server.client:
                await server.client.close()
                server.client = None
        await self._open(server)

    async def call(self, server_name: str, tool_name: str, arguments: Optional[Dict[str, Any]] = None) -> str:
        """Gọi một công cụ, trả về chữ. Người gọi đã xét tầng và đã xin phép; Tầng Đỏ thì ở đây vẫn chặn."""
        _name, server, tool = self._tool(server_name, tool_name)
        args = arguments or {}
        tier = tier_of_call(tool, args, server.cfg["askFirst"])
        if tier == RED:
            raise McpError("Công cụ này đụng tới tiền, mật khẩu hoặc quyền quản trị nên Lumi không được gọi.")
        for last_try in (False, True):
            client = await self._open(server)
            try:
                result = await client.call(tool["name"], args)
            except McpLost as exc:
                if server.client is client:
                    server.client = None
                    await client.close()
                # Việc ghi có thể đã làm xong trước khi đứt nên không tự gọi lại, trừ khi chắc chắn chưa gửi.
                if last_try or (exc.sent and tier != GREEN):
                    raise McpError(self.scrub(str(exc))) from exc
                continue
            except McpError as exc:
                raise McpError(self.scrub(str(exc))) from exc
            text = self.scrub(result_text(result))[:RESULT_CHARS]
            if result.get("isError"):
                raise McpError(f"{text}\n{schema_text(tool)}")
            return text
        raise McpError("Không gọi được công cụ MCP.")

    async def shutdown_all(self) -> None:
        for task in list(self._warming):
            task.cancel()
        await asyncio.gather(*self._warming, return_exceptions=True)
        await asyncio.gather(*(self._drop(s) for s in self._servers.values()), return_exceptions=True)


def describe_call(action: Dict[str, Any]) -> str:
    """Lời xin phép: ghi đủ công cụ sẽ nhận những gì."""
    args = action.get("arguments") if isinstance(action.get("arguments"), dict) else {}
    lines = [f"{k}: {v if isinstance(v, str) else json.dumps(v, ensure_ascii=False)}" for k, v in args.items()]
    return "\n".join([f"Dùng công cụ {action.get('tool')} của {action.get('server')}", *lines])


def _one_line(tool: Dict[str, Any]) -> str:
    text = str(tool.get("description") or tool.get("title") or "").strip()
    first = re.split(r"(?<=[.!?])\s|\n", text, maxsplit=1)[0]
    return re.sub(r"\s+", " ", first)[:140]


def _arg_names(tool: Dict[str, Any]) -> List[str]:
    schema = tool.get("inputSchema") or {}
    required = schema.get("required") or []
    props = schema.get("properties") if isinstance(schema.get("properties"), dict) else {}
    return [*required, *(f"{p}?" for p in props if p not in required)][:8]


def schema_text(tool: Dict[str, Any]) -> str:
    """Lược đồ đầy đủ của một công cụ, bỏ phần thừa cho gọn."""
    schema = {k: v for k, v in (tool.get("inputSchema") or {}).items() if k not in ("$schema", "title", "additionalProperties")}
    return f"Lược đồ của {tool['name']}: {json.dumps(schema, ensure_ascii=False)[:2400]}"
