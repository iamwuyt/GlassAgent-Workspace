"""Đồng bộ API key PC ⇄ điện thoại: chỉ thêm key chưa có, trùng bỏ qua, đã có giữ nguyên."""
import asyncio
import json
from types import SimpleNamespace

from config_store import ConfigStore

import key_sync
from mobile_bridge import MobileBridge, MobileClient


class FakeWs:
    url = SimpleNamespace(scheme="wss")  # API key chỉ đi qua kết nối TLS

    def __init__(self):
        self.sent = []

    async def send_text(self, text):
        self.sent.append(json.loads(text))


def _store(tmp_path):
    # Mỗi bài kiểm thử dùng thư mục dữ liệu riêng
    import os
    old = os.environ.get("APPDATA")
    os.environ["APPDATA"] = str(tmp_path / "cfg")
    try:
        return ConfigStore()
    finally:
        if old is not None:
            os.environ["APPDATA"] = old


def _keys(store, prov):
    return [k["key"] for k in store.config["providers"][prov]["keys"]]


def test_import_only_adds_missing(tmp_path):
    store = _store(tmp_path)
    store.add_api_key("gemini", "Key cũ", "AIzaOLD1234567890")
    old = dict(store.config["providers"]["gemini"]["keys"][0])
    res = key_sync.import_keys(store, [
        {"provider": "gemini", "key": " AIzaOLD1234567890\n"},  # trùng (sau khi làm sạch)
        {"provider": "gemini", "key": "AIzaNEW1234567890"},
        {"provider": "groq", "key": "Bearer gsk_abc123456789"},
        {"provider": "groq", "key": "gsk_abc123456789"},  # trùng trong chính gói gửi
        {"provider": "khongco", "key": "xyz"},
        {"provider": "gemini", "key": ""},
        "rác",
    ], "Pixel 9")
    assert res["added"] == 2
    assert res["skipped"] == 2
    assert res["unsupported"] == ["khongco"]
    assert _keys(store, "gemini") == ["AIzaOLD1234567890", "AIzaNEW1234567890"]
    assert _keys(store, "groq") == ["gsk_abc123456789"]
    # Key đã có giữ nguyên hoàn toàn
    assert store.config["providers"]["gemini"]["keys"][0] == old
    assert store.config["providers"]["gemini"]["keys"][1]["label"] == "Từ Pixel 9"


def test_export_lists_all_keys(tmp_path):
    store = _store(tmp_path)
    store.add_api_key("gemini", "G", "AIzaA")
    e = store.add_api_key("anthropic", "C", "sk-ant-B")
    store.update_api_key("anthropic", e["id"], enabled=False)
    out = key_sync.export_keys(store)
    assert {"provider": "gemini", "key": "AIzaA", "label": "G"} in out
    assert {"provider": "anthropic", "key": "sk-ant-B", "label": "C"} in out


def _bridge(tmp_path, store):
    async def emit(_):
        return None

    return MobileBridge(
        tmp_path / "bridge",
        emit,
        key_export=lambda: key_sync.export_keys(store),
        key_import=lambda keys, dev: key_sync.import_keys(store, keys, dev),
    )


def test_pc_pulls_keys_from_phone(tmp_path):
    store = _store(tmp_path)
    store.add_api_key("gemini", "G", "AIzaPC")
    bridge = _bridge(tmp_path, store)
    ws = FakeWs()
    client = MobileClient(ws, {"deviceName": "Pixel"}, "1.2.3.4:5")
    bridge.clients[client.id] = client

    async def run():
        task = asyncio.create_task(bridge.request_keys())
        await asyncio.sleep(0.05)
        assert ws.sent[-1]["type"] == "key_sync_request"
        await bridge._dispatch(client, "key_sync", {"source": "android", "keys": [
            {"provider": "gemini", "key": "AIzaPC"},
            {"provider": "gemini", "key": "AIzaPHONE"},
        ]})
        return await task

    res = asyncio.run(run())
    assert res["ok"] and res["added"] == 1 and res["skipped"] == 1
    assert _keys(store, "gemini") == ["AIzaPC", "AIzaPHONE"]


def test_unrequested_key_sync_is_ignored(tmp_path):
    store = _store(tmp_path)
    bridge = _bridge(tmp_path, store)
    client = MobileClient(FakeWs(), {}, "")
    bridge.clients[client.id] = client
    asyncio.run(bridge._dispatch(client, "key_sync", {"keys": [{"provider": "gemini", "key": "AIzaX"}]}))
    assert _keys(store, "gemini") == []


def test_phone_refused_and_timeout(tmp_path):
    store = _store(tmp_path)
    bridge = _bridge(tmp_path, store)
    client = MobileClient(FakeWs(), {}, "")
    bridge.clients[client.id] = client

    async def refused():
        task = asyncio.create_task(bridge.request_keys())
        await asyncio.sleep(0.05)
        await bridge._dispatch(client, "key_sync", {"refused": True, "message": "Đang tắt"})
        return await task

    assert asyncio.run(refused()) == {"ok": False, "error": "Đang tắt"}
    res = asyncio.run(bridge.request_keys(timeout=0.1))
    assert not res["ok"] and "cập nhật" in res["error"]


def test_phone_pulls_keys_from_pc(tmp_path):
    store = _store(tmp_path)
    store.add_api_key("deepseek", "D", "sk-deep")
    bridge = _bridge(tmp_path, store)
    ws = FakeWs()
    client = MobileClient(ws, {}, "")
    asyncio.run(bridge._dispatch(client, "key_sync_request", {"from": "android"}))
    msg = ws.sent[-1]
    assert msg["type"] == "key_sync" and msg["payload"]["source"] == "pc"
    assert {"provider": "deepseek", "key": "sk-deep", "label": "D"} in msg["payload"]["keys"]


def test_no_phone(tmp_path):
    bridge = _bridge(tmp_path, _store(tmp_path))
    res = asyncio.run(bridge.request_keys())
    assert not res["ok"]
