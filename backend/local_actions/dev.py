"""Nhóm 15: công cụ cho người làm web và phần mềm."""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import os
import re
import shutil
import sqlite3
import sys
import uuid
from pathlib import Path
from typing import Any, List, Optional
from urllib.parse import unquote, urlsplit

from . import calc, clock, files, text, windows
from .clipboard import _swap
from .registry import Context, LocalError, action, slow, stopped
from .router import Match

DEV_PORTS = (3000, 4200, 5000, 5173, 8000, 8080)
MAX_LINES = 15


@action("141")
def terminal(_m: Match, _ctx: Context) -> str:
    folder, chosen = files.explorer()
    if len(chosen) == 1 and chosen[0].is_dir():
        folder = chosen[0]
    # Đi vào thư mục bằng `cwd` chứ không ghép đường dẫn vào câu lệnh, vì wt.exe hiểu dấu ";" là hết lệnh.
    if shutil.which("wt"):
        windows.start(["wt.exe", "-d", "."], str(folder))
    else:
        windows.start(["powershell.exe", "-NoExit"], str(folder), window=True)
    return f"Đã mở cửa sổ lệnh tại {folder}"


def _json(change: Any) -> Any:
    def safe(copied: str) -> str:
        try:
            return change(copied)
        except (ValueError, RecursionError) as exc:
            at = f" ở dòng {exc.lineno}, cột {exc.colno}" if isinstance(exc, json.JSONDecodeError) else ""
            raise LocalError(f"Đoạn vừa copy không phải JSON đúng cú pháp, sai{at or ' cú pháp'}.") from exc
    return safe


@action("142")
def pretty_json(_m: Match, ctx: Context) -> str:
    return _swap(ctx, "Định dạng JSON", _json(text.pretty_json), "Đã xếp lại JSON cho dễ đọc, sẵn sàng để dán:", "JSON này đã gọn đẹp rồi.")


@action("143")
def minify(m: Match, ctx: Context) -> str:
    if m.op == "css":
        if "{" not in ctx.clips.read():
            raise LocalError("Đoạn vừa copy không giống CSS.")
        return _swap(ctx, "Nén gọn CSS", text.small_css, "Đã nén gọn CSS, sẵn sàng để dán:", "CSS này đã gọn rồi.")
    return _swap(ctx, "Nén gọn JSON", _json(text.small_json), "Đã nén JSON về một dòng, sẵn sàng để dán:", "JSON này đã gọn rồi.")


@action("144")
def encode(m: Match, ctx: Context) -> str:
    change, label, done = {
        "enc64": (text.to_base64, "Mã hóa Base64", "Đã đổi sang Base64"), "dec64": (text.from_base64, "Giải mã Base64", "Đã giải mã Base64"),
        "encurl": (text.to_url, "Mã hóa URL", "Đã mã hóa cho đường dẫn"), "decurl": (text.from_url, "Giải mã URL", "Đã giải mã đường dẫn"),
    }[m.op]

    def safe(copied: str) -> str:
        try:
            return change(copied)
        except ValueError as exc:
            raise LocalError("Đoạn vừa copy không phải mã " + ("Base64 của chữ." if m.op == "dec64" else "đường dẫn hợp lệ.")) from exc
    return _swap(ctx, label, safe, f"{done}, sẵn sàng để dán:", "Đoạn này giữ nguyên sau khi đổi.")


@action("145")
def new_uuid(_m: Match, ctx: Context) -> str:
    code = str(uuid.uuid4())
    ctx.clips.write(code, ctx, "Tạo mã UUID")
    return f"Đã chép vào clipboard: {code}"


@action("146")
def from_unix(m: Match, ctx: Context) -> str:
    seconds = text.unix_seconds(m.args.get("stamp") or ctx.clips.read())
    if seconds is None:
        raise LocalError("Đoạn vừa copy không phải mốc Unix. Mốc này là một số có 10 hoặc 13 chữ số, ví dụ 1766000000.")
    at = dt.datetime.fromtimestamp(seconds)
    return f"Mốc này là {at:%H:%M:%S}, {clock.WEEKDAYS[at.weekday()].lower()} {at.day}/{at.month}/{at.year} theo giờ của máy."


@slow("147", "Đang tính mã SHA-256…")
def checksum(_m: Match, ctx: Context) -> str:
    try:
        chosen = [p for p in files.explorer()[1] if p.is_file()]
    except LocalError:
        chosen = []
    if len(chosen) > 1:
        raise LocalError("Bạn chọn một tệp thôi nhé.")
    downloads = windows.folder("downloads")
    pool = [p for p in files._files(downloads) if p.suffix.lower() not in (".crdownload", ".part", ".tmp")] if downloads.is_dir() else []
    path = chosen[0] if chosen else max(pool, key=lambda p: p.stat().st_mtime, default=None)
    if not path:
        raise LocalError("Không thấy tệp nào đang chọn hay trong thư mục Tải xuống.")
    total = hashlib.sha256()
    with path.open("rb") as data:
        while block := data.read(1024 * 1024):
            if stopped():
                raise LocalError("Đã dừng.")
            total.update(block)
    code = total.hexdigest()
    ctx.clips.write(code, ctx, "Tính mã SHA-256")
    return f"SHA-256 của \"{path.name}\", đã chép vào clipboard:\n{code}"


@action("148")
def port_owner(m: Match, _ctx: Context) -> str:
    import psutil

    ports = (int(m.args["port"]),) if "port" in m.args else DEV_PORTS
    try:
        owners = {c.laddr.port: c.pid for c in psutil.net_connections("inet") if c.status == psutil.CONN_LISTEN and c.laddr and c.laddr.port in ports}
    except psutil.AccessDenied as exc:
        raise LocalError("Windows không cho xem các cổng đang dùng.") from exc

    def name(pid: Optional[int]) -> str:
        try:
            return f"{psutil.Process(pid).name()} (PID {pid})" if pid else "một tiến trình của hệ thống"
        except psutil.Error:
            return f"tiến trình {pid}"
    if len(ports) == 1:
        return f"Cổng {ports[0]} đang do {name(owners[ports[0]])} dùng." if ports[0] in owners else f"Cổng {ports[0]} đang trống."
    if not owners:
        return f"Các cổng hay dùng ({', '.join(map(str, ports))}) đều đang trống."
    return "Cổng đang có phần mềm dùng:\n" + "\n".join(f"{port}: {name(owners[port])}" for port in sorted(owners))


# ---------- VS Code ----------
def _code_exe() -> Optional[str]:
    """Code.exe chứ không phải code.cmd, để đường dẫn dự án không đi qua dòng lệnh."""
    on_path = shutil.which("code")
    places = [Path(on_path).parent.parent / "Code.exe"] if on_path else []
    places += [Path(os.environ[root], *tail) for root, tail in (
        ("LOCALAPPDATA", ("Programs", "Microsoft VS Code", "Code.exe")), ("ProgramFiles", ("Microsoft VS Code", "Code.exe"))) if os.environ.get(root)]
    return next((str(p) for p in places if p.is_file()), None)


def recent_projects() -> List[Path]:
    """Các dự án mở gần đây trong VS Code còn tồn tại trên máy, mới nhất đứng đầu."""
    base = Path(os.environ.get("APPDATA") or Path.home() / ".config") / "Code" / "User" / "globalStorage" / "state.vscdb"
    if not base.is_file():
        return []
    try:
        box = sqlite3.connect(f"{base.as_uri()}?mode=ro", uri=True, timeout=2)
        try:
            row = box.execute("SELECT value FROM ItemTable WHERE key = 'history.recentlyOpenedPathsList'").fetchone()
        finally:
            box.close()
        entries = json.loads(row[0])["entries"] if row else []
    except (sqlite3.Error, ValueError, KeyError, TypeError):
        return []
    found = []
    for entry in entries:
        uri = urlsplit(str(entry.get("folderUri") or (entry.get("workspace") or {}).get("configPath") or ""))
        if uri.scheme != "file" or uri.netloc:  # dự án ở máy chủ từ xa hoặc ổ mạng
            continue
        path = unquote(uri.path)
        path = Path(path[1:] if sys.platform == "win32" else path)
        if path.exists():
            found.append(path)
    return found


@action("149")
def last_project(_m: Match, _ctx: Context) -> str:
    exe, found = _code_exe(), recent_projects()
    if not exe:
        raise LocalError("Không thấy VS Code trên máy này.")
    if not found:
        raise LocalError("VS Code chưa ghi lại dự án nào mở gần đây.")
    windows.start([exe, str(found[0])])
    return f"Đã mở lại {found[0].name} trong VS Code."


@action("150")
def git_status(_m: Match, _ctx: Context) -> str:
    git = shutil.which("git")
    if not git:
        raise LocalError("Máy chưa cài Git.")
    try:
        places = [files.explorer()[0]]
    except LocalError:
        places = []
    places += [p if p.is_dir() else p.parent for p in recent_projects()[:1]]
    for folder in places:
        # Không để cấu hình trong kho mã lạ tự chạy chương trình của nó.
        code, said = windows.run([git, "-c", "core.fsmonitor=false", "-C", str(folder), "status", "--short", "--branch"])
        if code == 0:
            branch, *changes = said.strip().splitlines()
            head = f"{folder.name}, nhánh {re.sub(r'[.]{3}.*', '', branch.removeprefix('## '))}: "
            if not changes:
                return head + "không có thay đổi nào."
            more = f"\nvà {len(changes) - MAX_LINES} tệp nữa" if len(changes) > MAX_LINES else ""
            return head + f"{calc.pretty(len(changes))} tệp thay đổi.\n" + "\n".join(changes[:MAX_LINES]) + more
    raise LocalError("Thư mục đang mở không phải dự án Git. Bạn mở dự án trong File Explorer hoặc VS Code rồi thử lại nhé.")
