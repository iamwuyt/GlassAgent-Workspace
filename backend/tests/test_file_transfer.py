"""Chuyển ảnh, video PC ⇄ điện thoại: chạy cầu nối thật trên cổng tạm, điện thoại giả bằng WebSocket + HTTP."""
import asyncio
import hashlib
import json
import os
import socket

import httpx
import pytest
import websockets

import file_transfer
from file_transfer import parse_range, safe_name, unique_path
from mobile_bridge import MobileBridge


def _free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Phone:
    """Điện thoại giả: ghép nối bằng token, nhận gói WebSocket."""

    def __init__(self, bridge):
        self.bridge = bridge
        self.base = f"http://127.0.0.1:{bridge.port}"

    async def __aenter__(self):
        self.ws = await websockets.connect(f"ws://127.0.0.1:{self.bridge.port}/mobile-bridge", proxy=None)
        await self.ws.send(json.dumps({"type": "auth_hello", "payload": {"token": self.bridge.token, "deviceName": "Pixel"}}))
        self.device_id = (await self.wait("auth_ok"))["deviceId"]
        self.http = httpx.AsyncClient(
            base_url=self.base, trust_env=False, timeout=20,
            headers={"X-Glass-Token": self.bridge.token, "X-Glass-Device": self.device_id},
        )
        return self

    async def __aexit__(self, *_):
        await self.http.aclose()
        await self.ws.close()

    async def wait(self, msg_type):
        while True:
            msg = json.loads(await asyncio.wait_for(self.ws.recv(), 5))
            if msg["type"] == msg_type:
                return msg["payload"]

    @property
    def client(self):
        return self.bridge.clients[self.device_id]


@pytest.fixture
def run(tmp_path):
    events = []

    async def emit(e):
        events.append(e)

    def go(scenario):
        async def main():
            bridge = MobileBridge(tmp_path / "data", emit)
            bridge.settings.update(port=_free_port(), sync_clipboard=False, receive_dir=str(tmp_path / "nhan"))
            await bridge.start()
            for _ in range(100):
                if bridge._server.started:
                    break
                await asyncio.sleep(0.02)
            try:
                async with Phone(bridge) as phone:
                    await scenario(bridge, phone)
            finally:
                await bridge.stop()

        asyncio.run(main())
        return events

    return go


async def _until(cond):
    for _ in range(250):
        if cond():
            return
        await asyncio.sleep(0.02)
    raise AssertionError("quá thời gian chờ")


def test_names(tmp_path):
    assert safe_name("../../etc/Ảnh đẹp.jpg") == "Ảnh đẹp.jpg"
    assert safe_name("C:\\Windows\\a.png") == "a.png"
    assert safe_name('x<>:"|?*.mp4') == "x_______.mp4"
    assert safe_name("CON.jpg") == "_CON.jpg"
    assert safe_name("a" * 300 + ".jpg") == "a" * 120 + ".jpg"
    (tmp_path / "a.jpg").touch()
    (tmp_path / "a (1).jpg").touch()
    assert unique_path(tmp_path, "a.jpg").name == "a (2).jpg"


def test_range():
    assert parse_range("", 10) == 0
    assert parse_range("bytes=4-", 10) == 4
    assert parse_range("bytes=10-", 10) == -1


def test_phone_to_pc(run, tmp_path):
    data = os.urandom(5_000_000)

    async def scenario(bridge, phone):
        async def body():
            for i in range(0, len(data), 60_000):
                yield data[i:i + 60_000]

        for expect in ("Kỳ nghỉ.mp4", "Kỳ nghỉ (1).mp4"):  # gửi trùng tên không ghi đè
            r = await phone.http.post("/files/upload", params={"name": "Kỳ nghỉ.mp4", "size": len(data)}, content=body())
            assert r.status_code == 200, r.text
            assert r.json()["name"] == expect
        got = sorted(p.name for p in (tmp_path / "nhan").iterdir())
        assert got == ["Kỳ nghỉ (1).mp4", "Kỳ nghỉ.mp4"]
        for p in (tmp_path / "nhan").iterdir():
            assert hashlib.sha256(p.read_bytes()).digest() == hashlib.sha256(data).digest()
        t = bridge.files.public()["transfers"][0]
        assert (t["state"], t["device"], t["kind"], t["direction"]) == ("done", "Pixel", "video", "in")

    events = run(scenario)
    assert any(e["type"] == "mobile_file" and e["transfer"]["state"] == "running" for e in events)


def test_upload_rejected(run, tmp_path):
    async def scenario(bridge, phone):
        async def up(name="a.jpg", size=3, headers=None, content=b"abc"):
            return (await phone.http.post("/files/upload", params={"name": name, "size": size}, content=content, headers=headers)).status_code

        assert await up(headers={"X-Glass-Token": "sai"}) == 401
        assert await up(name="virus.exe") == 415
        assert await up(name="ban quet.pdf") == 200  # bản quét giấy tờ gửi thẳng cho PC
        assert await up(size=10**18) == 507
        assert await up(size=2) == 500  # dài hơn đã báo
        assert await up(size=9) == 500  # thiếu byte
        bridge.settings["receive_files"] = False
        assert await up() == 403
        assert [p.name for p in (tmp_path / "nhan").iterdir()] == ["ban quet.pdf"]  # không để lại tệp dở dang

    run(scenario)


def test_upload_dropped_midway(run, tmp_path):
    async def scenario(bridge, phone):
        _, w = await asyncio.open_connection("127.0.0.1", bridge.port)
        w.write((
            "POST /files/upload?id=abcdef1&name=a.mp4&size=1000000 HTTP/1.1\r\nHost: x\r\n"
            f"X-Glass-Token: {bridge.token}\r\nContent-Length: 1000000\r\n\r\n"
        ).encode() + b"x" * 1000)
        await w.drain()
        await _until(lambda: "abcdef1" in bridge.files.items and bridge.files.items["abcdef1"].done)
        w.close()
        await _until(lambda: bridge.files.items["abcdef1"].state == "error")
        assert list((tmp_path / "nhan").iterdir()) == []

    run(scenario)


def test_pc_to_phone_with_resume(run, tmp_path):
    data = os.urandom(3_500_000)
    src = tmp_path / "Ảnh.png"
    src.write_bytes(data)
    (tmp_path / "ghi-chu.txt").write_text("x")

    async def scenario(bridge, phone):
        res = await bridge.files.send_paths([str(src), str(tmp_path / "ghi-chu.txt"), str(tmp_path / "mat.jpg")], phone.client)
        assert res["ok"] and len(res["sent"]) == 1 and len(res["rejected"]) == 2
        push = await phone.wait("file_push")
        assert (push["name"], push["size"], push["mime"]) == ("Ảnh.png", len(data), "image/png")
        t = bridge.files.items[push["id"]]
        await phone.http.post(f"/files/status/{t.id}", json={"state": "waiting"})
        assert t.state == "waiting"
        first = b""
        async with phone.http.stream("GET", push["url"]) as r:
            async for c in r.aiter_bytes():
                first += c
                if len(first) > 1_000_000:
                    break
        r = await phone.http.get(push["url"], headers={"Range": f"bytes={len(first)}-"})
        assert r.status_code == 206
        assert first + r.content == data
        await _until(lambda: t.state == "saving")
        await phone.http.post(f"/files/status/{t.id}", json={"state": "done"})
        assert t.state == "done" and t.done == t.size
        assert (await phone.http.get(push["url"], headers={"X-Glass-Token": "sai"})).status_code == 401

    run(scenario)


def test_cancel_and_disconnect(run, tmp_path):
    src = tmp_path / "a.jpg"
    src.write_bytes(b"123")

    async def scenario(bridge, phone):
        res = await bridge.files.send_paths([str(src), str(src)], phone.client)
        a, b = (x["id"] for x in res["sent"])
        assert await bridge.files.cancel(a)
        assert (await phone.wait("file_cancel"))["id"] == a
        assert (await phone.http.get(f"/files/download/{a}")).status_code == 410
        await phone.ws.close()
        await _until(lambda: bridge.files.items[b].state == "error")
        assert bridge.files.items[a].state == "canceled"

    run(scenario)


def test_500_files_each_way(run, tmp_path):
    src = tmp_path / "pc"
    src.mkdir()
    paths = []
    for i in range(501):
        p = src / f"{i}.jpg"
        p.write_bytes(f"anh {i}".encode())
        paths.append(str(p))

    async def scenario(bridge, phone):
        res = await bridge.files.send_paths(paths, phone.client)
        assert len(res["sent"]) == 500
        assert [r["name"] for r in res["rejected"]] == ["500.jpg"]
        for i in range(500):
            push = await phone.wait("file_push")
            r = await phone.http.get(push["url"])
            assert r.content == f"anh {i}".encode()
            await phone.http.post(f"/files/status/{push['id']}", json={"state": "done"})
            assert bridge.files.items[push["id"]].state == "done"
        for i in range(500):  # nhiều tệp trùng tên vẫn giữ đủ
            r = await phone.http.post("/files/upload", params={"name": f"{i % 250}.jpg", "size": 3}, content=b"abc")
            assert r.status_code == 200
        assert len(list((tmp_path / "nhan").iterdir())) == 500

    run(scenario)


def test_cancel_all(run, tmp_path):
    src = tmp_path / "a.jpg"
    src.write_bytes(b"123")

    async def scenario(bridge, phone):
        await bridge.files.send_paths([str(src)] * 3, phone.client)
        assert await bridge.files.cancel_all() == 3
        assert {t.state for t in bridge.files.items.values()} == {"canceled"}

    run(scenario)


def test_old_phone_app_never_answers(run, tmp_path, monkeypatch):
    monkeypatch.setattr(file_transfer, "ACK_TIMEOUT_SEC", 0.1)
    src = tmp_path / "a.jpg"
    src.write_bytes(b"123")

    async def scenario(bridge, phone):
        tid = (await bridge.files.send_paths([str(src)], phone.client))["sent"][0]["id"]
        await _until(lambda: bridge.files.items[tid].state == "error")
        assert "cập nhật" in bridge.files.items[tid].error

    run(scenario)


def test_thumbnail(run, tmp_path):
    from PIL import Image

    src = tmp_path / "a.png"
    Image.new("RGBA", (800, 400), "red").save(src)
    (tmp_path / "b.heic").write_bytes(b"khong doc duoc")

    async def scenario(bridge, phone):
        sent = (await bridge.files.send_paths([str(src), str(tmp_path / "b.heic")], phone.client))["sent"]
        assert bridge.files.thumbnail(sent[0]["id"])[:2] == b"\xff\xd8"
        assert bridge.files.thumbnail(sent[1]["id"]) is None

    run(scenario)
