"""Nhóm 44: Git và phiên bản công cụ của dự án đang mở. Việc làm đổi mã nguồn luôn hỏi trước."""
from __future__ import annotations

import os
import re
import shutil
from pathlib import Path
from typing import Iterator, List, Optional
from urllib.parse import urlsplit

from . import calc, dev, files, windows
from .registry import Context, LocalError, Plan, action, careful, slow
from .router import Match

MAX_LINES = 15
HEAVY = ("node_modules", "__pycache__")
TOOLS = (("Node", ["node", "--version"]), ("npm", ["npm", "--version"]), ("Python", ["python", "--version"]), ("FFmpeg", ["ffmpeg", "-version"]), ("Git", ["git", "--version"]))
NO_REPO = "Thư mục đang mở không phải dự án Git. Bạn mở dự án trong File Explorer hoặc VS Code rồi thử lại nhé."


def _git(folder: Path, *command: str, timeout: float = 20) -> "tuple[int, str]":
    git = shutil.which("git")
    if not git:
        raise LocalError("Máy chưa cài Git.")
    # Không để cấu hình trong kho mã lạ tự chạy chương trình của nó.
    code, said = windows.run([git, "-c", "core.fsmonitor=false", "-c", "core.pager=cat", "-C", str(folder), *command], timeout)
    return code, said.strip()


def _places() -> List[Path]:
    """Thư mục đang mở trong File Explorer, rồi tới dự án gần nhất trong VS Code."""
    try:
        places = [files.explorer()[0]]
    except LocalError:
        places = []
    return places + [p if p.is_dir() else p.parent for p in dev.recent_projects()[:1]]


def project() -> Path:
    for folder in _places():
        code, said = _git(folder, "rev-parse", "--show-toplevel")
        if code == 0 and said:
            return Path(said)
    raise LocalError(NO_REPO)


def _ask(folder: Path, *command: str, timeout: float = 20) -> str:
    code, said = _git(folder, *command, timeout=timeout)
    if code:
        raise LocalError(f"Git báo: {said.splitlines()[-1][:200] if said else 'không rõ lý do'}")
    return said


def _shorten(lines: List[str], what: str) -> str:
    more = f"\nvà {len(lines) - MAX_LINES} {what} nữa" if len(lines) > MAX_LINES else ""
    return "\n".join(lines[:MAX_LINES]) + more


@action("150")
def status(_m: Match, _ctx: Context) -> str:
    folder = project()
    branch, *changes = _ask(folder, "status", "--short", "--branch").splitlines()
    head = f"{folder.name}, nhánh {re.sub(r'[.]{3}.*', '', branch.removeprefix('## '))}: "
    if not changes:
        return head + "không có thay đổi nào."
    return head + f"{calc.pretty(len(changes))} tệp thay đổi.\n" + _shorten(changes, "tệp")


@action("431")
def log(_m: Match, _ctx: Context) -> str:
    folder = project()
    if _git(folder, "rev-parse", "HEAD")[0]:
        return f"{folder.name} chưa có commit nào."
    return f"{folder.name}, commit gần nhất:\n" + _ask(folder, "log", "-5", "--date=format:%d/%m %H:%M", "--format=%h  %ad  %s")


@action("432")
def branches(_m: Match, _ctx: Context) -> str:
    folder = project()
    now = _ask(folder, "branch", "--show-current") or "không nằm trên nhánh nào"
    others = [b for b in _ask(folder, "branch", "--sort=-committerdate", "--format=%(refname:short)").splitlines() if b != now and not b.startswith("(")]
    return f"{folder.name} đang ở nhánh {now}." + (f"\nNhánh khác:\n{_shorten(others, 'nhánh')}" if others else " Không có nhánh nào khác.")


@careful("433")
def stash(_m: Match, _ctx: Context) -> Plan:
    folder = project()
    changes = _ask(folder, "status", "--short").splitlines()
    if not changes:
        return Plan("", lambda: f"{folder.name} không có thay đổi nào để cất.")

    def do() -> str:
        _ask(folder, "stash", "push", "--include-untracked", "-m", f"GlassAgent {files.stamp()}")
        return f"Đã cất {len(changes)} tệp của {folder.name}. Nói \"git stash pop\" để lấy lại."
    return Plan(f"Cất tạm {len(changes)} tệp chưa commit của {folder.name}, thư mục sẽ trở về như commit cuối:\n{_shorten(changes, 'tệp')}", do)


@careful("434")
def unstash(_m: Match, _ctx: Context) -> Plan:
    folder = project()
    kept = _ask(folder, "stash", "list", "--format=%gs").splitlines()
    if not kept:
        return Plan("", lambda: f"{folder.name} không có thay đổi nào đang cất.")

    def do() -> str:
        code, said = _git(folder, "stash", "pop")
        if code:
            hint = "Có chỗ xung đột, bạn mở VS Code để chọn giữ bên nào. Bản cất vẫn còn nguyên." if "CONFLICT" in said else said.splitlines()[-1][:200]
            raise LocalError(f"Chưa lấy lại trọn vẹn được. {hint}")
        return f"Đã lấy lại thay đổi vừa cất vào {folder.name}."
    return Plan(f"Trả lại thay đổi đã cất gần nhất vào {folder.name}: {kept[0][:160]}", do)


@action("435")
def diff(_m: Match, _ctx: Context) -> str:
    folder = project()
    said = _ask(folder, "diff", "--stat=90", "HEAD").splitlines()
    fresh = _ask(folder, "ls-files", "--others", "--exclude-standard").splitlines()
    tail = f"\nThêm {len(fresh)} tệp mới chưa được Git theo dõi." if fresh else ""
    if not said:
        return f"{folder.name} chưa sửa dòng nào.{tail}"
    added, gone = (int(found[1]) if (found := re.search(rf"([0-9]+) {kind}", said[-1])) else 0 for kind in ("insertion", "deletion"))
    return (f"{folder.name}: {len(said) - 1} tệp, thêm {calc.pretty(added)} dòng, bớt {calc.pretty(gone)} dòng.\n"
            + _shorten([line.strip() for line in said[:-1]], "tệp") + tail)


@slow("436", "Đang tải thông tin mới từ remote…")
def fetch(_m: Match, _ctx: Context) -> str:
    folder = project()
    if not _ask(folder, "remote"):
        raise LocalError(f"{folder.name} chưa nối với kho nào trên mạng.")
    _ask(folder, "fetch", "--all", timeout=180)
    code, said = _git(folder, "rev-list", "--left-right", "--count", "HEAD...@{upstream}")
    if code:
        return f"Đã tải thông tin mới cho {folder.name}. Mã trong thư mục giữ nguyên."
    ahead, behind = map(int, said.split())
    return f"Đã tải thông tin mới cho {folder.name}, chưa gộp gì. " + (
        "Nhánh này đang khớp với bản trên mạng." if not ahead and not behind else f"Bản trên mạng hơn {behind} commit, máy này hơn {ahead} commit.")


def web_link(remote: str) -> Optional[str]:
    """Trang web của một địa chỉ remote, bỏ tên đăng nhập và mã truy cập nếu có."""
    m = re.fullmatch(r"(?:ssh://)?[\w.-]+@([\w.-]+)(?::[0-9]+)?[:/](.+?)(?:\.git)?/?", remote)
    if m:
        return f"https://{m[1]}/{m[2]}"
    parts = urlsplit(remote)
    return f"https://{parts.hostname}{re.sub(r'(?:[.]git)?/?$', '', parts.path)}" if parts.scheme in ("http", "https") and parts.hostname else None


@action("437")
def open_remote(_m: Match, _ctx: Context) -> str:
    folder = project()
    code, said = _git(folder, "remote", "get-url", "origin")
    link = None if code else web_link(said)
    if not link:
        raise LocalError(f"{folder.name} chưa nối với kho nào trên mạng.")
    windows.open_target(link)
    return f"Đã mở {link}"


@action("438")
def commit_code(_m: Match, ctx: Context) -> str:
    folder = project()
    code = _ask(folder, "rev-parse", "--short", "HEAD")
    ctx.clips.write(code, ctx, "Chép mã commit")
    return f"Đã chép mã commit mới nhất của {folder.name}: {code}"


@action("439")
def versions(_m: Match, _ctx: Context) -> str:
    lines = []
    for name, (program, *rest) in TOOLS:
        exe = shutil.which(program)
        code, said = windows.run([exe, *rest]) if exe else (1, "")
        found = re.search(r"[0-9]+(?:\.[0-9]+)+", said) if not code else None
        lines.append(f"{name}: {found[0] if found else 'chưa cài'}")
    return "\n".join(lines)


def _heavy(root: Path) -> Iterator[Path]:
    for here, names, _ in os.walk(root):
        for name in [n for n in names if n in HEAVY]:
            names.remove(name)
            path = Path(here) / name
            if not path.is_symlink():
                yield path
        names[:] = [n for n in names if n != ".git"]


@careful("440")
def clean(_m: Match, _ctx: Context) -> Plan:
    folder = project()
    found = list(_heavy(folder))
    if not found:
        return Plan("", lambda: f"{folder.name} không có node_modules hay __pycache__ nào.")
    names = [str(p.relative_to(folder)) for p in found]

    def do() -> str:
        left = 0
        for path in found:
            shutil.rmtree(path, ignore_errors=True)
            left += path.exists()
        return f"Đã xóa {len(found) - left} thư mục trong {folder.name}." + (f" Còn {left} thư mục đang có phần mềm dùng." if left else "")
    return Plan(f"Xóa hẳn {len(found)} thư mục trong {folder.name}, không qua Thùng rác:\n{_shorten(names, 'thư mục')}\nMã nguồn giữ nguyên. Muốn chạy lại dự án thì cài thư viện lại.", do)
