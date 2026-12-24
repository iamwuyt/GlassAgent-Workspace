"""Cổng MCP: nối máy chủ các đời giao thức, tự mở lại, xếp tầng và không để lộ mã truy cập."""
import asyncio
import contextlib
import json
import socket
import sys
import threading
import time
from pathlib import Path

import pytest
import uvicorn

import fake_mcp
import secret_box
from config_store import ConfigStore
from mcp import client as mcp_client
from mcp.client import McpClient, McpError, param_headers
from mcp.registry import McpRegistry, clean_server, parse_config
from mcp.safety_adapter import tier_of, tier_of_call

FAKE = str(Path(__file__).with_name("fake_mcp.py"))
TOKEN = fake_mcp.TOKEN


def stdio(era="legacy", **env):
    return {"command": sys.executable, "args": [FAKE, "stdio", era], "env": {"NOTE_TOKEN": TOKEN, **env}, "askFirst": []}


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("GLASS_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("APPDATA", str(tmp_path))
    monkeypatch.setattr(mcp_client, "PROBE_SEC", 0.6)
    return tmp_path


@contextlib.contextmanager
def web(era, seen=None):
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(fake_mcp.http_app(era, seen=seen), host="127.0.0.1", port=port, log_level="error"))
    server.config.timeout_graceful_shutdown = 1
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    while not server.started:
        time.sleep(0.01)
    try:
        yield f"http://127.0.0.1:{port}/mcp"
    finally:
        server.should_exit = True
        thread.join(5)


def http(url, **more):
    return {"type": "http", "url": url, "headers": {"Authorization": f"Bearer {TOKEN}"}, "askFirst": [], **more}


async def use(cfg, *calls):
    client = McpClient(cfg)
    try:
        await client.connect()
        got = [(await client.call(n, a))["content"][0]["text"] for n, a in calls]
        return client.modern, client.version, [t["name"] for t in client.tools], got
    finally:
        await client.close()


# ---------- giao thức ----------
@pytest.mark.parametrize("era,modern", [("modern", True), ("legacy", False), ("silent", False), ("chatty", False)])
def test_stdio_speaks_every_era(home, era, modern):
    got = asyncio.run(use(stdio(era), ("search", {"query": "Tết"}), ("create_note", {"text": "a"})))
    assert got[0] is modern and got[1] == ("2026-07-28" if modern else "2025-11-25") and len(got[2]) == len(fake_mcp.TOOLS)
    assert got[3] == ['search: {"query": "Tết"}', 'create_note: {"text": "a"}']


@pytest.mark.parametrize("era,modern", [("modern", True), ("legacy", False), ("sse", False)])
def test_http_speaks_every_era(home, era, modern):
    seen = []
    with web(era, seen) as url:
        got = asyncio.run(use(http(url), ("search", {"query": "Tết", "limit": 3}), ("list_notes", {})))
        assert got[0] is modern and got[3][0].startswith("search: ") and len(got[2]) == len(fake_mcp.TOOLS)
    if era == "modern":
        head = next(h for m, h in seen if m == "tools/call")
        assert (head["mcp-name"], head["mcp-protocol-version"], head["mcp-param-query"]) == ("search", "2026-07-28", "=?base64?VOG6v3Q=?=")
    if era == "legacy":
        assert next(h for m, h in seen if m == "tools/call")["mcp-protocol-version"] == "2025-11-25"


def test_wrong_token_and_wrong_address(home):
    with web("modern") as url:
        with pytest.raises(McpError, match="mã truy cập"):
            asyncio.run(use({**http(url), "headers": {"Authorization": "Bearer sai"}}))
        with pytest.raises(McpError, match="không phải máy chủ MCP"):
            asyncio.run(use(http(url.replace("/mcp", "/docs"))))
    with pytest.raises(McpError, match="Không nối được"):
        asyncio.run(use(http("http://127.0.0.1:9/mcp")))


def test_missing_program(home):
    with pytest.raises(McpError, match="chưa có lệnh"):
        asyncio.run(use({"command": "khong-co-lenh-nay", "args": []}))


def test_param_headers():
    ok = {"properties": {"a": {"type": "string", "x-mcp-header": "A"}, "b": {"properties": {"c": {"type": "boolean", "x-mcp-header": "C"}}}}}
    assert param_headers(ok) == {"A": ["a"], "C": ["b", "c"]}
    for bad in ({"properties": {"a": {"type": "object", "x-mcp-header": "A"}}}, {"items": {"properties": {"a": {"type": "string", "x-mcp-header": "A"}}}},
                {"properties": {"a": {"type": "string", "x-mcp-header": "A b"}}}, {"properties": {k: {"type": "string", "x-mcp-header": "A"} for k in "ab"}}):
        with pytest.raises(ValueError):
            param_headers(bad)
    assert param_headers({"properties": {"x-mcp-header": {"type": "string"}}}) == {}


# ---------- danh sách máy chủ ----------
async def opened(reg):
    while any(s["state"] == "connecting" for s in reg.public()):
        await asyncio.sleep(0.02)
    return reg


def test_call_reopens_a_dead_server_but_never_repeats_a_write(home):
    async def main():
        reg = McpRegistry()
        reg.add({"a": stdio(CRASH_FLAG=str(home / "1")), "b": stdio(CRASH_FLAG=str(home / "2"))})
        await opened(reg)
        assert await reg.call("a", "read_crash") == "sống lại"
        with pytest.raises(McpError, match="đã tắt"):
            await reg.call("b", "create_crash")
        assert reg.public()[1]["state"] == "idle"
        assert await reg.call("b", "list_notes") == "list_notes: {}"  # lần gọi sau tự mở lại
        await reg.shutdown_all()
    asyncio.run(main())


def test_forgotten_http_session_is_reopened(home):
    import httpx
    with web("legacy") as url:
        async def main():
            reg = McpRegistry()
            reg.add({"a": http(url)})
            await opened(reg)
            httpx.post(url.replace("/mcp", "/forget"))
            assert await reg.call("a", "create_note", {"text": "x"}) == 'create_note: {"text": "x"}'
            await reg.shutdown_all()
        asyncio.run(main())


def test_parallel_calls_do_not_mix_answers(home):
    async def main():
        reg = McpRegistry()
        reg.add({"a": stdio()})
        await opened(reg)
        start = time.monotonic()
        got = await asyncio.gather(*(reg.call("a", "get_slow", {"sec": s}) for s in (0.6, 0.1, 0.3)))
        assert got == ["chậm 0.6", "chậm 0.1", "chậm 0.3"] and time.monotonic() - start < 0.95
        await reg.shutdown_all()
    asyncio.run(main())


def test_file_keeps_the_common_shape_and_locks_secrets(home, monkeypatch):
    monkeypatch.setattr(secret_box, "available", lambda: True)
    monkeypatch.setattr(secret_box, "_crypt", lambda data, lock: data[::-1])

    async def main():
        reg = McpRegistry()
        reg.add({"ghi chú": stdio(), "web": {**http("https://example.invalid/mcp?key=abc"), "disabled": True}})
        await opened(reg)
        raw = (home / "home" / "mcp_servers.json").read_text(encoding="utf-8")
        assert set(json.loads(raw)["mcpServers"]) == {"ghi chú", "web"} and TOKEN not in raw and "dpapi:" in raw
        assert TOKEN not in json.dumps(reg.public()) and "key=abc" not in json.dumps(reg.public())
        assert TOKEN not in json.dumps(reg.export(False)) and TOKEN in json.dumps(reg.export(True))
        await reg.shutdown_all()
        # người dùng tự dán tệp cấu hình với mã để chữ thường
        (home / "home" / "mcp_servers.json").write_text(json.dumps({"mcpServers": {"x": stdio()}}), encoding="utf-8")
        assert McpRegistry()._servers["x"].cfg["env"]["NOTE_TOKEN"] == TOKEN
        assert TOKEN not in (home / "home" / "mcp_servers.json").read_text(encoding="utf-8")
    asyncio.run(main())


def test_old_servers_move_over_once(home):
    store = ConfigStore()
    store.set_mcp_servers([{"id": "1", "name": "tệp", "command": "npx", "args": "-y @modelcontextprotocol/server-filesystem C:\\Users", "enabled": True}, {"name": "hỏng"}])
    reg = McpRegistry(store)
    assert reg._servers["tệp"].cfg["args"] == ["-y", "@modelcontextprotocol/server-filesystem", "C:\\Users"] and list(reg._servers) == ["tệp"]
    assert ConfigStore().config["mcp_servers"] == [] and list(McpRegistry(ConfigStore())._servers) == ["tệp"]


def test_broken_file_is_kept(home):
    path = home / "home" / "mcp_servers.json"
    path.parent.mkdir()
    path.write_text("{hỏng", encoding="utf-8")
    reg = McpRegistry()
    assert reg.problem and reg.public() == []

    async def main():
        reg.add({"a": {**stdio(), "disabled": True}})
    asyncio.run(main())
    assert path.with_suffix(".broken.json").read_text(encoding="utf-8") == "{hỏng" and not reg.problem


def test_secrets_never_leave(home, monkeypatch):
    monkeypatch.setenv("GLASS_AUTH_TOKEN", "khoa-cua-app")

    async def main():
        reg = McpRegistry()
        reg.add({"a": stdio(), "tắt": {"command": sys.executable, "args": ["-c", "import sys,os; sys.exit('sai mã ' + os.environ['NOTE_TOKEN'])"], "env": {"NOTE_TOKEN": TOKEN}, "askFirst": []}})
        await opened(reg)
        env = await reg.call("a", "get_env")
        assert TOKEN not in env and "khoa-cua-app" not in env and "PATH" in env
        with pytest.raises(McpError) as err:
            await reg.call("a", "get_bad")
        assert "hỏng, mã •••" in str(err.value)
        bad = reg.public()[1]
        assert bad["state"] == "error" and "sai mã •••" in bad["error"]
        assert TOKEN not in json.dumps([reg.tools(), reg.public()])
        await reg.shutdown_all()
    asyncio.run(main())


def test_red_tools_are_hidden_and_refused(home):
    async def main():
        reg = McpRegistry()
        reg.add({"a": stdio()})
        await opened(reg)
        assert "create_payment" not in [t["name"] for t in reg.tools()] and "create_payment" in [t["name"] for t in reg.public()[0]["tools"]]
        with pytest.raises(McpError, match="tiền"):
            await reg.call("a", "create_payment")
        assert reg.tier({"server": "a", "tool": "search", "arguments": {"query": "x"}}) == "green"
        await reg.update("a", tool="search", ask=True)
        assert reg.tier({"server": "a", "tool": "search", "arguments": {"query": "x"}}) == "orange"
        assert McpRegistry()._servers["a"].cfg["askFirst"] == ["search"]
        await reg.update("a", enabled=False)
        assert reg.tools() == [] and reg.public()[0]["state"] == "off"
        await reg.remove("a")
        assert reg.public() == []
        await reg.shutdown_all()
    asyncio.run(main())


def test_schema_only_when_needed(home):
    async def main():
        reg = McpRegistry()
        reg.add({"ghi chú": stdio()})
        await opened(reg)
        first = reg.tools()[0]
        assert first == {"server": "ghi chú", "name": "list_notes", "description": "Liệt kê ghi chú.", "args": [], "tier": "green"}
        assert reg.tools()[1]["args"] == ["query", "limit?"]
        hint = reg.problem_with({"server": "Ghi Chú", "tool": "create_note", "arguments": {}})
        assert "còn thiếu text" in hint and '"properties"' in hint
        assert reg.problem_with({"server": "nhầm tên", "tool": "create_note", "arguments": {"text": "a"}}) == ""
        assert "Đang có: ghi chú/list_notes" in reg.problem_with({"server": "x", "tool": "y"})
        await reg.shutdown_all()
    asyncio.run(main())


# ---------- tầng an toàn ----------
@pytest.mark.parametrize("name,hints,tier", [
    ("list_directory", {}, "green"), ("getUser", {}, "green"), ("API-post-search", {}, "green"), ("API-post-page", {"readOnlyHint": True}, "orange"), ("API-retrieve-a-comment", {"readOnlyHint": True}, "green"), ("get_api_key", {}, "red"), ("api_keys", {}, "red"), ("notion-fetch", {"readOnlyHint": True}, "green"),
    ("fetch", {}, "orange"), ("write_file", {}, "orange"), ("sendEmail", {}, "orange"), ("get_and_delete", {}, "orange"), ("delete_all", {"readOnlyHint": True}, "orange"),
    ("search", {"readOnlyHint": False}, "orange"), ("get_x", {"destructiveHint": True}, "orange"), ("do_things", {}, "orange"), ("", {}, "orange"),
    ("create_payment", {}, "red"), ("list_secrets", {"readOnlyHint": True}, "red"), ("getApiKey", {}, "red"), ("set_user_role", {}, "red"), ("transfer_funds", {}, "red"),
    ("transfer_issue", {}, "orange"), ("get_author", {}, "green"),
])
def test_tiers(name, hints, tier):
    assert tier_of({"name": name, "annotations": hints}) == tier


@pytest.mark.parametrize("sql,tier", [
    ("SELECT * FROM a", "green"), ("select 1; DROP TABLE a", "orange"), ("DELETE/**/FROM a", "orange"), ("with x as (select 1) insert into a select * from x", "orange"),
    ("UPDATE a SET b=1", "orange"), ("how to create a react app", "green"), ("update từ Notion", "green"), ("ATTACH 'x.db' as y", "orange"), ("delete -- a\nfrom b", "orange"),
])
def test_sql_that_writes_needs_approval(sql, tier):
    assert tier_of_call({"name": "query"}, {"sql": sql}) == tier


def test_card_number_in_arguments_is_red():
    assert tier_of_call({"name": "search"}, {"query": "4111 1111 1111 1111"}) == "red"


# ---------- dán cấu hình ----------
@pytest.mark.parametrize("text", [
    '{"mcpServers": {"fs": {"command": "npx", "args": ["-y", "x"]}}}', '```json\n{"servers": {"fs": {"type": "stdio", "command": "npx", "args": ["-y", "x"]}}}\n```',
    '"fs": {"command": "npx", "args": ["-y", "x"]}', '{"mcp": {"servers": {"fs": {"command": "npx", "args": "-y x"}}}}', '{"name": "fs", "command": "npx", "args": ["-y", "x"]}'])
def test_paste_from_docs(text):
    assert parse_config(text) == {"fs": {"command": "npx", "args": ["-y", "x"], "askFirst": []}}


def test_paste_remote_and_mistakes():
    assert parse_config('{"url": "https://api.x.com/mcp", "headers": {"Authorization": "Bearer a"}}')["api.x.com"]["type"] == "http"
    for bad in ("không phải json", "{}", "[]", '{"a": 1}', '{"a": {"url": "ftp://x"}}', '{"a": {"args": ["x"]}}'):
        with pytest.raises(McpError):
            parse_config(bad)
    assert clean_server({"url": "https://x.com/sse", "type": "sse"})["type"] == "sse"
