"""Nhiều máy cùng nối (iPhone, Android, PC): chạy cầu nối thật, điện thoại giả nối qua TLS có ghim chứng chỉ."""
import asyncio
import base64
import hashlib
import json
import os
import socket
import ssl
import time

import httpx
import pytest
import websockets

import mobile_hub
from mobile_bridge import MobileBridge
from mobile_tls import ensure_identity, fingerprint

ANDROID = ["agent", "skills", "files", "keys", "clipboard"]
IOS = ["agent", "files", "keys", "clipboard"]


def _free_port():
    while True:
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
        if port < 65000:
            return port


class Phone:
    def __init__(self, bridge, name, platform, caps, *, tls=True, proto=2, key=None):
        self.bridge, self.name, self.tls = bridge, name, tls
        self.hello = {"token": bridge.token, "deviceName": name}
        if proto >= 2:
            self.hello.update(proto=2, platform=platform, caps=caps, deviceKey=key or f"khoa-may-{name}", osVersion="26")
        qr = bridge.pairing()["qr"]
        self.port, self.fp = (qr["tlsPort"], qr["fp"]) if tls else (qr["port"], "")
        self.ctx = ssl.create_default_context()
        self.ctx.check_hostname, self.ctx.verify_mode = False, ssl.CERT_NONE

    async def __aenter__(self):
        await self.connect()
        return self

    async def connect(self):
        scheme = "wss" if self.tls else "ws"
        self.ws = await websockets.connect(f"{scheme}://127.0.0.1:{self.port}/mobile-bridge", proxy=None, ssl=self.ctx if self.tls else None)
        if self.tls:
            der = self.ws.transport.get_extra_info("ssl_object").getpeercert(binary_form=True)
            assert fingerprint(der) == self.fp
        self.inbox = []
        await self.send("auth_hello", self.hello)
        self.ok = await self.wait("auth_ok")
        self.id = self.ok["deviceId"]
        self.http = httpx.AsyncClient(
            base_url=f"http{'s' if self.tls else ''}://127.0.0.1:{self.port}", trust_env=False, timeout=20, verify=self.ctx,
            headers={"X-Glass-Token": self.bridge.token, "X-Glass-Device": self.id},
        )

    async def __aexit__(self, *_):
        await self.http.aclose()
        await self.ws.close()

    async def send(self, kind, payload, to=None, **extra):
        await self.ws.send(json.dumps({"type": kind, "payload": payload, **({"to": to} if to else {}), **extra}))

    async def frame(self, kind, timeout=5):
        """Gói kế tiếp thuộc loại này; các gói khác giữ lại cho lần đọc sau."""
        for f in self.inbox:
            if f["type"] == kind:
                self.inbox.remove(f)
                return f
        while True:
            f = json.loads(await asyncio.wait_for(self.ws.recv(), timeout))
            if f["type"] == kind:
                return f
            self.inbox.append(f)

    async def wait(self, kind, timeout=5):
        return (await self.frame(kind, timeout))["payload"]

    async def peers(self, count):
        while True:
            p = await self.wait("peer_list")
            if len(p["peers"]) == count:
                return {x["id"]: x for x in p["peers"]}

    async def silent(self, kind):
        with pytest.raises(asyncio.TimeoutError):
            await self.frame(kind, 0.3)


@pytest.fixture
def run(tmp_path):
    def go(scenario, **kwargs):
        events = []

        async def emit(e):
            events.append(e)

        async def main():
            bridge = MobileBridge(tmp_path / "data", emit, **kwargs)
            bridge.settings.update(port=_free_port(), sync_clipboard=False, receive_dir=str(tmp_path / "nhan"))
            await bridge.start()
            assert not bridge.tls_error, bridge.tls_error
            for _ in range(200):
                if bridge._server.started and bridge._tls_server.started:
                    break
                await asyncio.sleep(0.02)
            try:
                await scenario(bridge)
            finally:
                await bridge.stop()

        asyncio.run(main())
        return events

    return go


def test_identity_is_stable_and_recreated_when_broken(tmp_path):
    a = ensure_identity(tmp_path)
    assert ensure_identity(tmp_path) == a and len(a.fingerprint) == 43
    der = ssl.PEM_cert_to_DER_cert(open(a.cert_file).read())
    assert a.fingerprint == base64.urlsafe_b64encode(hashlib.sha256(der).digest()).decode().rstrip("=")
    if os.name == "posix":
        assert os.stat(a.key_file).st_mode & 0o077 == 0
    open(a.cert_file, "w").write("hỏng")
    assert ensure_identity(tmp_path).fingerprint != a.fingerprint
    assert fingerprint(b"GlassAgent") == "Mxl0t6PBS2HtyDw2T9Ma0KhFbGJseEpVQuB54JrZcuY"  # mẫu trong tài liệu 7.11


def test_three_devices_see_and_command_each_other(run):
    async def scenario(bridge):
        async with Phone(bridge, "iPhone", "ios", IOS) as ios, Phone(bridge, "Pixel", "android", ANDROID) as pixel:
            assert ios.ok["secure"] is True and ios.ok["fp"] == ios.fp
            seen = await ios.peers(2)
            assert seen["pc"]["platform"] == "pc" and seen[pixel.id]["name"] == "Pixel" and ios.id not in seen
            assert seen[pixel.id]["caps"] == ANDROID
            assert (await pixel.peers(2))[ios.id]["platform"] == "ios"

            # "from" do PC điền, không tin máy gửi
            await ios.send("agent_dispatch", {"cmdId": "c1", "prompt": "mở YouTube"}, to=pixel.id, **{"from": "gia-mao"})
            f = await pixel.frame("agent_dispatch")
            assert (f["from"], f["fromName"], f["payload"]["prompt"]) == (ios.id, "iPhone", "mở YouTube")
            await pixel.send("cmd_status", {"cmdId": "c1", "state": "done", "message": "Đã mở"}, to=f["from"])
            f = await ios.frame("cmd_status")
            assert f["from"] == pixel.id and f["payload"] == {"cmdId": "c1", "state": "done", "message": "Đã mở"}

            # Danh sách Kĩ Năng
            await ios.send("skill_list_request", {}, to=pixel.id)
            await pixel.send("skill_list", {"skills": [{"id": "sk"}]}, to=(await pixel.frame("skill_list_request"))["from"])
            assert (await ios.wait("skill_list"))["skills"] == [{"id": "sk"}]

            # Không chuyển được thì báo rõ
            async def code(to, kind="agent_dispatch"):
                await pixel.send(kind, {"cmdId": "x"}, to=to)
                return (await pixel.wait("route_error"))["code"]

            assert await code("khong-co") == "offline"
            assert await code(ios.id, "skill_list_request") == "unsupported"
            assert await code(ios.id, "remote_camera_frame") == "unsupported"
            assert await code("all", "key_sync_request") == "unsupported"
            bridge.settings["allow_relay"] = False
            assert await code(ios.id) == "disabled"
        await asyncio.sleep(0.1)
        assert not bridge.clients

    run(scenario)


def test_pc_command_reports_back_even_after_reconnect(run):
    hold = []

    async def start_agent(prompt, on_status=None):
        if prompt == "bận":
            return {"ok": False, "reason": "Agent trên PC đang bận"}
        hold.append((prompt, on_status))
        await on_status("running", "")
        return {"ok": True, "session_id": "s1"}

    async def scenario(bridge):
        async with Phone(bridge, "iPhone", "ios", IOS) as ios:
            await ios.send("agent_dispatch", {"cmdId": "a", "prompt": "bận"})
            assert await ios.wait("cmd_status") == {"cmdId": "a", "state": "rejected", "message": "Agent trên PC đang bận"}
            await ios.send("agent_dispatch", {"cmdId": "b", "playbookId": "pb1"}, to="pc")
            assert (await ios.wait("cmd_status"))["state"] == "running"
            assert hold[0][0] == "[Chạy quy trình đã lưu: Tra giá vàng]"
            await ios.send("agent_dispatch", {"cmdId": "c", "playbookId": "mất"})
            assert (await ios.wait("cmd_status"))["state"] == "rejected"
            first = ios.id
        # iPhone ra nền: PC xong việc khi máy này không còn kết nối
        await asyncio.sleep(0.1)
        await hold[0][1]("done", "Giá vàng 90 triệu")
        async with Phone(bridge, "iPhone", "ios", IOS) as ios:
            assert ios.id == first
            # "a" và "c" có thể được gửi lại vì PC chưa chắc iPhone đã nhận; "b" bắt buộc phải tới
            got = {}
            while got.get("cmdId") != "b":
                got = await ios.wait("cmd_status")
            assert (got["state"], got["message"]) == ("done", "Giá vàng 90 triệu")
            # Trả lời một ping gửi sau đó thì PC biết đã nhận, không gửi lại nữa
            await ios.send("pong", {"ts": int(time.time() * 1000) + 5})
            await asyncio.sleep(0.1)
            assert not bridge.hub._kept

    run(scenario, start_agent=start_agent, playbook_prompt=lambda i: "[Chạy quy trình đã lưu: Tra giá vàng]" if i == "pb1" else None)


def test_phone_controls_only_its_own_command_over_tls(run):
    hold, asked = [], []

    async def start_agent(prompt, on_status=None):
        hold.append(on_status)
        await on_status("running", "")
        return {"ok": True, "session_id": "s1"}

    async def control(session_id, action):
        asked.append((session_id, action))
        return action != "resume"

    async def scenario(bridge):
        async with Phone(bridge, "iPhone", "ios", IOS) as ios, Phone(bridge, "Pixel", "android", ANDROID) as pixel:
            await ios.send("agent_dispatch", {"cmdId": "a", "prompt": "đăng bài"})
            assert (await ios.wait("cmd_status"))["control"] is True

            async def control_from(phone, action, **more):
                await phone.send("cmd_control", {"cmdId": "a", "action": action, **more})

            await hold[0]("approval", "Bấm Đăng", ask="q1", step=3, action="Nhập văn bản (12 ký tự)", remaining=200, limit=300)
            got = await ios.wait("cmd_status")
            assert (got["ask"], got["step"], got["remaining"], got["limit"]) == ("q1", 3, 200, 300)
            await control_from(ios, "allow", ask="q0")  # câu hỏi cũ
            assert (await ios.wait("route_error"))["code"] == "gone"
            await control_from(pixel, "allow", ask="q1")  # máy khác không duyệt hộ được
            assert (await pixel.wait("route_error"))["code"] == "gone"
            await control_from(ios, "allow", ask="q1")
            await control_from(ios, "allow", ask="q1")  # bấm hai lần chỉ tính một
            assert (await ios.wait("route_error"))["code"] == "gone"
            await control_from(ios, "resume")
            assert (await ios.wait("route_error"))["code"] == "gone"
            await control_from(ios, "xóa hết")
            assert (await ios.wait("route_error"))["code"] == "unsupported"
            await control_from(ios, "stop")
            await asyncio.sleep(0.1)
            await hold[0]("error", "Đã dừng trên PC.")
            assert await ios.wait("cmd_status") == {"cmdId": "a", "state": "error", "message": "Đã dừng trên PC."}
            await control_from(ios, "stop")
            assert (await ios.wait("route_error"))["code"] == "gone"
            assert asked == [("s1", "allow"), ("s1", "resume"), ("s1", "stop")]

        async with Phone(bridge, "iPhone cũ", "ios", IOS, tls=False) as plain:
            await plain.send("agent_dispatch", {"cmdId": "a", "prompt": "đăng bài"})
            assert "control" not in await plain.wait("cmd_status")
            await plain.send("cmd_control", {"cmdId": "a", "action": "stop"})
            assert (await plain.wait("route_error"))["code"] == "insecure"

    run(scenario, start_agent=start_agent, control_agent=control)


def test_same_device_reconnecting_replaces_the_dead_socket(run):
    async def scenario(bridge):
        async with Phone(bridge, "Pixel", "android", ANDROID) as old, Phone(bridge, "Pixel", "android", ANDROID) as new:
            assert old.id == new.id and list(bridge.clients) == [new.id]
            with pytest.raises(websockets.ConnectionClosed) as e:
                while True:
                    await asyncio.wait_for(old.ws.recv(), 5)
            assert e.value.rcvd.code == 4409
            await asyncio.sleep(0.1)
            assert bridge.clients[new.id].ws is not None and len(bridge.clients) == 1
            await new.send("ping", {"ts": 7})
            assert (await new.wait("pong"))["ts"] == 7

    run(scenario)


def test_keys_only_travel_over_tls(run):
    keys = [{"provider": "gemini", "key": "AIza1", "label": ""}]
    got = []

    async def scenario(bridge):
        async with Phone(bridge, "iPhone", "ios", IOS) as ios, Phone(bridge, "Pixel", "android", ANDROID) as pixel, \
                Phone(bridge, "Tab", "android", ANDROID, tls=False) as plain, Phone(bridge, "Cu", "", [], tls=False, proto=1) as v1:
            await ios.send("key_sync_request", {"from": "ios"})
            assert (await ios.wait("key_sync"))["keys"] == keys
            for p in (plain, v1):
                await p.send("key_sync_request", {})
                answer = await p.wait("key_sync")
                assert answer["refused"] and "keys" not in answer

            await ios.send("key_sync_request", {}, to=pixel.id)
            asker = (await pixel.frame("key_sync_request"))["from"]
            await pixel.send("key_sync", {"source": "android", "keys": keys}, to=asker)
            f = await ios.frame("key_sync")
            assert f["from"] == pixel.id and f["payload"]["keys"] == keys
            await plain.send("key_sync_request", {}, to=pixel.id)
            assert (await plain.wait("route_error"))["code"] == "insecure"
            await pixel.silent("key_sync_request")
            await pixel.send("key_sync", {"keys": keys}, to=plain.id)
            assert (await pixel.wait("route_error"))["code"] == "insecure"
            await plain.silent("key_sync")

            assert not (await bridge.request_keys(plain.id))["ok"]
            ask = asyncio.create_task(bridge.request_keys())  # tự chọn máy có kết nối mã hóa
            await ios.frame("key_sync_request")
            await ios.send("key_sync", {"source": "ios", "keys": keys})
            assert (await ask)["ok"] and got == [keys]

    run(scenario, key_export=lambda: keys, key_import=lambda k, d: got.append(k) or {"ok": True, "added": 1})


def test_v1_phone_still_works_next_to_v2(run, monkeypatch):
    copied = []
    monkeypatch.setattr(MobileBridge, "_write_clipboard", staticmethod(lambda t: copied.append(t) or True))
    monkeypatch.setattr(MobileBridge, "_read_clipboard", staticmethod(lambda: None))

    async def scenario(bridge):
        bridge.settings["sync_clipboard"] = True
        async with Phone(bridge, "Cu", "", [], tls=False, proto=1) as v1, Phone(bridge, "iPhone", "ios", IOS) as ios:
            await v1.silent("peer_list")
            assert (await ios.peers(2))[v1.id]["proto"] == 1
            await ios.send("agent_dispatch", {"prompt": "x"}, to=v1.id)
            assert (await ios.wait("route_error"))["code"] == "outdated"
            await ios.send("clipboard_sync", {"text": "xin chào", "source": "ios"})
            f = await v1.frame("clipboard_sync")
            assert f["payload"]["text"] == "xin chào" and f["payload"]["source"] == "pc" and f["from"] == ios.id
            assert copied == ["xin chào"]
            await v1.send("clipboard_sync", {"text": "từ máy cũ", "source": "android"})
            assert (await ios.wait("clipboard_sync"))["text"] == "từ máy cũ"
            await ios.silent("clipboard_sync")
            # Kĩ Năng chỉ gửi cho máy có Kĩ Năng; iPhone không nhận
            assert await bridge.send("agent_dispatch", {"skillId": "sk", "prompt": ""}) == 1
            assert (await v1.wait("agent_dispatch"))["cmdId"]
            await ios.silent("agent_dispatch")

    run(scenario)


def test_photo_from_one_phone_to_the_others(run, tmp_path):
    data = os.urandom(300_000)

    async def scenario(bridge):
        relay = bridge.files.relay_dir()
        async with Phone(bridge, "iPhone", "ios", IOS) as ios, Phone(bridge, "Pixel", "android", ANDROID) as pixel, \
                Phone(bridge, "Tab", "android", ANDROID) as tab:

            async def upload(tid, to):
                r = await ios.http.post("/files/upload", params={"id": tid, "name": "Ảnh.jpg", "size": len(data), "to": to}, content=data)
                return r.status_code, r.json()

            async def fetch(phone):
                f = await phone.frame("file_push")
                assert f["from"] == ios.id and f["fromName"] == "iPhone"
                r = await phone.http.get(f["payload"]["url"])
                assert r.content == data and f["payload"]["name"] == "Ảnh.jpg"
                return f["payload"]["id"]

            code, body = await upload("tep-mot", pixel.id)
            assert code == 200 and body["relayed"] == [pixel.id]
            tid = await fetch(pixel)
            assert len(list(relay.iterdir())) == 1
            await pixel.http.post(f"/files/status/{tid}", json={"state": "done"})
            assert await ios.wait("file_status") == {"id": "tep-mot", "to": pixel.id, "toName": "Pixel", "state": "done", "message": ""}
            assert not list(relay.iterdir()) and not (tmp_path / "nhan").exists()  # không để lại trên PC
            await tab.silent("file_push")

            code, body = await upload("tep-hai", "all")
            assert code == 200 and set(body["relayed"]) == {pixel.id, tab.id}
            for p in (pixel, tab):
                await p.http.post(f"/files/status/{await fetch(p)}", json={"state": "done"})
            assert {(await ios.wait("file_status"))["to"] for _ in range(2)} == {pixel.id, tab.id}
            assert (tmp_path / "nhan" / "Ảnh.jpg").read_bytes() == data and not list(relay.iterdir())

            # Máy nhận báo lỗi: giữ bản tạm để tải lại
            await upload("tep-ba", tab.id)
            tid = await fetch(tab)
            await tab.http.post(f"/files/status/{tid}", json={"state": "error", "message": "hết chỗ"})
            assert (await ios.wait("file_status"))["message"] == "hết chỗ"
            assert (await tab.http.get(f"/files/download/{tid}")).content == data

            code, body = await upload("tep-bon", "khong-co")
            assert code == 409 and body["error"] == mobile_hub.ERRORS["offline"]
            bridge.settings["receive_files"] = False
            assert (await upload("tep-nam", "pc"))[0] == 403
        assert relay.exists()

    run(scenario)
    assert not (tmp_path / "data" / "relay").exists()
