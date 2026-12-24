"""Nối một máy chủ MCP qua stdio, Streamable HTTP hoặc HTTP+SSE đời cũ.

Nói được cả hai đời của giao thức: 2026-07-28 trở đi (không bắt tay, mỗi lượt gọi tự khai phiên bản trong `_meta`)
và 2025-11-25 trở về trước (bắt tay bằng `initialize`). Hỏi thử kiểu mới trước, không hiểu thì chuyển sang kiểu cũ.
"""
from __future__ import annotations

import asyncio
import base64
import contextlib
import json
import os
import re
import shutil
from typing import Any, AsyncIterator, Dict, List, Optional
from urllib.parse import urljoin, urlsplit

import httpx

MODERN = "2026-07-28"
LEGACY = "2025-11-25"
CLIENT = {"name": "GlassAgent", "version": "1.4"}
UNSUPPORTED_VERSION, MODERN_ERRORS = -32022, (-32020, -32021, -32022)

PROBE_SEC = 8.0  # máy chủ đời cũ có thể im lặng khi bị hỏi kiểu mới
START_SEC = 90.0  # lần đầu chạy, npx còn phải tải gói về
CALL_SEC = 60.0
MAX_TOOLS_PAGES = 20
LINE_LIMIT = 16 * 1024 * 1024


class McpError(RuntimeError):
    """Lỗi kèm lời giải thích cho người dùng."""


class McpLost(McpError):
    """Máy chủ đã tắt hoặc rớt kết nối; mở lại rồi gọi được tiếp. `sent`: yêu cầu có thể đã tới nơi."""

    def __init__(self, message: str, sent: bool = True) -> None:
        super().__init__(message)
        self.sent = sent


class RpcError(McpError):
    def __init__(self, error: Dict[str, Any]) -> None:
        super().__init__(str(error.get("message") or "Máy chủ MCP báo lỗi."))
        self.code, self.data = error.get("code"), error.get("data") or {}


def _answer_server(msg: Dict[str, Any]) -> Dict[str, Any]:
    """Máy chủ đời cũ có thể hỏi ngược lại; chỉ trả lời ping, phần còn lại GlassAgent không hỗ trợ."""
    head = {"jsonrpc": "2.0", "id": msg["id"]}
    return {**head, "result": {}} if msg.get("method") == "ping" else {**head, "error": {"code": -32601, "message": "Not supported"}}


# ---------------- stdio ----------------

_PRIVATE = re.compile(r"^GLASS|KEY|TOKEN|SECRET|PASSWORD", re.I)


def _shared_env() -> Dict[str, str]:
    """Biến môi trường của máy, trừ những biến có thể chứa mã bí mật: máy chủ MCP là chương trình của bên khác."""
    return {k: v for k, v in os.environ.items() if not _PRIVATE.search(k)}


class Stdio:
    def __init__(self, cfg: Dict[str, Any]) -> None:
        self.cfg = cfg
        self.proc: Optional[asyncio.subprocess.Process] = None
        self._waiting: Dict[int, asyncio.Future] = {}
        self._tasks: List[asyncio.Task] = []
        self._log: List[str] = []

    @property
    def alive(self) -> bool:
        return bool(self.proc and self.proc.returncode is None and not self._tasks[0].done())

    async def open(self) -> None:
        cmd = str(self.cfg.get("command") or "").strip()
        found = shutil.which(cmd)  # trên Windows tự thử thêm .cmd, .exe, .bat
        if not found:
            raise McpError(f"Máy chưa có lệnh “{cmd}”." + (" Hãy cài Node.js rồi thử lại." if cmd in ("npx", "node") else " Hãy cài uv (Python) rồi thử lại." if cmd in ("uvx", "uv") else ""))
        self.proc = await asyncio.create_subprocess_exec(
            found, *[str(a) for a in self.cfg.get("args") or []],
            stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE, limit=LINE_LIMIT,
            env={**_shared_env(), **(self.cfg.get("env") or {})}, cwd=self.cfg.get("cwd") or None,
            **({"creationflags": 0x08000000} if os.name == "nt" else {"start_new_session": True}),
        )
        self._tasks = [asyncio.create_task(self._read()), asyncio.create_task(self._read_log())]

    async def _read_log(self) -> None:
        assert self.proc and self.proc.stderr
        with contextlib.suppress(Exception):
            async for line in self.proc.stderr:
                text = line.decode("utf-8", errors="replace").strip()
                if text:
                    self._log = [*self._log[-9:], text[:300]]

    async def _read(self) -> None:
        assert self.proc and self.proc.stdout
        try:
            async for line in self.proc.stdout:
                try:
                    msg = json.loads(line)
                except ValueError:  # máy chủ in chữ thường lẫn vào
                    continue
                if not isinstance(msg, dict):
                    continue
                if msg.get("method"):
                    if msg.get("id") is not None:
                        await self._write(_answer_server(msg))
                    continue
                waiting = self._waiting.pop(msg.get("id"), None)
                if waiting and not waiting.done():
                    waiting.set_result(msg)
        except (OSError, ValueError):  # ValueError: một dòng dài quá LINE_LIMIT
            pass
        finally:
            await asyncio.sleep(0.05)  # chờ dòng lỗi cuối cùng của máy chủ
            for waiting in self._waiting.values():
                if not waiting.done():
                    waiting.set_exception(McpLost("Máy chủ MCP đã tắt." + self._tail()))
            self._waiting.clear()

    def _tail(self) -> str:
        return f" Ghi chú của máy chủ: {' | '.join(self._log[-3:])}" if self._log else ""

    async def _write(self, msg: Dict[str, Any]) -> None:
        if not self.proc or not self.proc.stdin or not self.alive:
            raise McpLost("Máy chủ MCP đã tắt." + self._tail(), sent=False)
        try:
            self.proc.stdin.write((json.dumps(msg, ensure_ascii=False) + "\n").encode("utf-8"))
            await self.proc.stdin.drain()
        except OSError as exc:
            raise McpLost("Máy chủ MCP đã tắt." + self._tail(), sent=False) from exc

    async def request(self, msg: Dict[str, Any], timeout: float, _headers: Optional[Dict[str, str]] = None) -> Dict[str, Any]:
        answer = self._waiting[msg["id"]] = asyncio.get_running_loop().create_future()
        try:
            await self._write(msg)
            return await asyncio.wait_for(answer, timeout)
        except asyncio.TimeoutError:
            raise McpError(f"Máy chủ MCP không trả lời sau {timeout:g} giây." + self._tail()) from None
        finally:
            self._waiting.pop(msg["id"], None)

    async def notify(self, msg: Dict[str, Any]) -> None:
        await self._write(msg)

    async def close(self) -> None:
        proc = self.proc
        if proc and proc.returncode is None:
            with contextlib.suppress(Exception):
                proc.stdin.close()  # đúng cách tắt của giao thức: đóng đường vào rồi chờ máy chủ tự thoát
                await asyncio.wait_for(proc.wait(), 1.5)
            if proc.returncode is None:
                await asyncio.to_thread(_kill_tree, proc.pid)
                with contextlib.suppress(Exception):
                    await asyncio.wait_for(proc.wait(), 3)
        for task in self._tasks:
            task.cancel()
        await asyncio.gather(*self._tasks, return_exceptions=True)


def _kill_tree(pid: int) -> None:
    """npx mở thêm tiến trình con; chỉ tắt npx thì máy chủ vẫn chạy ngầm."""
    import signal
    import subprocess
    with contextlib.suppress(Exception):
        if os.name == "nt":
            subprocess.run(["taskkill", "/F", "/T", "/PID", str(pid)], capture_output=True, timeout=10, creationflags=0x08000000)
        else:
            os.killpg(pid, signal.SIGKILL)


# ---------------- HTTP ----------------

async def _events(resp: httpx.Response) -> AsyncIterator[tuple]:
    """Đọc luồng SSE thành từng cặp (tên sự kiện, nội dung)."""
    name, data = "message", []
    async for line in resp.aiter_lines():
        if not line:
            if data:
                yield name, "\n".join(data)
            name, data = "message", []
        elif line.startswith("event:"):
            name = line[6:].strip()
        elif line.startswith("data:"):
            data.append(line[5:].removeprefix(" "))


def _header_value(value: Any) -> str:
    text = str(value).lower() if isinstance(value, bool) else str(value)
    plain = all(c == "\t" or " " <= c <= "~" for c in text) and text == text.strip()
    if plain and not (text.startswith("=?base64?") and text.endswith("?=")):
        return text
    return f"=?base64?{base64.b64encode(text.encode('utf-8')).decode('ascii')}?="


class HttpStatus(McpError):
    def __init__(self, code: int, rpc: Optional[Dict[str, Any]] = None) -> None:
        super().__init__(
            "Máy chủ MCP từ chối mã truy cập. Hãy kiểm tra lại mã." if code in (401, 403)
            else f"Máy chủ MCP báo lỗi {code}."
        )
        self.code, self.rpc = code, rpc


class Http:
    """Streamable HTTP: mỗi yêu cầu là một POST, trả lời bằng JSON hoặc luồng SSE."""

    def __init__(self, cfg: Dict[str, Any]) -> None:
        self.url = str(cfg["url"]).strip()
        self.http = httpx.AsyncClient(
            headers={str(k): str(v) for k, v in (cfg.get("headers") or {}).items()}, timeout=httpx.Timeout(CALL_SEC, connect=15), transport=cfg.get("_transport"),
        )
        self.session = ""
        self.version = ""

    alive = True

    async def open(self) -> None:
        pass

    async def request(self, msg: Dict[str, Any], timeout: float, headers: Optional[Dict[str, str]] = None) -> Dict[str, Any]:
        try:
            return await asyncio.wait_for(self._post(msg, headers), timeout)
        except asyncio.TimeoutError:
            raise McpError(f"Máy chủ MCP không trả lời sau {timeout:g} giây.") from None
        except httpx.ConnectError as exc:
            raise McpLost("Không nối được tới máy chủ MCP. Hãy kiểm tra địa chỉ và mạng.", sent=False) from exc
        except httpx.HTTPError as exc:
            raise McpLost("Đường truyền tới máy chủ MCP bị ngắt giữa chừng.") from exc

    async def _post(self, msg: Dict[str, Any], headers: Optional[Dict[str, str]]) -> Dict[str, Any]:
        head = {"Accept": "application/json, text/event-stream", "Content-Type": "application/json", **(headers or {})}
        if self.version:
            head["MCP-Protocol-Version"] = self.version
        if self.session:
            head["Mcp-Session-Id"] = self.session
        async with self.http.stream("POST", self.url, json=msg, headers=head) as resp:
            if resp.status_code >= 400:
                body = None
                with contextlib.suppress(ValueError):
                    body = json.loads(await resp.aread())
                raise HttpStatus(resp.status_code, body if isinstance(body, dict) else None)
            self.session = resp.headers.get("mcp-session-id") or self.session
            if msg.get("id") is None or not msg.get("method"):
                return {}  # lời báo và câu trả lời thì máy chủ không đáp lại
            if "text/event-stream" not in resp.headers.get("content-type", ""):
                try:
                    return json.loads(await resp.aread())
                except ValueError:
                    raise McpError("Địa chỉ này không phải máy chủ MCP.") from None
            async for _name, data in _events(resp):
                with contextlib.suppress(ValueError):
                    got = json.loads(data)
                    if got.get("method") and got.get("id") is not None:
                        await self.notify(_answer_server(got))
                    elif got.get("id") == msg["id"]:
                        return got
        raise McpLost("Máy chủ MCP ngắt giữa chừng, chưa trả kết quả.")

    async def notify(self, msg: Dict[str, Any]) -> None:
        with contextlib.suppress(McpError, httpx.HTTPError):
            await self._post(msg, None)

    async def close(self) -> None:
        if self.session:
            with contextlib.suppress(Exception):
                await self.http.delete(self.url, headers={"Mcp-Session-Id": self.session}, timeout=3)
        await self.http.aclose()


class OldSse(Http):
    """HTTP+SSE đời 2024-11-05: một luồng GET để nhận, địa chỉ gửi do máy chủ báo trong sự kiện `endpoint`."""

    def __init__(self, cfg: Dict[str, Any]) -> None:
        super().__init__(cfg)
        self._post_url: asyncio.Future = asyncio.get_running_loop().create_future()
        self._waiting: Dict[Any, asyncio.Future] = {}
        self._reader: Optional[asyncio.Task] = None

    @property
    def alive(self) -> bool:  # type: ignore[override]
        return bool(self._reader and not self._reader.done())

    async def open(self) -> None:
        self._reader = asyncio.create_task(self._listen())
        try:
            await asyncio.wait_for(asyncio.shield(self._post_url), 15)
        except asyncio.TimeoutError:
            raise McpError("Địa chỉ này không phải máy chủ MCP.") from None

    async def _listen(self) -> None:
        lost: McpError = McpLost("Đường truyền tới máy chủ MCP bị ngắt.")
        try:
            async with self.http.stream("GET", self.url, headers={"Accept": "text/event-stream"}, timeout=httpx.Timeout(None, connect=15)) as resp:
                if resp.status_code >= 400 or "text/event-stream" not in resp.headers.get("content-type", ""):
                    lost = HttpStatus(resp.status_code) if resp.status_code in (401, 403) else McpError("Địa chỉ này không phải máy chủ MCP.")
                    return
                async for name, data in _events(resp):
                    if name == "endpoint":
                        target = urljoin(self.url, data)
                        # Mã truy cập đi theo mỗi lượt gửi, nên không gửi sang tên miền khác.
                        if urlsplit(target)[:2] != urlsplit(self.url)[:2]:
                            lost = McpError("Máy chủ MCP chuyển sang tên miền khác nên Lumi không nối.")
                            return
                        if not self._post_url.done():
                            self._post_url.set_result(target)
                        continue
                    with contextlib.suppress(ValueError):
                        got = json.loads(data)
                        waiting = self._waiting.pop(got.get("id"), None)
                        if waiting and not waiting.done():
                            waiting.set_result(got)
        except httpx.HTTPError:
            pass
        finally:
            for waiting in [self._post_url, *self._waiting.values()]:
                if not waiting.done():
                    waiting.set_exception(lost)
            self._post_url.exception()  # đọc lỗi rồi thì asyncio không nhắc lại lúc dọn

    async def _post(self, msg: Dict[str, Any], headers: Optional[Dict[str, str]]) -> Dict[str, Any]:
        answer = self._waiting[msg["id"]] = asyncio.get_running_loop().create_future()
        try:
            resp = await self.http.post(await self._post_url, json=msg)
            if resp.status_code >= 400:
                raise HttpStatus(resp.status_code)
            return await answer
        finally:
            self._waiting.pop(msg["id"], None)

    async def notify(self, msg: Dict[str, Any]) -> None:
        with contextlib.suppress(httpx.HTTPError):
            await self.http.post(await self._post_url, json=msg)

    async def close(self) -> None:
        if self._reader:
            self._reader.cancel()
            await asyncio.gather(self._reader, return_exceptions=True)
        await self.http.aclose()


# ---------------- Máy chủ ----------------

_TOKEN = re.compile(r"[!#$%&'*+.^_`|~0-9A-Za-z-]+")


def param_headers(schema: Any) -> Dict[str, List[str]]:
    """Tham số mà máy chủ muốn nhắc lại ở phần đầu yêu cầu: {tên: đường tới tham số}. Khai báo sai thì báo ValueError."""
    found: Dict[str, List[str]] = {}

    def walk(node: Any, path: List[str], reachable: bool) -> None:
        if isinstance(node, list):
            for item in node:
                walk(item, path, False)
            return
        if not isinstance(node, dict):
            return
        if "x-mcp-header" in node:
            name = node["x-mcp-header"]
            if (not reachable or not path or not isinstance(name, str) or not _TOKEN.fullmatch(name)
                    or node.get("type") not in ("string", "integer", "boolean") or name.lower() in {n.lower() for n in found}):
                raise ValueError(name)
            found[name] = path
        for key, value in node.items():
            if key == "properties" and isinstance(value, dict):
                for prop, inner in value.items():
                    walk(inner, [*path, prop], reachable)
            elif key not in ("default", "enum", "const", "examples", "x-mcp-header"):
                walk(value, path, False)
    walk(schema, [], True)
    return found


class McpClient:
    """Một máy chủ MCP đang mở."""

    def __init__(self, cfg: Dict[str, Any]) -> None:
        self.cfg = cfg
        self.modern = False
        self.version = ""
        self.tools: List[Dict[str, Any]] = []
        self._id = 0
        self._link: Any = None

    @property
    def alive(self) -> bool:
        return bool(self._link and self._link.alive)

    # ---------- gửi ----------
    def _message(self, method: str, params: Dict[str, Any]) -> Dict[str, Any]:
        self._id += 1
        if self.modern:
            params = {**params, "_meta": {
                "io.modelcontextprotocol/protocolVersion": self.version, "io.modelcontextprotocol/clientInfo": CLIENT,
                "io.modelcontextprotocol/clientCapabilities": {},
            }}
        return {"jsonrpc": "2.0", "id": self._id, "method": method, "params": params}

    def _headers(self, method: str, params: Dict[str, Any]) -> Dict[str, str]:
        if not self.modern:
            return {}
        head = {"Mcp-Method": method}
        if method == "tools/call":
            head["Mcp-Name"] = _header_value(params["name"])
            tool = next((t for t in self.tools if t["name"] == params["name"]), {})
            for name, path in param_headers(tool.get("inputSchema")).items():
                value: Any = params["arguments"]
                for key in path:
                    value = value.get(key) if isinstance(value, dict) else None
                if value is not None:
                    head[f"Mcp-Param-{name}"] = _header_value(value)
        return head

    async def _request(self, method: str, params: Dict[str, Any], timeout: float = CALL_SEC) -> Dict[str, Any]:
        try:
            got = await self._link.request(self._message(method, params), timeout, self._headers(method, params))
        except HttpStatus as exc:
            if exc.rpc and isinstance(exc.rpc.get("error"), dict) and exc.rpc["error"].get("code") in MODERN_ERRORS:
                raise RpcError(exc.rpc["error"]) from exc
            if exc.code == 404 and self._link.session:
                raise McpLost("Máy chủ MCP đã quên phiên này.", sent=False) from exc
            raise
        if isinstance(got.get("error"), dict):
            raise RpcError(got["error"])
        result = got.get("result")
        return result if isinstance(result, dict) else {}

    # ---------- mở ----------
    async def connect(self) -> List[Dict[str, Any]]:
        try:
            if self.cfg.get("url"):
                await self._connect_http()
            else:
                self._link = Stdio(self.cfg)
                await self._link.open()
                await self._shake_hands(PROBE_SEC)
            await self._load_tools()
            return self.tools
        except BaseException:
            await self.close()
            raise

    async def _connect_http(self) -> None:
        if urlsplit(str(self.cfg["url"])).scheme not in ("http", "https"):
            raise McpError("Địa chỉ máy chủ MCP phải bắt đầu bằng https://")
        if self.cfg.get("type") != "sse":
            self._link = Http(self.cfg)
            try:
                await self._shake_hands(CALL_SEC)
                return
            except HttpStatus as exc:
                if exc.code not in (400, 404, 405):
                    raise
            await self._link.close()
        self._link = OldSse(self.cfg)
        await self._link.open()
        await self._initialize()

    async def _shake_hands(self, probe_sec: float) -> None:
        self.modern, self.version = True, MODERN
        for _ in range(2):
            self._link.version = self.version
            try:
                found = await self._request("server/discover", {}, probe_sec)
                versions = found.get("supportedVersions") or []
            except RpcError as exc:
                if exc.code != UNSUPPORTED_VERSION:
                    break
                versions = exc.data.get("supported") or []
            except HttpStatus as exc:
                if exc.code in (401, 403):
                    raise
                break
            except McpLost:
                raise
            except McpError:  # im lặng quá lâu
                break
            if self.version in versions:
                return
            newer = [v for v in versions if str(v) >= MODERN]
            if not newer:
                break  # máy chủ hai đời nhưng chỉ còn chung bản cũ
            self.version = str(newer[0])
        await self._initialize()

    async def _initialize(self) -> None:
        self.modern, self.version = False, LEGACY
        self._link.version = ""
        found = await self._request("initialize", {"protocolVersion": LEGACY, "capabilities": {}, "clientInfo": CLIENT}, START_SEC)
        self.version = self._link.version = str(found.get("protocolVersion") or LEGACY)
        await self._link.notify({"jsonrpc": "2.0", "method": "notifications/initialized"})

    async def _load_tools(self) -> None:
        tools: List[Dict[str, Any]] = []
        cursor = None
        for _ in range(MAX_TOOLS_PAGES):
            page = await self._request("tools/list", {"cursor": cursor} if cursor else {})
            tools += [t for t in page.get("tools") or [] if isinstance(t, dict) and t.get("name")]
            cursor = page.get("nextCursor")
            if not cursor:
                break
        self.tools = [t for t in tools if self._usable(t)]

    def _usable(self, tool: Dict[str, Any]) -> bool:
        try:
            param_headers(tool.get("inputSchema"))
            return True
        except ValueError:
            return not self.cfg.get("url")

    async def call(self, tool: str, arguments: Dict[str, Any]) -> Dict[str, Any]:
        result = await self._request("tools/call", {"name": tool, "arguments": arguments})
        if result.get("resultType") == "input_required":
            raise McpError("Công cụ này cần hỏi thêm thông tin theo cách GlassAgent chưa hỗ trợ.")
        return result

    async def close(self) -> None:
        link, self._link = self._link, None
        if link:
            with contextlib.suppress(Exception):
                await link.close()
