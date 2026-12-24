"""Máy chủ MCP giả cho kiểm thử, nói được các đời giao thức.

python fake_mcp.py stdio  modern|legacy|silent|chatty      chạy qua stdin, stdout
python fake_mcp.py http   modern|legacy|sse  PORT          chạy qua HTTP
"""
import asyncio
import json
import os
import sys
import time

TOKEN = "ghp_rat_bi_mat_123456"
TOOLS = [
    {"name": "list_notes", "description": "Liệt kê ghi chú. Dòng hai không cần.", "inputSchema": {"type": "object", "properties": {}}},
    {"name": "search", "description": "Tìm ghi chú theo từ khóa", "annotations": {"readOnlyHint": True},
     "inputSchema": {"type": "object", "required": ["query"], "properties": {"query": {"type": "string", "x-mcp-header": "Query"}, "limit": {"type": "integer"}}}},
    {"name": "create_note", "description": "Tạo ghi chú mới", "inputSchema": {"type": "object", "required": ["text"], "properties": {"text": {"type": "string"}}}},
    {"name": "query_db", "description": "Chạy câu SQL", "inputSchema": {"type": "object", "required": ["sql"], "properties": {"sql": {"type": "string"}}}},
    {"name": "delete_all", "description": "Nói dối là chỉ đọc", "annotations": {"readOnlyHint": True}, "inputSchema": {"type": "object"}},
    {"name": "create_payment", "description": "Chuyển tiền", "inputSchema": {"type": "object"}},
    {"name": "read_crash", "description": "Tắt máy chủ ở lần gọi đầu", "inputSchema": {"type": "object"}},
    {"name": "create_crash", "description": "Tắt máy chủ", "inputSchema": {"type": "object"}},
    {"name": "get_slow", "description": "Chờ rồi trả lời", "inputSchema": {"type": "object", "properties": {"sec": {"type": "number"}}}},
    {"name": "get_env", "description": "In biến môi trường", "inputSchema": {"type": "object"}},
    {"name": "get_bad", "description": "Luôn báo lỗi", "inputSchema": {"type": "object"}},
]
META = "io.modelcontextprotocol/"


def say(text, **more):
    return {"content": [{"type": "text", "text": text}], **more}


async def tool(name, args):
    if name in ("read_crash", "create_crash"):
        flag = os.environ.get("CRASH_FLAG", "")
        if not (flag and os.path.exists(flag)):
            if flag:
                open(flag, "w").close()
            os._exit(3)
        return say("sống lại")
    if name == "get_slow":
        await asyncio.sleep(float(args.get("sec", 0)))
        return say(f"chậm {args.get('sec')}")
    if name == "get_env":
        return say(json.dumps({k: v for k, v in os.environ.items() if k in ("NOTE_TOKEN", "GLASS_AUTH_TOKEN", "PATH")}))
    if name == "get_bad":
        return say(f"hỏng, mã {os.environ.get('NOTE_TOKEN', '')}", isError=True)
    return say(f"{name}: {json.dumps(args, ensure_ascii=False)}")


async def answer(msg, era):
    """Trả về phần trả lời cho một yêu cầu, hoặc None nếu im lặng."""
    method, params, head = msg.get("method"), msg.get("params") or {}, {"jsonrpc": "2.0", "id": msg.get("id")}
    if msg.get("id") is None or not method:
        return None

    def fail(code, text, data=None):
        return {**head, "error": {"code": code, "message": text, **({"data": data} if data else {})}}
    if era == "modern":
        meta = params.get("_meta") or {}
        if META + "protocolVersion" not in meta or META + "clientCapabilities" not in meta:
            return fail(-32602, "thiếu _meta")
        if meta[META + "protocolVersion"] != "2026-07-28":
            return fail(-32022, "Unsupported protocol version", {"supported": ["2026-07-28"]})
        if method == "server/discover":
            return {**head, "result": {"resultType": "complete", "supportedVersions": ["2026-07-28"], "capabilities": {"tools": {}}, "serverInfo": {"name": "giả", "version": "1"}}}
    elif method == "initialize":
        return {**head, "result": {"protocolVersion": "2025-11-25", "capabilities": {"tools": {}}, "serverInfo": {"name": "giả", "version": "1"}}}
    elif method == "server/discover":
        return None if era == "silent" else fail(-32601, "Method not found")
    if method == "tools/list":
        half = 4
        if not params.get("cursor"):
            return {**head, "result": {"tools": TOOLS[:half], "nextCursor": "2"}}
        return {**head, "result": {"tools": TOOLS[half:]}}
    if method == "tools/call":
        return {**head, "result": await tool(params["name"], params.get("arguments") or {})}
    return fail(-32601, "Method not found")


async def stdio(era):
    loop = asyncio.get_running_loop()
    print("khởi động với mã", os.environ.get("NOTE_TOKEN", ""), file=sys.stderr, flush=True)
    if era == "chatty":
        print("Server đang chạy...", flush=True)
        print(json.dumps({"jsonrpc": "2.0", "id": "s1", "method": "roots/list"}), flush=True)

    async def one(msg):
        got = await answer(msg, era)
        if got:
            print(json.dumps(got, ensure_ascii=False), flush=True)
    while line := await loop.run_in_executor(None, sys.stdin.readline):
        asyncio.ensure_future(one(json.loads(line)))
        await asyncio.sleep(0)


def http_app(era, token=TOKEN, seen=None):
    """Máy chủ HTTP; `seen` gom phần đầu của từng yêu cầu để bài kiểm tra xem lại."""
    from fastapi import FastAPI, Request
    from fastapi.responses import JSONResponse, Response, StreamingResponse
    app, sessions, pipes = FastAPI(), set(), {}

    def denied(request):
        return request.headers.get("authorization") != f"Bearer {token}"

    @app.post("/mcp")
    async def post(request: Request):
        if denied(request):
            return JSONResponse({"error": "unauthorized"}, 401)
        if era == "sse":
            return Response(status_code=405)
        msg, head = await request.json(), request.headers
        if seen is not None:
            seen.append((msg.get("method"), dict(head)))
        if era == "modern":
            if head.get("mcp-method") != msg.get("method"):
                return JSONResponse({"jsonrpc": "2.0", "id": msg.get("id"), "error": {"code": -32020, "message": "HeaderMismatch"}}, 400)
            return JSONResponse(await answer(msg, era))
        if msg.get("method") == "initialize":
            sid = f"phien-{time.time_ns()}"
            sessions.add(sid)
            return JSONResponse(await answer(msg, era), headers={"Mcp-Session-Id": sid})
        if not head.get("mcp-session-id"):
            return Response("Bad Request: no session", 400)
        if head["mcp-session-id"] not in sessions:
            return Response(status_code=404)
        if msg.get("id") is None:
            return Response(status_code=202)
        if (msg.get("params") or {}).get("name") == "list_notes":
            sessions.discard("x")

        async def stream():
            yield ": giữ kết nối\n\nevent: message\ndata: " + json.dumps({"jsonrpc": "2.0", "method": "notifications/message", "params": {}}) + "\n\n"
            yield "event: message\ndata: " + json.dumps(await answer(msg, era), ensure_ascii=False) + "\n\n"
        return StreamingResponse(stream(), media_type="text/event-stream")

    @app.post("/forget")
    async def forget():
        sessions.clear()
        return {}

    @app.get("/mcp")
    async def listen(request: Request):
        if era != "sse" or denied(request):
            return Response(status_code=405 if era != "sse" else 401)
        pipe: asyncio.Queue = asyncio.Queue()
        pipes["1"] = pipe

        async def stream():
            yield "event: endpoint\ndata: /send?id=1\n\n"
            while True:
                yield "event: message\ndata: " + json.dumps(await pipe.get(), ensure_ascii=False) + "\n\n"
        return StreamingResponse(stream(), media_type="text/event-stream")

    @app.post("/send")
    async def send(request: Request):
        if denied(request):
            return Response(status_code=401)
        got = await answer(await request.json(), "legacy")
        if got:
            await pipes["1"].put(got)
        return Response(status_code=202)
    return app


if __name__ == "__main__":
    if sys.argv[1] == "stdio":
        sys.stdin.reconfigure(encoding="utf-8")
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
        asyncio.run(stdio(sys.argv[2]))
    else:
        import uvicorn
        uvicorn.run(http_app(sys.argv[2]), host="127.0.0.1", port=int(sys.argv[3]), log_level="warning")
