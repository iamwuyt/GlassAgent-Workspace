"""Kho GitHub giả cho kiểm thử báo lỗi. Không dùng pytest vì e2e_server.py cũng chạy nó."""
import base64
import json

import httpx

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
