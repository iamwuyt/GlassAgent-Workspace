"""Kiểm thử API backend (FastAPI) và luồng chạy qua WebSocket với LLM giả lập."""
import os
import time

import pytest
from fastapi.testclient import TestClient

import fake_llm
import main

TOKEN = os.environ["GLASS_AUTH_TOKEN"]
H = {"X-Glass-Token": TOKEN}


@pytest.fixture(scope="module")
def client():
    # Không chạy lifespan (không mở cầu nối điện thoại/lịch chạy) — chỉ thử API
    c = TestClient(main.app)
    yield c


@pytest.fixture
def keys(client):
    """3 key: Groq (Điều phối) + 2 Gemini (Sub-Agent). Dọn sạch sau mỗi bài."""
    made = []
    for prov, label, raw in (("groq", "Groq chính", "gsk_test_coordinator_key"),
                             ("gemini", "Gemini 1", "AIza_test_sub_1"),
                             ("gemini", "Gemini 2", "AIza_test_sub_2")):
        r = client.post("/api/keys", json={"provider": prov, "label": label, "api_key": raw}, headers=H)
        assert r.status_code == 200
        made.append((prov, r.json()["key_id"]))
    yield made
    for prov, kid in made:
        client.delete(f"/api/keys/{prov}/{kid}", headers=H)
    client.put("/api/settings", json={"key_roles_enabled": False, "coordinator_key": "", "ai_profile": "thorough"}, headers=H)


def test_auth_required(client):
    assert client.get("/api/health").status_code == 200
    assert client.get("/api/config").status_code == 401
    assert client.get("/api/config", headers={"X-Glass-Token": "sai"}).status_code == 401
    assert client.get("/api/config", headers=H).status_code == 200


def test_keys_are_masked_and_editable(client, keys):
    cfg = client.get("/api/config", headers=H).json()
    groq_keys = cfg["providers"]["groq"]["keys"]
    assert all("key" not in k for k in groq_keys)
    assert any(k["masked_key"].startswith("gsk_te") for k in groq_keys)
    prov, kid = keys[1]
    r = client.patch(f"/api/keys/{prov}/{kid}", json={"enabled": False, "label": "Đã tắt"}, headers=H)
    assert r.status_code == 200
    k = [k for k in r.json()["config"]["providers"][prov]["keys"] if k["id"] == kid][0]
    assert k["enabled"] is False and k["label"] == "Đã tắt"
    assert client.patch(f"/api/keys/{prov}/khongco", json={"enabled": True}, headers=H).status_code == 404
    assert client.post("/api/keys", json={"provider": "khongco", "api_key": "x"}, headers=H).status_code == 400
    assert client.post("/api/keys", json={"provider": "groq", "api_key": "   "}, headers=H).status_code == 400


def test_key_mode_settings_roundtrip(client, keys):
    coord = f"{keys[0][0]}:{keys[0][1]}"
    r = client.put("/api/settings", json={"key_roles_enabled": True, "coordinator_key": coord}, headers=H)
    assert r.status_code == 200
    s = r.json()["config"]["settings"]
    assert s["key_roles_enabled"] is True and s["coordinator_key"] == coord
    d = client.get("/api/key-roles", headers=H).json()
    assert d["enabled"] and d["coordinator"]["ref"] == coord
    assert [x["ref"] for x in d["subagents"]] == [f"gemini:{keys[1][1]}", f"gemini:{keys[2][1]}"]


def test_ai_profile_setting(client):
    for prof in ("fast", "thorough", "careful"):
        r = client.put("/api/settings", json={"ai_profile": prof}, headers=H)
        assert r.json()["config"]["settings"]["ai_profile"] == prof


def test_sessions_crud(client):
    s = client.post("/api/sessions", json={"title": "Phiên thử"}, headers=H).json()["session"]
    sid = s["id"]
    assert any(x["id"] == sid for x in client.get("/api/sessions", headers=H).json()["sessions"])
    r = client.patch(f"/api/sessions/{sid}", json={"title": "Đổi tên", "pinned": True}, headers=H)
    assert r.json()["session"]["title"] == "Đổi tên" and r.json()["session"]["pinned"] is True
    assert client.patch("/api/sessions/khongco", json={"title": "x"}, headers=H).status_code == 404
    client.delete(f"/api/sessions/{sid}", headers=H)
    assert not any(x["id"] == sid for x in client.get("/api/sessions", headers=H).json()["sessions"])


def test_playbooks_memories_schedules(client):
    pb = client.post("/api/playbooks", json={"title": "Tra giá vàng", "keywords": ["vàng"], "steps": ["Mở web"]}, headers=H)
    assert pb.status_code == 200
    items = client.get("/api/playbooks", headers=H).json()
    pid = [p for p in items["playbooks"] if p["title"] == "Tra giá vàng"][0]["id"]
    assert client.delete(f"/api/playbooks/{pid}", headers=H).status_code == 200

    m = client.post("/api/memories", json={"content": "Tôi tên Quýt"}, headers=H)
    assert m.status_code == 200
    mems = client.get("/api/memories", headers=H).json()["memories"]
    mid = [x for x in mems if x["content"] == "Tôi tên Quýt"][0]["id"]
    assert client.delete(f"/api/memories/{mid}", headers=H).status_code == 200

    sc = client.post("/api/schedules", json={"name": "Sáng", "prompt": "Tóm tắt tin", "trigger_type": "daily", "daily_time": "08:00"}, headers=H)
    assert sc.status_code == 200
    scs = client.get("/api/schedules", headers=H).json()["schedules"]
    sch = [x for x in scs if x["name"] == "Sáng"][0]
    r = client.patch(f"/api/schedules/{sch['id']}", json={"enabled": False}, headers=H)
    assert r.status_code == 200
    assert client.delete(f"/api/schedules/{sch['id']}", headers=H).status_code == 200


def test_backup_export_hides_keys(client, keys):
    b = client.get("/api/backup/export", headers=H).json()["backup"]
    assert "gsk_test_coordinator_key" not in str(b)


def _run_ws(client, payload, timeout=20.0):
    events = []
    with client.websocket_connect(f"/ws/agent?token={TOKEN}") as ws:
        first = ws.receive_json()
        assert first["type"] == "state_sync"
        ws.send_json(payload)
        deadline = time.time() + timeout
        while time.time() < deadline:
            ev = ws.receive_json()
            events.append(ev)
            if ev["type"] in ("run_finished", "error"):
                break
    return events


def test_ws_rejects_bad_token(client):
    from starlette.websockets import WebSocketDisconnect
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect("/ws/agent?token=sai") as ws:
            ws.receive_json()


@pytest.mark.parametrize("chat_mode,extra", [
    ("chat", {}),
    ("chat", {"chat_thinking": True}),
    ("agent", {}),
    ("code_studio", {}),
    ("web_builder", {}),
])
def test_ws_run_with_key_mode(client, keys, chat_mode, extra):
    coord = f"{keys[0][0]}:{keys[0][1]}"
    client.put("/api/settings", json={"key_roles_enabled": True, "coordinator_key": coord, "ai_profile": "careful"}, headers=H)
    events = _run_ws(client, {"type": "start_run", "prompt": "Xin chào GlassAgent", "chat_mode": chat_mode, **extra})
    types = [e["type"] for e in events]
    assert "run_started" in types and types[-1] == "run_finished", types
    texts = [e.get("content", "") for e in events if e["type"] == "agent_message"]
    texts += [e.get("message", {}).get("content", "") if isinstance(e.get("message"), dict) else "" for e in events if e["type"] == "message_stream_end"]
    assert any("Xin chào GlassAgent" in t for t in texts), events[-5:]
    # Mọi lượt gọi đều đi qua key Điều phối (Groq) và mức suy nghĩ "high"
    assert fake_llm.CALLS
    assert {c["key"] for c in fake_llm.CALLS} == {"gsk_test_coordinator_key"}
    assert {c["effort"] for c in fake_llm.CALLS} == {"high"}


def test_search_mode_uses_coordinator_key_for_grounding(client, keys, monkeypatch):
    """Bật Tìm kiếm: tìm Google (grounding) theo thứ tự key của chế độ Key API, rồi trả lời bằng key Điều phối."""
    import agent_engine
    seen = []

    async def fake_grounding(q, key, today, models, take_request, note_result):
        assert models[0] == "gemini-3.5-flash-lite" and take_request(models[0])
        note_result(models[0], 200, "")
        seen.append(key)
        return "Kết quả tìm kiếm giả lập: trời nắng."

    async def fake_deep(q, max_results=5):
        return ""
    monkeypatch.setattr(agent_engine, "_gemini_google_search_grounding", fake_grounding)
    monkeypatch.setattr(agent_engine, "_deep_web_search", fake_deep)
    client.put("/api/settings", json={"key_roles_enabled": True, "coordinator_key": f"gemini:{keys[2][1]}"}, headers=H)
    events = _run_ws(client, {"type": "start_run", "prompt": "Thời tiết Hà Nội hôm nay", "chat_mode": "chat", "chat_search": True})
    assert events[-1]["type"] == "run_finished"
    assert seen and seen[0] == "AIza_test_sub_2"  # key Điều phối được thử trước
    assert fake_llm.CALLS and fake_llm.CALLS[-1]["key"] == "AIza_test_sub_2"


def test_compact_and_stop(client):
    s = client.post("/api/sessions", json={"title": "Dài"}, headers=H).json()["session"]
    r = client.post(f"/api/sessions/{s['id']}/compact", headers=H)
    assert r.status_code == 200
    assert client.post("/api/agent/stop", headers=H).status_code == 200
    client.delete(f"/api/sessions/{s['id']}", headers=H)


def test_rpm_and_five_subagent_slots_are_saved_and_cleaned(client, keys):
    refs = [f"{p}:{i}" for p, i in keys]
    r = client.put("/api/settings", json={
        "key_roles_enabled": True, "coordinator_key": refs[0], "coordinator_rpm": -4, "reserve_rpm": 8,
        "subagents": [{"key": refs[2], "model": " gemini-2.5-pro ", "rpm": 12, "thừa": 1}],
    }, headers=H)
    s = r.json()["config"]["settings"]
    assert (s["coordinator_rpm"], s["reserve_rpm"]) == (0, 8)
    assert len(s["subagents"]) == 5
    assert s["subagents"][0] == {"key": refs[2], "model": "gemini-2.5-pro", "rpm": 12}
    d = client.get("/api/key-roles", headers=H).json()
    assert [x["ref"] for x in d["subagents"]] == [refs[2], refs[1]]
    client.put("/api/settings", json={"reserve_rpm": 0, "subagents": []}, headers=H)


def test_phone_is_told_each_step_and_every_change_of_state(monkeypatch):
    """Lệnh từ điện thoại: báo từng bước, câu hỏi duyệt, tạm dừng; nhịp đồng hồ không gửi mỗi giây."""
    import asyncio

    sent = []

    async def on_status(state, message="", **extra):
        sent.append((state, message, {k: v for k, v in extra.items() if v}))

    async def quiet(_evt):
        pass

    monkeypatch.setattr(main, "broadcast", quiet)
    monkeypatch.setattr(main.engine, "was_stopped", lambda _sid: False)
    step = {"kind": "step", "n": 1, "tier": "green", "title": "Mở trang tính"}

    async def scenario():
        emit = main._report_run("s1", on_status)
        for sec, status in ((300, "running"), (299, "running")):
            await emit({"type": "timer_tick", "remaining_sec": sec, "status": status})
        await emit({"type": "log_added", "entries": [{"kind": "run", "title": "việc"}, step]})
        await emit({"type": "approval_required", "description": "Bấm Gửi", "request_id": "q1"})
        await emit({"type": "timer_tick", "remaining_sec": 290, "status": "awaiting_approval"})
        await emit({"type": "timer_tick", "remaining_sec": 290, "status": "running"})
        await emit({"type": "timer_tick", "remaining_sec": 289, "status": "paused_user"})
        await emit({"type": "timer_tick", "remaining_sec": 289, "status": "paused_user"})
        await emit({"type": "status", "status": "paused_user", "message": "Mất mạng. Chờ có mạng lại.", "guard": {"kind": "smart_stop"}})
        await emit({"type": "agent_message", "content": "Đã gửi"})
        await emit({"type": "run_finished"})

    asyncio.run(scenario())
    done = {"step": 1, "action": "Mở trang tính", "limit": 300}
    assert sent == [
        ("running", "", {"remaining": 300, "limit": 300}),
        ("running", "", {**done, "remaining": 299}),
        ("approval", "Bấm Gửi", {**done, "remaining": 299, "ask": "q1"}),
        ("running", "", {**done, "remaining": 290}),
        ("paused", "", {**done, "remaining": 289}),
        ("paused", "Mất mạng. Chờ có mạng lại.", {**done, "remaining": 289, "guard": "smart_stop"}),
        ("done", "Đã gửi", {}),
    ]


def test_phone_control_is_refused_once_the_run_is_over():
    import asyncio
    for action in ("pause", "resume", "stop", "allow", "deny"):
        assert asyncio.run(main._control_mobile_run("không-có", action)) is False


def test_voice_needs_a_wav_and_explains_missing_keys(client, monkeypatch):
    import main
    from llm_providers import NoApiKeyError

    async def no_key(*_a):
        raise NoApiKeyError("x")
    monkeypatch.setattr(main.voice_input, "transcribe", no_key)
    assert client.post("/api/voice/transcribe", content=b"abc", headers=H).status_code == 400
    r = client.post("/api/voice/transcribe", content=b"RIFFxxxx", headers=H)
    assert r.status_code == 400 and "thêm một key" in r.json()["detail"]
    assert client.post("/api/voice/transcribe", content=b"RIFFxxxx").status_code == 401
