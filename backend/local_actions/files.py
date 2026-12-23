"""Nhóm 3: tệp, thư mục và dọn dẹp."""
from __future__ import annotations

import heapq
import os
import re
import shutil
import sys
import tempfile
import time
import zipfile
from pathlib import Path
from typing import Dict, Iterable, Iterator, List, Optional, Tuple

from . import calc, windows
from .registry import Context, LocalError, Plan, action, careful
from .router import Match

KINDS = {
    "Ảnh": "jpg jpeg png gif webp bmp svg heic heif tif tiff ico psd ai",
    "Tài liệu": "pdf doc docx xls xlsx csv ppt pptx txt md rtf odt ods odp epub",
    "Video": "mp4 mov mkv avi webm wmv m4v flv",
    "Âm thanh": "mp3 wav m4a flac ogg aac wma opus",
    "Tệp nén": "zip rar 7z tar gz bz2 xz",
    "Bộ cài": "exe msi msix appx apk iso dmg",
}
KIND_OF = {ext: kind for kind, exts in KINDS.items() for ext in exts.split()}
NAMES = {"downloads": "Tải xuống", "desktop": "Màn hình nền", "documents": "Tài liệu", "pictures": "Ảnh", "glassagent": "GlassAgent"}
MAX_RENAME = 500
OLD_DAYS = 7
SCAN_SEC = 25
BIG = 500 * 1024 ** 2


# ---------- dùng chung ----------
def home() -> Path:
    """Nơi GlassAgent cất tệp nó tạo ra: Tài liệu/GlassAgent."""
    path = windows.folder("documents") / "GlassAgent"
    path.mkdir(parents=True, exist_ok=True)
    return path


def stamp() -> str:
    return time.strftime("%Y-%m-%d %H%M%S")


def size(count: float) -> str:
    for unit in ("byte", "KB", "MB"):
        if count < 1024:
            return f"{round(count)} {unit}"
        count /= 1024
    return f"{calc.pretty(round(count, 1))} GB"


def free_name(path: Path) -> Path:
    """Tên chưa có ai dùng: "a.txt", "a (2).txt"..."""
    stem, number = path.stem if path.suffix else path.name, 2
    out = path
    while out.exists():
        out = path.with_name(f"{stem} ({number}){path.suffix}")
        number += 1
    return out


def explorer() -> Tuple[Path, List[Path]]:
    """Thư mục đang mở trong File Explorer và các mục đang chọn ở đó."""
    found = windows.explorer_folders()
    if not found:
        raise LocalError("Bạn mở thư mục cần làm trong File Explorer trước, chọn tệp nếu cần, rồi ra lệnh lại nhé.")
    return Path(found[0]["folder"]), [Path(p) for p in found[0]["items"] if p and os.path.exists(p)]


def natural(path: Path) -> List[object]:
    """Thứ tự người dùng mong đợi: "trang 2" đứng trước "trang 10"."""
    return [(0, int(part), "") if part.isdecimal() else (1, 0, part) for part in re.split(r"([0-9]+)", path.name.lower()) if part]


def pick(kinds: Iterable[str], what: str) -> List[Path]:
    """Các tệp đúng loại đang chọn trong File Explorer; chưa chọn gì thì lấy cả thư mục đang mở."""
    folder, chosen = explorer()
    if len(chosen) == 1 and chosen[0].is_dir():
        folder, chosen = chosen[0], []
    found = [p for p in chosen or _files(folder) if p.is_file() and p.suffix.lower() in kinds]
    if not found:
        raise LocalError(f"Không thấy {what} nào " + ("trong các mục đang chọn." if chosen else f"trong \"{folder}\"."))
    return sorted(found, key=natural)


def pick_one(kinds: Iterable[str], what: str) -> Path:
    found = pick(kinds, what)
    if len(found) > 1:
        raise LocalError(f"Đang có {len(found)} {what}. Bạn bấm chọn đúng một tệp trong File Explorer rồi ra lệnh lại nhé.")
    return found[0]


def discard(*paths: Path) -> None:
    for path in paths:
        path.unlink(missing_ok=True)


def _system(folder: Path) -> bool:
    """Thư mục của Windows và phần mềm: không đổi tên hàng loạt ở đây."""
    roots = [os.environ.get(k) for k in ("SystemRoot", "ProgramFiles", "ProgramFiles(x86)", "ProgramData", "APPDATA", "LOCALAPPDATA")]
    here = os.path.normcase(folder)
    return folder.parent == folder or any(r and (here + os.sep).startswith(os.path.normcase(r) + os.sep) for r in roots)


def _hidden(path: Path) -> bool:
    return path.name.startswith((".", "~$")) or path.name.lower() in ("desktop.ini", "thumbs.db") or bool(
        getattr(path.lstat(), "st_file_attributes", 0) & 0x6)


def _files(folder: Path) -> List[Path]:
    return sorted((p for p in folder.iterdir() if p.is_file() and not p.is_symlink() and not _hidden(p)), key=lambda p: p.name.lower())


def _move_all(moves: Iterable[Tuple[Path, Path]]) -> Tuple[List[Tuple[Path, Path]], int]:
    """Chuyển từng tệp, tệp đang bị phần mềm khác giữ thì bỏ qua. Trả về các cặp đã chuyển và số tệp bỏ qua."""
    done, missed = [], 0
    for old, new in moves:
        try:
            new = free_name(new)
            old.rename(new)
            done.append((old, new))
        except OSError:
            missed += 1
    return done, missed


def _back(done: List[Tuple[Path, Path]], made: Iterable[Path] = ()) -> None:
    lost = 0
    for old, new in reversed(done):
        try:
            if old.exists():
                raise FileExistsError
            new.rename(old)
        except OSError:
            lost += 1
    for folder in made:
        try:
            folder.rmdir()  # chỉ xóa được khi trống
        except OSError:
            pass
    if lost:
        raise LocalError(f"Đã trả lại {len(done) - lost} tệp, còn {lost} tệp không trả được vì đã bị đổi tên, xóa hoặc đang mở.")


def _missed(count: int) -> str:
    return f" Có {count} tệp đang mở ở phần mềm khác nên mình để nguyên." if count else ""


# ---------- tác vụ ----------
@action("21")
def open_folder(m: Match, _ctx: Context) -> str:
    what = m.args["what"]
    windows.open_target(str(home() if what == "glassagent" else windows.folder(what)))
    return f"Đã mở thư mục {NAMES[what]}."


@careful("22")
def tidy_downloads(_m: Match, ctx: Context) -> Plan:
    folder = windows.folder("downloads")
    groups: Dict[str, List[Path]] = {}
    for path in _files(folder) if folder.is_dir() else []:
        kind = KIND_OF.get(path.suffix[1:].lower())
        if kind:
            groups.setdefault(kind, []).append(path)
    if not groups:
        return Plan("", lambda: "Thư mục Tải xuống đã gọn, không có tệp nào cần xếp lại.")

    def do() -> str:
        made = [folder / kind for kind in groups if not (folder / kind).exists()]
        for path in made:
            path.mkdir()
        done, missed = _move_all((p, folder / kind / p.name) for kind, paths in groups.items() for p in paths)
        ctx.on_undo("Gom gọn thư mục Tải xuống", lambda: _back(done, made))
        return f"Đã xếp {len(done)} tệp trong Tải xuống vào {len(groups)} thư mục theo loại.{_missed(missed)}"
    total = sum(map(len, groups.values()))
    detail = ", ".join(f"{len(paths)} vào {kind}" for kind, paths in sorted(groups.items(), key=lambda g: -len(g[1])))
    return Plan(f"Chuyển {total} tệp ở thư mục Tải xuống vào các thư mục con: {detail}. Không xóa tệp nào.", do)


@careful("23")
def rename_with_date(_m: Match, ctx: Context) -> Plan:
    folder, chosen = explorer()
    if _system(folder):
        raise LocalError("Đây là thư mục của Windows hoặc của phần mềm nên mình không đổi tên hàng loạt ở đây.")
    pool = [p for p in chosen if p.is_file()] if chosen else _files(folder)
    moves = [(p, p.with_name(f"{time.strftime('%Y-%m-%d', time.localtime(p.stat().st_mtime))} {p.name}"))
             for p in pool if not re.match(r"\d{4}-\d{2}-\d{2}", p.name)]
    if not moves:
        return Plan("", lambda: "Không có tệp nào cần thêm ngày.")
    if len(moves) > MAX_RENAME:
        raise LocalError(f"Có {len(moves)} tệp, mỗi lần mình chỉ đổi tên tối đa {MAX_RENAME} tệp. Bạn chọn bớt rồi ra lệnh lại nhé.")

    def do() -> str:
        done, missed = _move_all(moves)
        ctx.on_undo("Đổi tên hàng loạt", lambda: _back(done))
        return f"Đã thêm ngày vào tên {len(done)} tệp.{_missed(missed)}"
    return Plan(f"Thêm ngày sửa gần nhất vào đầu tên {len(moves)} tệp trong \"{folder}\". Ví dụ: \"{moves[0][0].name}\" thành \"{moves[0][1].name}\".", do)


def _inside(path: Path) -> Iterator[Path]:
    if path.is_symlink():
        return
    if path.is_file():
        yield path
        return
    for root, folders, names in os.walk(path):
        folders[:] = [f for f in folders if not os.path.islink(os.path.join(root, f))]
        yield from (Path(root, name) for name in names if not os.path.islink(os.path.join(root, name)))


@action("24")
def compress(_m: Match, ctx: Context) -> str:
    folder, chosen = explorer()
    sources = chosen or [folder]
    base = sources[0].parent
    if base == sources[0]:
        raise LocalError("Mình không nén cả ổ đĩa. Bạn chọn thư mục hoặc tệp cần nén nhé.")
    name = sources[0].stem if sources[0].is_file() else sources[0].name
    target = free_name(base / f"{name if len(sources) == 1 else base.name or 'Tệp nén'}.zip")
    draft, count = target.with_suffix(".zip.part"), 0
    try:
        with zipfile.ZipFile(draft, "w", zipfile.ZIP_DEFLATED, strict_timestamps=False) as box:
            for source in sources:
                for path in _inside(source):
                    if path != draft:
                        box.write(path, path.relative_to(base))
                        count += 1
        if not count:
            raise LocalError("Thư mục này đang trống nên không có gì để nén.")
        draft.rename(target)
    finally:
        draft.unlink(missing_ok=True)
    ctx.on_undo("Nén thành zip", target.unlink)
    return f"Đã nén {count} tệp thành {target} ({size(target.stat().st_size)})."


@action("25")
def extract(_m: Match, _ctx: Context) -> str:
    try:
        chosen = explorer()[1]
    except LocalError:
        chosen = []
    downloads = windows.folder("downloads")
    pool = [p for p in chosen if p.suffix.lower() == ".zip"] or sorted(downloads.glob("*.zip"), key=lambda p: -p.stat().st_mtime)
    if not pool:
        raise LocalError("Không thấy tệp .zip nào đang chọn hay trong thư mục Tải xuống.")
    source = pool[0]
    try:
        with zipfile.ZipFile(source) as box:
            items = box.infolist()
            if any(i.flag_bits & 1 for i in items):
                raise LocalError(f"\"{source.name}\" có đặt mật khẩu nên mình không tự giải nén được.")
            total = sum(i.file_size for i in items)
            if total > shutil.disk_usage(source.parent).free - 1024 ** 3:
                raise LocalError(f"\"{source.name}\" bung ra cần {size(total)}, ổ đĩa không đủ chỗ.")
            target = free_name(source.with_suffix(""))
            target.mkdir()
            box.extractall(target)  # zipfile tự bỏ đường dẫn tuyệt đối và ".."
    except zipfile.BadZipFile as exc:
        raise LocalError(f"\"{source.name}\" bị hỏng hoặc chưa tải xong.") from exc
    windows.open_target(str(target))
    return f"Đã giải nén \"{source.name}\" vào {target}"


SKIP = {"windows", "$recycle.bin", "system volume information", "winsxs", "proc", "sys", "dev"}


def _walk_sizes(roots: List[Path], until: float) -> Iterator[Tuple[int, str]]:
    seen = set()
    stack = [str(r) for r in reversed(roots)]
    while stack and time.monotonic() < until:
        here = stack.pop()
        if here in seen:
            continue
        seen.add(here)
        try:
            with os.scandir(here) as entries:
                for entry in entries:
                    try:
                        info = entry.stat(follow_symlinks=False)
                        if entry.is_symlink() or getattr(info, "st_file_attributes", 0) & 0x400:  # liên kết, tệp OneDrive chưa tải
                            continue
                        if entry.is_dir(follow_symlinks=False):
                            if entry.name.lower() not in SKIP:
                                stack.append(entry.path)
                        else:
                            yield info.st_size, entry.path
                    except OSError:
                        continue
        except OSError:
            continue


def _drives() -> List[Path]:
    import psutil

    return [Path(p.mountpoint) for p in psutil.disk_partitions() if "fixed" in p.opts] if sys.platform == "win32" else []


@action("26")
def biggest(_m: Match, _ctx: Context) -> str:
    until = time.monotonic() + SCAN_SEC
    top = heapq.nlargest(10, _walk_sizes([Path.home(), *_drives()], until))
    late = f" Mình dừng sau {SCAN_SEC} giây nên có thể còn sót." if time.monotonic() >= until else ""
    if not top:
        return "Không đọc được tệp nào trên máy."
    big = [t for t in top if t[0] >= BIG]
    head = "Các tệp nặng nhất trên 500 MB:" if big else "Không có tệp nào trên 500 MB. Nặng nhất là:"
    return head + "\n" + "\n".join(f"{i}. {size(count)}: {path}" for i, (count, path) in enumerate(big or top[:3], 1)) + ("\n" + late.strip() if late else "")


@careful("27")
def empty_bin(_m: Match, _ctx: Context) -> Plan:
    count, total = windows.recycle_bin()
    if not count:
        return Plan("", lambda: "Thùng rác đang trống.")

    def do() -> str:
        windows.empty_recycle_bin()
        return f"Đã dọn Thùng rác, lấy lại {size(total)}."
    return Plan(f"Xóa vĩnh viễn {count} mục trong Thùng rác ({size(total)}). Việc này không hoàn tác được.", do)


@careful("28")
def clean_temp(_m: Match, _ctx: Context) -> Plan:
    root, before = Path(tempfile.gettempdir()), time.time() - OLD_DAYS * 86400
    old: List[Tuple[Path, int]] = []
    for here, folders, names in os.walk(root):
        # _MEI: thư mục chạy của các phần mềm đóng gói kiểu GlassAgent, có thể đang dùng.
        folders[:] = [f for f in folders if not f.startswith("_MEI") and not os.path.islink(os.path.join(here, f))]
        for name in names:
            path = Path(here, name)
            try:
                info = path.lstat()
            except OSError:
                continue
            if max(info.st_mtime, info.st_ctime) < before and not path.is_symlink():
                old.append((path, info.st_size))
    if not old:
        return Plan("", lambda: f"Không có tệp tạm nào cũ hơn {OLD_DAYS} ngày.")

    def do() -> str:
        count = total = 0
        for path, length in old:
            try:
                path.unlink()
                count, total = count + 1, total + length
            except OSError:
                pass
        return f"Đã xóa {count} tệp tạm, lấy lại {size(total)}."
    return Plan(f"Xóa vĩnh viễn {len(old)} tệp tạm không đụng tới hơn {OLD_DAYS} ngày ({size(sum(s for _, s in old))}) trong {root}.", do)


@action("29")
def project(m: Match, ctx: Context) -> str:
    try:
        base: Optional[Path] = explorer()[0]
    except LocalError:
        base = None
    if base is None or _system(base):
        base = windows.folder("documents")
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', " ", m.args.get("text", "")).strip(" .")[:80]
    target = free_name(base / (name or time.strftime("Dự án %Y-%m-%d")))
    parts = [target / part for part in ("01_Input", "02_Work", "03_Out")]
    for part in parts:
        part.mkdir(parents=True)
    ctx.on_undo("Tạo khung thư mục dự án", lambda: _back([], [*parts, target]))
    windows.open_target(str(target))
    return f"Đã tạo {target} với ba thư mục 01_Input, 02_Work và 03_Out."


@action("30")
def copy_path(_m: Match, ctx: Context) -> str:
    folder, chosen = explorer()
    paths = [str(p) for p in chosen or [folder]]
    ctx.clips.write("\n".join(paths), ctx, "Chép đường dẫn tệp")
    return "Đã chép đường dẫn:\n" + "\n".join(paths[:5]) + (f"\nvà {len(paths) - 5} đường dẫn nữa." if len(paths) > 5 else "")
