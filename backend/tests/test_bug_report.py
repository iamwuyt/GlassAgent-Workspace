"""Báo lỗi: kho giả lập theo tài liệu GitHub. Chỉ gửi vào kho riêng tư, không mất khi mất mạng, không lộ mã truy cập."""
import asyncio
import base64
import io
import json

import httpx
import pytest
from PIL import Image

import bug_report
import mobile_bridge
from bug_report import BugReportError, BugReports

TOKEN = "github_pat_" + "a" * 40


class FakeGitHub(httpx.AsyncBaseTransport):
    def __init__(self, private=True, empty=False, push=True):
        self.private, self.can_push, self.offline = private, push, False
        self.refs = {} if empty else {"heads/main": "c0"}
        self.trees, self.commits, self.blobs, self.calls = {"t0": {}}, {"c0": ("t0", [])}, {}, []

    async def handle_async_request(self, request):
        if self.offline:
            raise httpx.ConnectError("mất mạng")
        path, body = request.url.path, json.loads(request.content or b"{}")
        self.calls.append((request.method, path))
        if request.headers["authorization"] != f"Bearer {TOKEN}":
            return httpx.Response(401, json={})
        if path == "/user":
            return httpx.Response(200, json={"login": "quyt"})
        root = "/repos/quyt/glassagent-gop-y"
        if not path.startswith(root):
            return httpx.Response(404, json={})
        path = path[len(root):]
        if path == "":
            return httpx.Response(200, json={"full_name": "quyt/glassagent-gop-y", "private": self.private, "default_branch": "main", "permissions": {"push": self.can_push}})
        if request.method == "GET" and path.startswith("/git/ref/"):
            sha = self.refs.get(path[9:])
            return httpx.Response(200, json={"object": {"sha": sha}}) if sha else httpx.Response(409 if not self.refs else 404, json={})
        if path == "/contents/README.md":
            self.refs["heads/main"] = "c0"
            return httpx.Response(201, json={})
        if request.method == "GET" and path.startswith("/git/commits/"):
            return httpx.Response(200, json={"tree": {"sha": self.commits[path[13:]][0]}})
        sha = f"s{len(self.calls)}"
        if path == "/git/blobs":
            self.blobs[sha] = base64.b64decode(body["content"])
        elif path == "/git/trees":
            self.trees[sha] = {**self.trees[body["base_tree"]], **{t["path"]: self.blobs[t["sha"]] for t in body["tree"]}}
        elif path == "/git/commits":
            self.commits[sha] = (body["tree"], body["parents"])
        elif path == "/git/refs":
            self.refs[body["ref"][5:]] = body["sha"]
        return httpx.Response(201, json={"sha": sha})

    def branch(self, name):
        return self.trees[self.commits[self.refs[f"heads/{name}"]][0]]


def photo(size=(3000, 1000)):
    out, exif = io.BytesIO(), Image.Exif()
    exif[0x010F] = "Máy ảnh của Quýt"
    Image.new("RGB", size, "red").save(out, "JPEG", exif=exif)
    return out.getvalue()


def run(coro):
    return asyncio.run(coro)


@pytest.fixture
def hub():
    return FakeGitHub()


@pytest.fixture
def reports(tmp_path, hub):
    return BugReports(tmp_path / "bao-loi", hub)


def test_each_report_is_its_own_branch(reports, hub):
    run(reports.connect(TOKEN))
    keys = [reports.add("bug", f"Nút gửi bị lệch {i}\nở màn hình chính", [photo()], "1.3.9", "nhật ký") for i in range(2)]
    run(reports.flush())
    assert sorted(hub.refs) == sorted(["heads/main", *(f"heads/loi/{k}" for k in keys)])
    files = hub.branch(f"loi/{keys[0]}")
    text = files[f"bao-loi/{keys[0]}/bao-loi.md"].decode()
    assert text.startswith("# Lỗi: Nút gửi bị lệch 0 ở màn hình chính") and "![anh-1.jpg](anh-1.jpg)" in text and "nhật ký" in text
    image = Image.open(io.BytesIO(files[f"bao-loi/{keys[0]}/anh-1.jpg"]))
    assert image.width == bug_report.EDGE and not image.getexif()  # gọn và không còn thông tin máy ảnh
    state = reports.state()
    assert state["waiting"] == [] and state["sent"][0]["url"].startswith("https://github.com/quyt/glassagent-gop-y/tree/loi/")
    assert TOKEN not in json.dumps(state)


def test_empty_repo_gets_a_first_page(tmp_path):
    hub = FakeGitHub(empty=True)
    reports = BugReports(tmp_path, hub)
    run(reports.connect(TOKEN, "https://github.com/quyt/glassagent-gop-y"))
    assert ("PUT", "/repos/quyt/glassagent-gop-y/contents/README.md") in hub.calls


@pytest.mark.parametrize("hub_,token,repo,words", [
    (FakeGitHub(private=False), TOKEN, "", "công khai"),
    (FakeGitHub(push=False), TOKEN, "", "quyền ghi"),
    (FakeGitHub(), "github_pat_" + "b" * 40, "", "sai hoặc đã hết hạn"),
    (FakeGitHub(), TOKEN, "khac", "Không thấy kho"),
    (FakeGitHub(), "ngắn", "", "chưa đúng"),
])
def test_refuses_what_is_not_safe(tmp_path, hub_, token, repo, words):
    reports = BugReports(tmp_path, hub_)
    with pytest.raises(BugReportError, match=words):
        run(reports.connect(token, repo))
    assert reports.state()["connected"] is False


def test_repo_made_public_later_gets_nothing(reports, hub):
    run(reports.connect(TOKEN))
    hub.private = False
    reports.add("bug", "ảnh riêng", [photo()], "1")
    run(reports.flush())
    assert "công khai" in reports.state()["waiting"][0]["error"] and list(hub.refs) == ["heads/main"] and not hub.blobs


def test_offline_report_waits_and_is_sent_once(reports, hub, tmp_path):
    run(reports.connect(TOKEN))
    hub.offline = True
    key = reports.add("idea", "Thêm nút tắt nhanh", [], "1")
    run(reports.flush())
    assert "tự gửi khi có mạng" in reports.state()["waiting"][0]["error"]
    hub.offline = False
    again = BugReports(tmp_path / "bao-loi", hub)  # mở lại app
    run(again.flush())
    run(again.flush())
    assert again.state()["waiting"] == [] and [r for r in hub.refs if "loi/" in r] == [f"heads/loi/{key}"]


def test_report_can_be_written_before_connecting(reports, hub):
    key = reports.add("bug", "Chưa nối kho", [], "1")
    run(reports.flush())
    assert reports.state()["waiting"][0]["id"] == key and hub.calls == []
    reports.discard("../tai-khoan")
    reports.discard(key)
    assert reports.state()["waiting"] == []


def test_bad_input_is_explained(reports):
    for text, images in (("  ", []), ("a", [b"x"]), ("a", [photo((10, 10))] * 7)):
        with pytest.raises(BugReportError):
            reports.add("bug", text, images, "1")
    assert reports.state()["waiting"] == []


def test_phone_gets_the_account_only_over_a_safe_link(reports, tmp_path):
    run(reports.connect(TOKEN))
    sent = []

    class Phone:
        id, device_name, caps, proto = "p", "Pixel", ["keys"], 2

        def __init__(self, secure):
            self.secure = secure

        async def send(self, kind, payload=None, _sender=None):
            sent.append(payload)

    async def main():
        async def emit(_evt):
            pass
        bridge = mobile_bridge.MobileBridge(tmp_path / "cầu", emit, key_export=lambda: [], bug_reports=reports)
        for secure in (False, True):
            await bridge._dispatch(Phone(secure), "key_sync_request", {})
    run(main())
    assert "bugReport" not in sent[0] and sent[1]["bugReport"] == {"token": TOKEN, "repo": "quyt/glassagent-gop-y"}


def test_account_from_a_phone_never_replaces_ours(reports):
    assert reports.adopt({"token": TOKEN, "repo": "sai"}) is False
    assert reports.adopt({"token": TOKEN, "repo": "quyt/glassagent-gop-y"}) is True
    assert reports.adopt({"token": "x" * 40, "repo": "a/b"}) is False and reports.account["token"] == TOKEN


def test_api(monkeypatch, tmp_path, hub):
    from fastapi.testclient import TestClient

    import main
    monkeypatch.setattr(main, "bug_reports", BugReports(tmp_path, hub))
    with TestClient(main.app, headers={"X-Glass-Token": main.AUTH_TOKEN}) as client:
        assert client.post("/api/bug-report/account", json={"token": "sai"}).status_code == 400
        assert client.post("/api/bug-report/account", json={"token": TOKEN}).json()["connected"] is True
        image = "data:image/jpeg;base64," + base64.b64encode(photo()).decode()
        out = client.post("/api/bug-report", json={"text": "Lỗi", "images": [image], "version": "1"}).json()
        assert out["waiting"] == [] and out["sent"][0]["id"] == out["id"]
        assert client.post("/api/bug-report", json={"text": "Lỗi", "images": ["###"]}).status_code == 400
        assert TOKEN not in client.get("/api/bug-report").text + client.get("/api/config").text
        assert client.delete("/api/bug-report/account").json()["connected"] is False
