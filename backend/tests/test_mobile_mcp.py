"""Điện thoại gọi công cụ MCP của PC: chỉ qua kết nối mã hóa, Tầng Cam phải cho phép đúng lượt đó, không lộ cấu hình."""
import asyncio
import json
from types import SimpleNamespace

import mobile_bridge
from mcp.registry import McpRegistry
from test_mcp import TOKEN, home, opened, stdio  # noqa: F401


def talk(tmp_path, steps, *, secure=True, settings=None):
    """Chạy `steps(send)` với cầu nối thật và điện thoại giả; `send` trả về gói PC trả lời."""
    async def main():
        registry = McpRegistry()
        registry.add({"ghi chú": stdio()})
        await opened(registry)

        async def emit(_evt):
            pass
        bridge = mobile_bridge.MobileBridge(tmp_path / "cầu", emit, mcp=registry)
        bridge.settings.update(settings or {})

        def phone(device_id):
            got = asyncio.Queue()

            async def send(kind, payload=None, _sender=None):
                await got.put((kind, payload))
                return True
            client = SimpleNamespace(id=device_id, secure=secure, device_name="Điện thoại", send=send)

            async def ask(kind, **payload):
                await bridge._dispatch(client, kind, payload)
                return await asyncio.wait_for(got.get(), 10)
            return ask
        try:
            await steps(phone)
        finally:
            await registry.shutdown_all()
    asyncio.run(main())


def test_lists_and_reads(home, tmp_path):
    async def steps(phone):
        ask = phone("a")
        kind, listing = await ask("mcp_list_request")
        tools = {t["name"]: t for t in listing["servers"][0]["tools"]}
        assert kind == "mcp_list" and tools["search"]["tier"] == "green" and tools["create_note"]["tier"] == "orange" and "create_payment" not in tools
        assert TOKEN not in json.dumps(listing) and "command" not in json.dumps(listing)
        kind, result = await ask("mcp_call", id="1", server="ghi chú", tool="search", arguments={"query": "Tết"})
        assert (kind, result["id"], result["state"]) == ("mcp_result", "1", "done") and "Tết" in result["text"]
        assert "còn thiếu query" in (await ask("mcp_call", id="2", server="ghi chú", tool="search"))[1]["text"]
        assert (await ask("mcp_call", id="3", server="ghi chú", tool="create_payment", arguments={}))[1]["state"] == "red"
    talk(tmp_path, steps)


def test_writing_needs_the_very_call_to_be_allowed(home, tmp_path):
    async def steps(phone):
        ask, other = phone("a"), phone("b")
        call = {"id": "1", "server": "ghi chú", "tool": "create_note", "arguments": {"text": "Mua bánh"}}
        _, first = await ask("mcp_call", **call)
        assert first["state"] == "ask" and first["text"] == "Dùng công cụ create_note của ghi chú\ntext: Mua bánh"
        assert (await other("mcp_call", **call, ask=first["ask"]))[1]["state"] == "ask"  # máy khác không dùng ké được mã
        _, again = await ask("mcp_call", **call)
        assert (await ask("mcp_call", **{**call, "arguments": {"text": "Xóa hết"}}, ask=again["ask"]))[1]["state"] == "ask"  # đổi nội dung thì hỏi lại
        _, last = await ask("mcp_call", **call)
        assert (await ask("mcp_call", **call, ask=last["ask"]))[1]["state"] == "done"
        assert (await ask("mcp_call", **call, ask=last["ask"]))[1]["state"] == "ask"  # mã chỉ dùng một lần
    talk(tmp_path, steps)


def test_refused_without_encryption_or_when_commands_are_off(home, tmp_path):
    async def steps(phone):
        ask = phone("a")
        assert (await ask("mcp_list_request"))[1]["servers"] == []
        assert (await ask("mcp_call", id="1", server="ghi chú", tool="search", arguments={"query": "a"}))[1]["state"] == "error"
    talk(tmp_path, steps, secure=False)
    talk(tmp_path, steps, settings={"accept_voice_agent": False})
