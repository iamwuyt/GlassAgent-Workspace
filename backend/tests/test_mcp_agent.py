"""Agent dùng công cụ MCP: chọn được công cụ, hỏi trước việc ghi, chặn Tầng Đỏ, và không vượt 8.000 token."""
import asyncio
import json

import pytest
from fastapi.testclient import TestClient

import agent_engine
import context_packer
import run_log
from mcp.registry import McpRegistry
from test_agent_reliability import DONE, engine, script  # noqa: F401
from test_mcp import TOKEN, home, http, opened, stdio, web  # noqa: F401
from test_orange import decide
from test_safety import calm  # noqa: F401


def call(tool, thought="gọi", **arguments):
    return {"thought": thought, "action": {"type": "mcp_call", "server": "ghi chú", "tool": tool, "arguments": arguments}}


def run(engine, replies, prompt="Tìm ghi chú Tết", mode="mcp_tools"):
    engine.mcp = McpRegistry()
    asked = script(engine, [{"mode": mode, "plan": ["x"]}, *replies])
    events = []

    async def main():
        engine.mcp.add({"ghi chú": stdio()})
        await opened(engine.mcp)
        sid = engine.store.create_session()["id"]

        async def emit(evt):
            events.append(evt)
        await engine.start_run(sid, prompt, emit, autonomy_mode="full_auto")
        await asyncio.wait_for(engine._current_task, 20)
        await engine.mcp.shutdown_all()
        return sid
    sid = asyncio.run(main())
    return events, run_log.read(sid), asked, sid


def test_reads_without_chrome_or_asking(home, engine):
    async def no_chrome(*_a, **_k):
        raise AssertionError("không được mở Chrome")
    engine.cdp.ensure_browser = engine.cdp.goto = engine.cdp.get_snapshot = no_chrome
    events, log, asked, sid = run(engine, [call("search", query="Tết"), DONE])
    steps = [e for e in log if e["kind"] == "step"]
    assert [(s["action"], s["tier"], s["status"]) for s in steps] == [("mcp_call", "green", "ok")]
    assert not [e for e in events if e["type"] == "approval_required"]
    prompts = [json.dumps(a, ensure_ascii=False, default=str) for a in asked]
    assert "ghi chú/search(query, limit?): Tìm ghi chú theo từ khóa" in prompts[0] and "create_payment" not in prompts[0]
    assert '"properties"' not in prompts[0].replace("\\", "") and "search: {" in prompts[-1].replace("\\", "")
    assert TOKEN not in "".join(prompts) + json.dumps(events, ensure_ascii=False, default=str) + json.dumps(log) + json.dumps(engine.store.get_session(sid))


@pytest.mark.parametrize("decision,status", [("deny", "denied"), ("allow_once", "ok")])
def test_writing_always_asks_and_shows_everything(home, engine, decision, status):
    engine.store.config["settings"]["orange_ask"] = False
    engine.store.config["always_allowed_actions"] = ["mcp_call"]
    cards = decide(engine, decision)
    _, log, *_ = run(engine, [call("create_note", text="Mua bánh chưng"), DONE])
    assert [c["description"] for c in cards] == ["Dùng công cụ create_note của ghi chú\ntext: Mua bánh chưng"] and cards[0]["can_always"] is False
    assert [e["status"] for e in log if e["kind"] == "step"] == [status]
    assert "bánh chưng" not in json.dumps([e.get("title") for e in log] + [e.get("detail") for e in log], ensure_ascii=False)


def test_sql_that_writes_asks(home, engine):
    cards = decide(engine, "deny")
    run(engine, [call("query_db", sql="select 1"), call("query_db", sql="drop table a"), DONE])
    assert len(cards) == 1


def test_missing_arguments_bring_the_schema_not_a_card(home, engine):
    cards = decide(engine, "allow_once")
    _, log, asked, _ = run(engine, [call("create_note"), call("create_note", text="a"), DONE])
    assert len(cards) == 1 and [e["status"] for e in log if e["kind"] == "step"] == ["ok"]
    assert "còn thiếu text" in json.dumps(asked[2], ensure_ascii=False, default=str)


def test_money_tools_are_locked(home, engine):
    held = []

    async def hold(_emit, kind, _title, body, **_kw):
        held.append((kind, body))
        return False
    engine._hold = hold
    run(engine, [call("create_payment"), DONE])
    assert held and held[0][0] == "red" and "quyền quản trị" in held[0][1]


def test_falls_back_to_chrome_when_no_tool_is_connected(engine, home):
    engine.mcp = McpRegistry()
    seen = []

    async def loop(*_a, tools_only=False, **_k):
        seen.append(tools_only)
        return {"status": "done", "summary": "Xong việc này rồi, không cần làm gì thêm nữa."}
    engine._run_browser_cdp_loop = loop
    script(engine, [{"mode": "mcp_tools", "plan": ["x"]}])

    async def main():
        async def emit(_evt):
            pass
        await engine.start_run(engine.store.create_session()["id"], "việc", emit)
        await asyncio.wait_for(engine._current_task, 20)
    asyncio.run(main())
    assert seen == [False]


def test_many_tools_stay_inside_eight_thousand_tokens():
    tools = [{"server": f"máy chủ {i // 40}", "name": f"tool_{i}_with_a_long_name", "description": "Mô tả khá dài về việc công cụ này làm " * 3, "args": ["query", "limit?", "cursor?"]} for i in range(400)]
    tools[333]["description"] = "Đặt lịch họp trên Google Calendar"
    block = context_packer.tools_block(tools, 900, "đặt lịch họp ngày mai")
    assert context_packer.estimate_tokens(block) <= 900 and block.startswith("- máy chủ 8/tool_333") and "- Còn có: " in block
    section = context_packer.Section("CÔNG CỤ MCP:", limit=2400, floor=300, rank=2, render=lambda size: context_packer.tools_block(tools, size, "x"))
    page = context_packer.Section("TRANG:", "chữ trên trang " * 5000, limit=3800, floor=2200, rank=3)
    goal = context_packer.Section("Yêu cầu:", "việc " * 3000, floor=900, rank=1, from_user=True)
    for system in (agent_engine.MCP_SYSTEM_PROMPT, agent_engine.BROWSER_CDP_SYSTEM_PROMPT, agent_engine.COORDINATOR_SYSTEM_PROMPT):
        assert context_packer.pack(system, [goal, section, page], output=1400).tokens <= context_packer.TOTAL_TOKENS
    assert context_packer.tools_block([], 900) == ""


def test_api(home, monkeypatch):
    import main
    monkeypatch.setattr(main, "mcp_servers", McpRegistry())
    with TestClient(main.app, headers={"X-Glass-Token": main.AUTH_TOKEN}) as client:
        assert client.get("/api/mcp").json()["servers"] == []
        bad = client.post("/api/mcp", json={"config": "abc"})
        assert bad.status_code == 400 and "JSON" in bad.json()["detail"]
        cfg = {k: v for k, v in stdio().items() if k != "askFirst"}
        assert client.post("/api/mcp", json={"config": json.dumps({"ghi chú": cfg})}).json()["servers"][0]["state"] == "connecting"
        got = client.post("/api/mcp/ghi chú/test").json()
        assert got["ok"] and got["servers"][0]["state"] == "on" and {t["tier"] for t in got["servers"][0]["tools"]} == {"green", "orange", "red"}
        got = client.patch("/api/mcp/ghi chú", json={"tool": "search", "ask": True}).json()["servers"][0]
        assert next(t for t in got["tools"] if t["name"] == "search")["raised"] is True
        assert client.patch("/api/mcp/ghi chú", json={"enabled": False}).json()["servers"][0]["state"] == "off"
        assert client.post("/api/mcp/ghi chú/test").json()["ok"] is False
        assert TOKEN not in client.get("/api/backup/export").text and TOKEN in client.get("/api/backup/export?include_keys=true").text
        assert client.delete("/api/mcp/ghi chú").json()["servers"] == [] and client.delete("/api/mcp/x").status_code == 404
