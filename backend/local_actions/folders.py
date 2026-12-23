"""Nhóm 24: tìm, xếp và sao lưu tệp."""
from __future__ import annotations

import hashlib
import os
import re
import shutil
import stat
import time
from collections import defaultdict
from pathlib import Path
from typing import Dict, Iterator, List, Tuple

from . import clocks, files, windows
from .media import IMAGES
from .registry import Context, LocalError, Plan, action, careful
from .router import Match

DAY = 86400
MAX_TREE = 400
TREE_SKIP = {"node_modules", ".git", "__pycache__", ".venv", "venv", "build", "dist"}
MAX_COPY = 20_000
UNSAFE = {".exe", ".msi", ".bat", ".cmd", ".ps1", ".vbs", ".js", ".scr", ".com", ".reg", ".lnk", ".jar", ".msix", ".appx", ".hta", ".wsf"}
PARTIAL = {".crdownload", ".part", ".tmp", ".partial"}


def _listed(paths: List[Path], root: Path, limit: int = 15) -> str:
    def short(path: Path) -> str:
        return str(path.relative_to(root)) if path.is_relative_to(root) else str(path)
    return "\n".join(f"{i}. {short(p)}" for i, p in enumerate(paths[:limit], 1)) + (f"\nvà {len(paths) - limit} tệp nữa." if len(paths) > limit else "")


def _walk(folder: Path) -> Iterator[Path]:
    for here, inner, names in os.walk(folder):
        inner[:] = sorted(n for n in inner if not n.startswith(".") and n not in TREE_SKIP and not os.path.islink(os.path.join(here, n)))
        for name in names:
            path = Path(here, name)
            if not path.is_symlink() and not files._hidden(path):
                yield path


@action("231")
def recent(_m: Match, _ctx: Context) -> str:
    since, found = time.time() - DAY, []
    for name in ("desktop", "documents", "downloads"):
        folder = windows.folder(name)
        found += [p for p in _walk(folder) if p.stat().st_mtime >= since] if folder.is_dir() else []
    found = sorted(set(found), key=lambda p: -p.stat().st_mtime)
    if not found:
        return "24 giờ qua không có tệp nào thay đổi trong Màn hình nền, Tài liệu và Tải xuống."
    return f"{len(found)} tệp thay đổi trong 24 giờ qua, mới nhất đứng đầu:\n" + _listed(found, Path.home())


def _digest(path: Path) -> str:
    with path.open("rb") as data:
        return hashlib.file_digest(data, "sha256").hexdigest() if hasattr(hashlib, "file_digest") else hashlib.sha256(data.read()).hexdigest()


@action("232")
def twins(_m: Match, _ctx: Context) -> str:
    folder, until = files.explorer()[0], time.monotonic() + files.SCAN_SEC
    sizes: Dict[int, List[Path]] = defaultdict(list)
    for path in _walk(folder):
        sizes[path.stat().st_size].append(path)
    same: Dict[Tuple[int, str], List[Path]] = defaultdict(list)
    late = False
    for size, paths in sorted(sizes.items(), reverse=True):
        for path in paths if size and len(paths) > 1 else []:
            if time.monotonic() > until:
                late = True
                break
            try:
                same[size, _digest(path)].append(path)
            except OSError:
                continue
    groups = [(size, paths) for (size, _), paths in same.items() if len(paths) > 1]
    note = f"\nMình dừng sau {files.SCAN_SEC} giây nên có thể còn sót." if late else ""
    if not groups:
        return f"Không có tệp nào trùng nhau trong \"{folder}\"." + note
    waste = sum(size * (len(paths) - 1) for size, paths in groups)
    lines = [f"{i}. {files.size(size)}: " + " và ".join(str(p.relative_to(folder)) for p in paths[:4]) for i, (size, paths) in enumerate(groups[:10], 1)]
    return f"Có {len(groups)} nhóm tệp giống hệt nhau, bỏ bản thừa thì lấy lại {files.size(waste)}:\n" + "\n".join(lines) + "\nMình chỉ liệt kê, chưa xóa tệp nào." + note


@action("233")
def spare_copy(_m: Match, ctx: Context) -> str:
    chosen = [p for p in files.explorer()[1] if p.is_file()]
    if not chosen:
        raise LocalError("Bạn chọn tệp cần giữ bản dự phòng trong File Explorer rồi ra lệnh lại nhé.")
    made = []
    for path in chosen[:100]:
        target = files.free_name(path.with_name(f"{path.stem} (dự phòng {clocks._now():%Y-%m-%d}){path.suffix}"))
        shutil.copy2(path, target)
        made.append(target)
    ctx.on_undo("Tạo bản dự phòng", lambda: files.discard(*made))
    return f"Đã tạo bản dự phòng: {made[0].name}" + (f" và {len(made) - 1} tệp nữa." if len(made) > 1 else ".")


def _shots() -> Tuple[Path, List[Path]]:
    """Thư mục ảnh chụp màn hình của Windows và ảnh chụp nằm ngay trong đó hoặc trong Ảnh/GlassAgent."""
    pictures = windows.folder("pictures")
    folders = [pictures / "Screenshots", pictures / "GlassAgent"]
    return folders[0], [p for f in folders if f.is_dir() for p in files._files(f) if p.suffix.lower() in IMAGES]


@careful("234")
def shots_by_month(_m: Match, ctx: Context) -> Plan:
    root, found = _shots()
    if not found:
        return Plan("", lambda: "Không có ảnh chụp màn hình nào cần xếp.")
    moves = [(p, root / time.strftime("%Y-%m", time.localtime(p.stat().st_mtime)) / p.name) for p in found]

    def do() -> str:
        made = [f for f in sorted({new.parent for _, new in moves}) if not f.exists()]
        for folder in made:
            folder.mkdir(parents=True)
        done, missed = files._move_all(moves)
        ctx.on_undo("Xếp ảnh chụp màn hình", lambda: files._back(done, made))
        return f"Đã xếp {len(done)} ảnh vào {len({new.parent for _, new in done})} thư mục tháng trong {root}.{files._missed(missed)}"
    return Plan(f"Chuyển {len(moves)} ảnh chụp màn hình vào thư mục con theo tháng trong \"{root}\". Không xóa ảnh nào.", do)


def tree(folder: Path, depth: int = 4) -> List[str]:
    lines = [folder.name or str(folder)]

    def grow(here: Path, lead: str, left: int) -> None:
        inside = sorted((p for p in here.iterdir() if not files._hidden(p)), key=lambda p: (p.is_file(), files.natural(p)))
        for i, path in enumerate(inside):
            if len(lines) >= MAX_TREE:
                return
            last = i == len(inside) - 1
            lines.append(f"{lead}{'└── ' if last else '├── '}{path.name}{'' if path.is_file() else '/'}")
            if path.is_dir() and not path.is_symlink() and path.name not in TREE_SKIP and left > 1:
                try:
                    grow(path, lead + ("    " if last else "│   "), left - 1)
                except OSError:
                    pass
    grow(folder, "", depth)
    return lines


@action("235")
def copy_tree(_m: Match, ctx: Context) -> str:
    folder = files.explorer()[0]
    lines = tree(folder)
    ctx.clips.write("\n".join(lines), ctx, "Chép cây thư mục")
    return f"Đã chép cây thư mục \"{folder.name or folder}\" gồm {len(lines) - 1} mục" + (f", cắt ở {MAX_TREE} dòng." if len(lines) >= MAX_TREE else ".")


def _hollow(folder: Path) -> List[Path]:
    """Các thư mục rỗng, kể cả thư mục chỉ chứa thư mục rỗng. Thư mục con đứng trước."""
    empty: List[Path] = []
    for here, inner, names in os.walk(folder, topdown=False):
        path = Path(here)
        if ".git" in path.parts or path == folder:
            continue
        if not names and all(path / n in empty for n in inner):
            empty.append(path)
    return empty


@careful("236")
def empty_folders(_m: Match, ctx: Context) -> Plan:
    folder = files.explorer()[0]
    if files._system(folder):
        raise LocalError("Đây là thư mục của Windows hoặc của phần mềm nên mình không xóa gì ở đây.")
    found = _hollow(folder)
    if not found:
        return Plan("", lambda: f"\"{folder}\" không có thư mục rỗng nào.")

    def do() -> str:
        gone = []
        for path in found:
            try:
                path.rmdir()
                gone.append(path)
            except OSError:
                pass
        ctx.on_undo("Xóa thư mục rỗng", lambda: [p.mkdir(parents=True, exist_ok=True) for p in reversed(gone)])
        return f"Đã xóa {len(gone)} thư mục rỗng."
    names = ", ".join(str(p.relative_to(folder)) for p in found[:5])
    return Plan(f"Xóa {len(found)} thư mục không chứa tệp nào trong \"{folder}\": {names}{' và các thư mục khác' if len(found) > 5 else ''}.", do)


@careful("237")
def extensions(m: Match, ctx: Context) -> Plan:
    old, new = m.args["q"].lstrip("."), m.args["more"].lstrip(".")
    folder, chosen = files.explorer()
    if files._system(folder):
        raise LocalError("Đây là thư mục của Windows hoặc của phần mềm nên mình không đổi tên hàng loạt ở đây.")
    found = [p for p in chosen or files._files(folder) if p.is_file() and p.suffix.lower() == f".{old}"]
    if old == new or not found:
        return Plan("", lambda: f"Không có tệp .{old} nào cần đổi trong \"{folder}\".")
    if len(found) > files.MAX_RENAME:
        raise LocalError(f"Có {len(found)} tệp, mỗi lần mình chỉ đổi tối đa {files.MAX_RENAME} tệp. Bạn chọn bớt nhé.")

    def do() -> str:
        done, missed = files._move_all((p, p.with_suffix(f".{new}")) for p in found)
        ctx.on_undo("Đổi đuôi hàng loạt", lambda: files._back(done))
        return f"Đã đổi đuôi {len(done)} tệp từ .{old} sang .{new}.{files._missed(missed)}"
    return Plan(f"Đổi đuôi {len(found)} tệp từ .{old} sang .{new} trong \"{folder}\". Chỉ đổi tên, không chuyển đổi nội dung bên trong.", do)


@careful("238")
def to_usb(_m: Match, _ctx: Context) -> Plan:
    folder, chosen = files.explorer()
    source = chosen[0] if len(chosen) == 1 and chosen[0].is_dir() else folder
    drives = [d for d in windows.usb_drives() if not source.is_relative_to(d)]
    if not drives:
        raise LocalError("Không thấy USB hay ổ cứng rời nào đang cắm.")
    if source.parent == source:
        raise LocalError("Mình không chép cả ổ đĩa. Bạn mở đúng thư mục cần sao lưu nhé.")
    target = drives[0] / "Sao lưu GlassAgent" / source.name
    todo = []
    for path in files._inside(source):
        copy, info = target / path.relative_to(source), path.stat()
        if not copy.exists() or copy.stat().st_size != info.st_size or copy.stat().st_mtime < info.st_mtime - 2:  # FAT chỉ ghi giờ chẵn hai giây
            todo.append((path, copy, info.st_size))
        if len(todo) > MAX_COPY:
            raise LocalError(f"Thư mục này có hơn {MAX_COPY} tệp cần chép. Bạn chọn thư mục nhỏ hơn nhé.")
    if not todo:
        return Plan("", lambda: f"Bản trên {drives[0]} đã giống hệt, không cần chép gì.")
    total = sum(size for *_, size in todo)
    if total > shutil.disk_usage(drives[0]).free:
        raise LocalError(f"Cần {files.size(total)} mà {drives[0]} chỉ còn trống {files.size(shutil.disk_usage(drives[0]).free)}.")

    def do() -> str:
        done = 0
        for path, copy, _ in todo:
            try:
                copy.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(path, copy)
                done += 1
            except OSError:
                if not drives[0].exists():
                    raise LocalError(f"USB bị rút ra giữa chừng, mới chép được {done} trên {len(todo)} tệp.") from None
        return f"Đã chép {done} tệp ({files.size(total)}) vào {target}.{files._missed(len(todo) - done)}"
    return Plan(f"Chép {len(todo)} tệp mới hoặc đã sửa ({files.size(total)}) từ \"{source}\" sang \"{target}\". Bản cũ hơn trên đó bị ghi đè, tệp thừa thì để nguyên.", do)


@action("239")
def last_download(_m: Match, _ctx: Context) -> str:
    folder = windows.folder("downloads")
    found = [p for p in files._files(folder) if p.suffix.lower() not in PARTIAL] if folder.is_dir() else []
    if not found:
        raise LocalError("Thư mục Tải xuống đang trống.")
    newest = max(found, key=lambda p: max(p.stat().st_mtime, p.stat().st_ctime))
    if newest.suffix.lower() in UNSAFE:  # tệp chạy được thì để người dùng tự bấm
        windows.open_target(str(folder))
        return f"Tệp mới nhất là \"{newest.name}\", loại có thể chạy lệnh trên máy nên mình không tự mở. Mình đã mở thư mục Tải xuống cho bạn."
    windows.open_target(str(newest))
    return f"Đã mở \"{newest.name}\"."


@action("240")
def read_only(m: Match, ctx: Context) -> str:
    chosen, on = [p for p in files.explorer()[1] if p.is_file()], m.op == "on"
    if not chosen:
        raise LocalError("Bạn chọn tệp trong File Explorer rồi ra lệnh lại nhé.")
    before = [(p, p.stat().st_mode) for p in chosen]
    for path, mode in before:
        path.chmod(mode & ~(stat.S_IWUSR | stat.S_IWGRP | stat.S_IWOTH) if on else mode | stat.S_IWUSR)
    ctx.on_undo("Khóa chỉ đọc", lambda: [p.chmod(mode) for p, mode in before])
    return f"Đã {'khóa chỉ đọc' if on else 'mở khóa'} {len(chosen)} tệp." + (" Muốn sửa thì nói \"bỏ chỉ đọc\"." if on else "")


@action("311")
def old_shots(_m: Match, _ctx: Context) -> str:
    root, found = _shots()
    old = [p for p in found if p.stat().st_mtime < time.time() - 30 * DAY]
    if not old:
        return "Không có ảnh chụp màn hình nào cũ hơn 30 ngày."
    windows.open_target(str(old[0].parent if root != old[0].parent else root))
    return f"Có {len(old)} ảnh chụp màn hình cũ hơn 30 ngày, nặng {files.size(sum(p.stat().st_size for p in old))}. Mình đã mở thư mục để bạn xem, chưa xóa ảnh nào."


def clean_name(text: str) -> str:
    """Tên tệp hợp lệ trên Windows."""
    return re.sub(r'[<>:"/\\|?*\x00-\x1f]', " ", text).strip(" .")[:80]
