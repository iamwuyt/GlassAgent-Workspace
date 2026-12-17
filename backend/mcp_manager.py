from __future__ import annotations

import asyncio
import json
import os
import shutil
from typing import Any, Dict, List, Optional


class MCPClientSession:
    """Minimal JSON-RPC 2.0 stdio client for connecting MCP servers."""

    def __init__(self, server_cfg: Dict[str, Any]) -> None:
        self.cfg = server_cfg
        self.proc: Optional[asyncio.subprocess.Process] = None
        self._stderr_task: Optional[asyncio.Task[Any]] = None
        self._stderr_tail: List[str] = []
        self._req_id = 0
        self.tools: List[Dict[str, Any]] = []

    async def _drain_stderr(self) -> None:
        if not self.proc or not self.proc.stderr:
            return
        try:
            while True:
                line = await self.proc.stderr.readline()
                if not line:
                    break
                txt = line.decode("utf-8", errors="replace").strip()
                if txt:
                    self._stderr_tail.append(txt)
                    if len(self._stderr_tail) > 20:
                        self._stderr_tail = self._stderr_tail[-20:]
        except Exception:
            pass

    async def start(self) -> List[Dict[str, Any]]:
        cmd = str(self.cfg.get("command", "")).strip()
        if not cmd:
            raise RuntimeError("Thiếu lệnh khởi chạy MCP server.")
        resolved = shutil.which(cmd)
        if not resolved and os.name == "nt":
            resolved = shutil.which(f"{cmd}.cmd") or shutil.which(f"{cmd}.exe") or shutil.which(f"{cmd}.bat")
        if resolved:
            cmd = resolved
        args = self.cfg.get("args", [])
        if isinstance(args, str):
            args = [a for a in args.split(" ") if a]
        env = dict(os.environ)
        env.update(self.cfg.get("env", {}) or {})
        self.proc = await asyncio.create_subprocess_exec(
            cmd,
            *args,
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            env=env,
            **({"creationflags": 0x08000000} if os.name == "nt" else {}),
        )
        self._stderr_task = asyncio.create_task(self._drain_stderr())
        await self._request(
            "initialize",
            {
                "protocolVersion": "2024-11-05",
                "capabilities": {},
                "clientInfo": {"name": "GlassAgent", "version": "1.0.0"},
            },
        )
        await self._notify("notifications/initialized", {})
        tools_res = await self._request("tools/list", {})
        self.tools = tools_res.get("tools", []) if isinstance(tools_res, dict) else []
        return self.tools

    async def call_tool(self, tool_name: str, arguments: Dict[str, Any]) -> Any:
        if not self.proc:
            await self.start()
        return await self._request("tools/call", {"name": tool_name, "arguments": arguments})

    async def _notify(self, method: str, params: Dict[str, Any]) -> None:
        if not self.proc or not self.proc.stdin:
            return
        msg = json.dumps({"jsonrpc": "2.0", "method": method, "params": params}) + "\n"
        self.proc.stdin.write(msg.encode("utf-8"))
        await self.proc.stdin.drain()

    async def _request(self, method: str, params: Dict[str, Any], timeout: Optional[float] = None) -> Any:
        if not self.proc or not self.proc.stdin or not self.proc.stdout:
            raise RuntimeError("MCP server process is not running.")
        self._req_id += 1
        req_id = self._req_id
        msg = json.dumps({"jsonrpc": "2.0", "id": req_id, "method": method, "params": params}) + "\n"
        self.proc.stdin.write(msg.encode("utf-8"))
        await self.proc.stdin.drain()

        while True:
            wait_s = timeout or (60.0 if method == "initialize" else 30.0)
            try:
                line = await asyncio.wait_for(self.proc.stdout.readline(), timeout=wait_s)
            except asyncio.TimeoutError:
                err_tail = " | ".join(self._stderr_tail[-3:])
                raise RuntimeError(f"MCP server không phản hồi '{method}' sau {int(wait_s)} giây.{(' Log: ' + err_tail) if err_tail else ''}")
            if not line:
                err_tail = " | ".join(self._stderr_tail[-3:])
                raise RuntimeError(f"MCP server đóng kết nối bất ngờ.{(' Log: ' + err_tail) if err_tail else ''}")
            try:
                payload = json.loads(line.decode("utf-8", errors="replace"))
            except json.JSONDecodeError:
                continue
            if payload.get("id") == req_id:
                if "error" in payload:
                    raise RuntimeError(f"MCP error: {payload['error']}")
                return payload.get("result")

    async def stop(self) -> None:
        if self.proc and self.proc.returncode is None:
            self.proc.terminate()
            try:
                await asyncio.wait_for(self.proc.wait(), timeout=3.0)
            except asyncio.TimeoutError:
                self.proc.kill()
        if self._stderr_task and not self._stderr_task.done():
            self._stderr_task.cancel()
        self._stderr_task = None
        self.proc = None


class MCPManager:
    def __init__(self) -> None:
        self.sessions: Dict[str, MCPClientSession] = {}

    async def test_server(self, server_cfg: Dict[str, Any]) -> Dict[str, Any]:
        sess = MCPClientSession(server_cfg)
        try:
            tools = await sess.start()
            return {"ok": True, "tools_count": len(tools), "tools": tools}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}
        finally:
            await sess.stop()

    async def call_tool(self, server_cfg: Dict[str, Any], tool_name: str, arguments: Dict[str, Any]) -> str:
        sid = server_cfg.get("id") or server_cfg.get("name", "mcp")
        if sid not in self.sessions:
            sess = MCPClientSession(server_cfg)
            await sess.start()
            self.sessions[sid] = sess
        result = await self.sessions[sid].call_tool(tool_name, arguments)
        return json.dumps(result, ensure_ascii=False)[:4000]

    async def shutdown_all(self) -> None:
        for sess in list(self.sessions.values()):
            await sess.stop()
        self.sessions.clear()
