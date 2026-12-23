"""Báo lỗi và góp ý: mỗi lần gửi là một nhánh riêng trong một kho GitHub riêng tư, để Claude đọc khi Quýt yêu cầu.

Android (BugReport.kt) và iPhone (BugReport.swift) ghi cùng một kiểu: nhánh `loi/<mã>`, tệp `bao-loi/<mã>/bao-loi.md` và ảnh cạnh đó.
Mã truy cập chỉ nằm trên máy này. Kho công khai bị từ chối, vì ảnh chụp có thể có chuyện riêng.
"""
from __future__ import annotations

import asyncio
import base64
import io
import json
import platform
import re
import secrets
import shutil
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

import httpx

API = "https://api.github.com"
REPO = "glassagent-gop-y"
KINDS = {"bug": "Lỗi", "idea": "Góp ý"}
MAX_TEXT = 8000
MAX_IMAGES = 6
MAX_IMAGE_BYTES = 20 * 1024 ** 2
EDGE = 2200
MAX_WAITING = 30
KEEP_SENT = 20
RETRY_SEC = 180
README = """# Góp ý và báo lỗi GlassAgent

Mỗi báo lỗi nằm ở một nhánh riêng tên `loi/<mã>`, trong thư mục `bao-loi/<mã>/`: tệp `bao-loi.md` và các ảnh.
Nhánh nào đã sửa xong thì xóa đi.
"""


class BugReportError(RuntimeError):
    """Không gửi được, kèm lời giải thích cho người dùng."""


class _Offline(BugReportError):
    """Lỗi mạng: giữ lại, lát nữa tự gửi."""


def _shrink(raw: bytes) -> bytes:
    """Ảnh JPEG gọn, không còn vị trí chụp và thông tin máy ảnh."""
    from PIL import Image, ImageOps

    try:
        with Image.open(io.BytesIO(raw)) as image:
            image = ImageOps.exif_transpose(image)
            image.thumbnail((EDGE, EDGE))
            if image.mode != "RGB":
                image = image.convert("RGBA")
                flat = Image.new("RGB", image.size, "white")
                flat.paste(image, mask=image.getchannel("A"))
                image = flat
            out = io.BytesIO()
            image.save(out, "JPEG", quality=88)
            return out.getvalue()
    except (OSError, ValueError, Image.DecompressionBombError) as exc:
        raise BugReportError("Có tệp không phải ảnh hoặc ảnh bị hỏng.") from exc


def page(report: Dict[str, Any], images: List[str]) -> str:
    """Nội dung bao-loi.md. Ba app viết cùng một mẫu."""
    lines = [f"# {KINDS[report['kind']]}: {report['title']}", "", f"- Ứng dụng: {report['app']}", f"- Phiên bản: {report['version']}",
             f"- Máy: {report['device']}", f"- Lúc gửi: {report['at']}", "", "## Mô tả", "", report["text"]]
    if images:
        lines += ["", "## Ảnh", "", *(f"![{name}]({name})" for name in images)]
    if report.get("log"):
        lines += ["", "## Nhật ký lượt chạy", "", "```", report["log"].replace("```", "'''"), "```"]
    return "\n".join(lines) + "\n"


class GitHub:
    def __init__(self, token: str, transport: Optional[httpx.AsyncBaseTransport] = None) -> None:
        self._client = httpx.AsyncClient(base_url=API, timeout=40, transport=transport, headers={
            "Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28", "User-Agent": "GlassAgent"})

    async def __aenter__(self) -> "GitHub":
        return self

    async def __aexit__(self, *_exc: Any) -> None:
        await self._client.aclose()

    async def call(self, method: str, path: str, body: Any = None, ok: tuple = ()) -> httpx.Response:
        try:
            res = await self._client.request(method, path, json=body)
        except httpx.HTTPError as exc:
            raise _Offline("Chưa ra được GitHub. Mình giữ lại và tự gửi khi có mạng.") from exc
        if res.is_success or res.status_code in ok:
            return res
        limited = res.status_code == 429 or (res.status_code == 403 and res.headers.get("x-ratelimit-remaining") == "0")
        if res.status_code >= 500 or limited:
            raise _Offline("GitHub đang bận. Mình giữ lại và tự gửi sau ít phút.")
        raise BugReportError({
            401: "Mã truy cập GitHub sai hoặc đã hết hạn. Bạn tạo mã mới rồi dán lại nhé.",
            403: "Mã truy cập chưa có quyền ghi. Khi tạo mã, chọn Contents: Read and write.",
            404: "Không thấy kho góp ý. Kiểm tra tên kho và mã truy cập có được chọn đúng kho đó không.",
        }.get(res.status_code, f"GitHub từ chối (mã {res.status_code})."))

    async def check(self, name: str) -> Dict[str, Any]:
        """Tìm kho, chắc chắn kho riêng tư và ghi được. Kho còn trống thì viết tệp giới thiệu để có nhánh chính."""
        if "/" not in name:
            name = f"{(await self.call('GET', '/user')).json()['login']}/{name}"
        repo = (await self.call("GET", f"/repos/{name}")).json()
        if not repo.get("private"):
            raise BugReportError("Kho này đang công khai, ai cũng xem được ảnh bạn gửi. Hãy đổi kho sang Private rồi thử lại.")
        if not (repo.get("permissions") or {}).get("push", True):
            raise BugReportError("Mã truy cập chưa có quyền ghi. Khi tạo mã, chọn Contents: Read and write.")
        found = {"repo": repo["full_name"], "branch": repo.get("default_branch") or "main"}
        head = await self.call("GET", f"/repos/{found['repo']}/git/ref/heads/{found['branch']}", ok=(404, 409))
        if not head.is_success:
            await self.call("PUT", f"/repos/{found['repo']}/contents/README.md", {
                "message": "Tạo kho góp ý", "content": base64.b64encode(README.encode()).decode()})
        return found

    async def push(self, repo: str, key: str, title: str, files: Dict[str, bytes]) -> str:
        """Một nhánh mới, một commit, đủ tệp. Gửi lại cùng mã thì không tạo thêm. Trả về địa chỉ xem."""
        info = await self.check(repo)
        root, branch = f"/repos/{info['repo']}/git", f"loi/{key}"
        url = f"https://github.com/{info['repo']}/tree/{branch}/bao-loi/{key}"
        if (await self.call("GET", f"{root}/ref/heads/{branch}", ok=(404,))).is_success:
            return url
        parent = (await self.call("GET", f"{root}/ref/heads/{info['branch']}")).json()["object"]["sha"]
        base = (await self.call("GET", f"{root}/commits/{parent}")).json()["tree"]["sha"]
        tree = []
        for name, data in files.items():
            blob = (await self.call("POST", f"{root}/blobs", {"content": base64.b64encode(data).decode(), "encoding": "base64"})).json()
            tree.append({"path": f"bao-loi/{key}/{name}", "mode": "100644", "type": "blob", "sha": blob["sha"]})
        made = (await self.call("POST", f"{root}/trees", {"base_tree": base, "tree": tree})).json()
        commit = (await self.call("POST", f"{root}/commits", {"message": title, "tree": made["sha"], "parents": [parent]})).json()
        await self.call("POST", f"{root}/refs", {"ref": f"refs/heads/{branch}", "sha": commit["sha"]}, ok=(422,))
        return url


class BugReports:
    """Cất báo lỗi trên đĩa trước, gửi sau. Mất mạng hay tắt app giữa chừng cũng không mất."""

    def __init__(self, folder: Path, transport: Optional[httpx.AsyncBaseTransport] = None) -> None:
        self._folder, self._transport = folder, transport
        self._account = folder / "tai-khoan.json"
        self._sent = folder / "da-gui.json"
        self._lock = asyncio.Lock()
        self._task: Optional[asyncio.Task] = None

    @staticmethod
    def _read(path: Path, default: Any) -> Any:
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return default

    @staticmethod
    def _write(path: Path, value: Any) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        draft = path.with_suffix(".tmp")
        draft.write_text(json.dumps(value, ensure_ascii=False, indent=1), encoding="utf-8")
        draft.replace(path)

    @property
    def account(self) -> Dict[str, str]:
        return self._read(self._account, {})

    def _waiting(self) -> List[Path]:
        return sorted(self._folder.glob("cho-gui/*/bao-loi.json"))

    def state(self) -> Dict[str, Any]:
        """Cho giao diện. Không bao giờ có mã truy cập ở đây."""
        waiting = [self._read(p, {}) for p in self._waiting()]
        return {
            "connected": bool(self.account.get("token")), "repo": self.account.get("repo", ""), "default_repo": REPO,
            "waiting": [{"id": w.get("id"), "title": w.get("title"), "error": w.get("error", "")} for w in waiting],
            "sent": self._read(self._sent, []),
        }

    async def connect(self, token: str, repo: str = "") -> None:
        token = "".join(token.split())
        if not token.isascii() or len(token) < 20:
            raise BugReportError("Mã truy cập GitHub chưa đúng. Mã thường bắt đầu bằng github_pat_.")
        repo = re.sub(r"^https?://github\.com/|\.git$|/$", "", repo.strip()) or REPO
        if not re.fullmatch(r"[\w.-]+(?:/[\w.-]+)?", repo):
            raise BugReportError("Tên kho chưa đúng, ví dụ: glassagent-gop-y.")
        async with GitHub(token, self._transport) as hub:
            info = await hub.check(repo)
        self._write(self._account, {"token": token, "repo": info["repo"]})

    def disconnect(self) -> None:
        self._account.unlink(missing_ok=True)

    def share(self) -> Optional[Dict[str, str]]:
        """Gửi kèm khi đồng bộ key qua kết nối mã hóa, để điện thoại khỏi phải nhập lại."""
        return {k: self.account[k] for k in ("token", "repo")} if self.account.get("token") else None

    def adopt(self, given: Any) -> bool:
        """Nhận từ điện thoại khi máy này chưa có."""
        if self.account.get("token") or not isinstance(given, dict):
            return False
        token, repo = str(given.get("token") or ""), str(given.get("repo") or "")
        if not (token.isascii() and 20 <= len(token) <= 512 and re.fullmatch(r"[\w.-]+/[\w.-]+", repo)):
            return False
        self._write(self._account, {"token": token, "repo": repo})
        return True

    def add(self, kind: str, text: str, images: List[bytes], version: str, log: str = "") -> str:
        text = text.strip()
        if not text:
            raise BugReportError("Bạn viết vài chữ mô tả vấn đề nhé.")
        if len(images) > MAX_IMAGES or any(len(i) > MAX_IMAGE_BYTES for i in images):
            raise BugReportError(f"Mỗi lần gửi tối đa {MAX_IMAGES} ảnh, mỗi ảnh không quá 20 MB.")
        if len(self._waiting()) >= MAX_WAITING:
            raise BugReportError(f"Đang có {MAX_WAITING} báo lỗi chờ gửi. Kiểm tra lại kết nối GitHub trước nhé.")
        pictures = [_shrink(i) for i in images]
        key = f"{time.strftime('%Y%m%d-%H%M%S')}-pc-{secrets.token_hex(2)}"
        folder = self._folder / "cho-gui" / key
        folder.mkdir(parents=True)
        names = [f"anh-{i}.jpg" for i in range(1, len(pictures) + 1)]
        for name, data in zip(names, pictures):
            (folder / name).write_bytes(data)
        self._write(folder / "bao-loi.json", {
            "id": key, "kind": kind if kind in KINDS else "bug", "title": " ".join(text.split())[:70], "text": text[:MAX_TEXT], "images": names,
            "app": "PC", "version": version[:60] or "không rõ", "device": f"{platform.system()} {platform.release()} ({platform.version()})",
            "at": time.strftime("%Y-%m-%d %H:%M:%S %z"), "log": log[-20000:],
        })
        return key

    def discard(self, key: str) -> None:
        if any(p.parent.name == key for p in self._waiting()):
            shutil.rmtree(self._folder / "cho-gui" / key, ignore_errors=True)

    async def flush(self) -> None:
        """Gửi mọi báo lỗi đang chờ. Lỗi được ghi lại vào chính báo lỗi đó."""
        async with self._lock:
            account = self.account
            if not account.get("token"):
                return
            for path in self._waiting():
                report = self._read(path, None)
                if not report:
                    continue
                try:
                    files = {"bao-loi.md": page(report, report["images"]).encode(), **{n: (path.parent / n).read_bytes() for n in report["images"]}}
                    async with GitHub(account["token"], self._transport) as hub:
                        url = await hub.push(account["repo"], report["id"], f"{KINDS[report['kind']]}: {report['title']}", files)
                except (BugReportError, OSError) as exc:
                    self._write(path, {**report, "error": str(exc)})
                    if isinstance(exc, _Offline):
                        return
                    continue
                self._write(self._sent, [{"id": report["id"], "title": report["title"], "url": url}, *self._read(self._sent, [])][:KEEP_SENT])
                shutil.rmtree(path.parent, ignore_errors=True)

    async def _loop(self) -> None:
        while True:
            try:
                if self._waiting():
                    await self.flush()
            except Exception:  # đĩa đầy hoặc GitHub trả lời lạ: lượt sau thử lại
                pass
            await asyncio.sleep(RETRY_SEC)

    def start(self) -> None:
        self._task = asyncio.create_task(self._loop())

    def stop(self) -> None:
        if self._task:
            self._task.cancel()
