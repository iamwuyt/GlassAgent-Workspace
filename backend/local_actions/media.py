"""Nhóm 7: đầu ra âm thanh, ảnh, ghi âm và micro. Phím nhạc nằm ở apps.py."""
from __future__ import annotations

import io
import re
from pathlib import Path
from typing import Callable, List, Optional, Tuple

from . import clock, files, windows
from .calc import fold
from .registry import Context, LocalError, action
from .router import Match

HEADPHONES = re.compile(r"headphone|headset|earphone|earbud|airpod|buds|tai nghe|bluetooth|hands-?free")
SPEAKERS = re.compile(r"speaker|loa")
IMAGES = {".jpg", ".jpeg", ".png", ".webp", ".bmp"}
MAX_IMAGES = 300
PDF_EDGE = 2000
_memo: Optional[windows.Recorder] = None


@action("63")
def output(m: Match, ctx: Context) -> str:
    found = windows.outputs()
    now = next((o for o in found if o.current), None)
    if m.op == "next":
        ahead = found.index(now) + 1 if now else 0
        choice = (found[ahead:] + found[:ahead])[0] if len(found) > 1 else None
    else:
        wear = [o for o in found if HEADPHONES.search(fold(o.name))]
        fit = wear if m.op == "headphones" else [o for o in found if o not in wear and SPEAKERS.search(fold(o.name))]
        choice = next(iter(fit), None)
    if not choice:
        names = ", ".join(o.name for o in found)
        raise LocalError(f"Không thấy {'tai nghe' if m.op == 'headphones' else 'loa khác'} nào đang nối. Máy đang có: {names}.")
    if choice.current:
        return f"Âm thanh đang phát ra {choice.name} rồi."
    windows.use_output(choice.id)
    if now:
        ctx.on_undo("Đổi đầu ra âm thanh", lambda: windows.use_output(now.id))
    return f"Đã chuyển âm thanh sang {choice.name}."


def _images() -> Tuple[Path, List[Path]]:
    folder, chosen = files.explorer()
    if len(chosen) == 1 and chosen[0].is_dir():
        folder, chosen = chosen[0], []
    found = [p for p in chosen or files._files(folder) if p.is_file() and p.suffix.lower() in IMAGES]
    if not found:
        raise LocalError(f"Không thấy ảnh nào trong \"{folder}\".")
    if len(found) > MAX_IMAGES:
        raise LocalError(f"Có {len(found)} ảnh, mỗi lần mình chỉ làm tối đa {MAX_IMAGES} ảnh. Bạn chọn bớt nhé.")
    return folder, found


def _flat(image):  # type: ignore[no-untyped-def]
    """JPEG và PDF không có nền trong suốt nên lót nền trắng."""
    from PIL import Image

    if image.mode in ("RGBA", "LA", "PA") or "transparency" in image.info:
        image = image.convert("RGBA")
        white = Image.new("RGB", image.size, "white")
        white.paste(image, mask=image.getchannel("A"))
        return white
    return image.convert("RGB")


def _save(image, path: Path, icc: Optional[bytes] = None, quality: int = 88) -> None:  # type: ignore[no-untyped-def]
    """`icc`: hồ sơ màu của ảnh gốc. Thiếu nó thì ảnh chụp bằng iPhone bị nhạt màu."""
    kind = {".jpg": "JPEG", ".jpeg": "JPEG", ".png": "PNG", ".webp": "WEBP", ".bmp": "BMP"}[path.suffix.lower()]
    if kind == "JPEG":
        image = _flat(image)
    extra = {"quality": quality} if kind in ("JPEG", "WEBP") else {}
    if icc and kind != "BMP" and image.mode in ("RGB", "RGBA"):
        extra["icc_profile"] = icc
    image.save(path, kind, **extra)


def _convert(ctx: Context, label: str, folder: Path, found: List[Path], where: str, change: Callable[[object], object], suffix: str = "",
             quality: int = 88) -> Tuple[Path, int, int]:
    """Làm bản mới trong thư mục con `where`, ảnh gốc giữ nguyên."""
    from PIL import Image, ImageOps

    target, made, missed = files.free_name(folder / where), [], 0
    target.mkdir()
    for path in found:
        out = files.free_name(target / (path.stem + (suffix or path.suffix)))
        try:
            with Image.open(path) as image:
                _save(change(ImageOps.exif_transpose(image)), out, image.info.get("icc_profile"), quality)
            made.append(out)
        except (OSError, ValueError, Image.DecompressionBombError):
            out.unlink(missing_ok=True)
            missed += 1

    def back() -> None:
        for out in made:
            out.unlink(missing_ok=True)
        files._back([], [target])
    if not made:
        target.rmdir()
        raise LocalError("Không đọc được ảnh nào.")
    ctx.on_undo(label, back)
    return target, len(made), missed


def _unread(count: int) -> str:
    return f" Có {count} ảnh bị hỏng nên mình bỏ qua." if count else ""


@action("64")
def shrink(m: Match, ctx: Context) -> str:
    edge = int(m.args["px"])
    folder, found = _images()

    def smaller(image):  # type: ignore[no-untyped-def]
        image.thumbnail((edge, edge))
        return image
    target, count, missed = _convert(ctx, "Thu nhỏ ảnh", folder, found, f"Ảnh {edge}px", smaller)
    return f"Đã thu nhỏ {count} ảnh về cạnh dài {edge}px, để ở {target}. Ảnh gốc giữ nguyên.{_unread(missed)}"


@action("65")
def convert(m: Match, ctx: Context) -> str:
    folder, found = _images()
    same = {"jpg": (".jpg", ".jpeg")}.get(m.op, (f".{m.op}",))
    found = [p for p in found if p.suffix.lower() not in same]
    if not found:
        return f"Các ảnh này đã là {m.op.upper()} rồi."
    target, count, missed = _convert(ctx, "Đổi định dạng ảnh", folder, found, f"Ảnh {m.op.upper()}", lambda image: image, f".{m.op}")
    return f"Đã đổi {count} ảnh sang {m.op.upper()}, để ở {target}. Ảnh gốc giữ nguyên.{_unread(missed)}"


@action("66")
def to_pdf(_m: Match, ctx: Context) -> str:
    from PIL import Image, ImageOps
    from pypdf import PdfReader, PdfWriter

    folder, found = _images()
    book, missed = PdfWriter(), 0
    for path in found:  # từng trang một để nhiều ảnh lớn không chiếm hết RAM
        page = io.BytesIO()
        try:
            with Image.open(path) as image:
                sheet = _flat(ImageOps.exif_transpose(image))
                sheet.thumbnail((PDF_EDGE, PDF_EDGE))
                sheet.save(page, "PDF", resolution=150, quality=82)
        except (OSError, ValueError, Image.DecompressionBombError):
            missed += 1
            continue
        book.append(PdfReader(page))
    if not book.pages:
        raise LocalError("Không đọc được ảnh nào.")
    target = files.free_name(folder / f"Ảnh ghép {files.stamp()}.pdf")
    with target.open("wb") as out:
        book.write(out)
    ctx.on_undo("Ghép ảnh thành PDF", target.unlink)
    return f"Đã ghép {len(book.pages)} ảnh thành {target} ({files.size(target.stat().st_size)}).{_unread(missed)}"


@action("67")
def snip(_m: Match, _ctx: Context) -> str:
    windows.open_target("ms-screenclip:")
    return "Bạn kéo chuột chọn vùng cần cắt, ảnh sẽ nằm sẵn trong clipboard."


@action("68")
def record(m: Match, _ctx: Context) -> str:
    global _memo
    if m.op == "start":
        if _memo and _memo.is_alive():
            return "Mình đang ghi âm rồi. Nói \"dừng ghi âm\" để lưu."
        memo = windows.Recorder(files.home() / f"Ghi âm {files.stamp()}.wav")
        memo.begin()
        _memo = memo
        return "Đang ghi âm. Nói hoặc gõ \"dừng ghi âm\" để lưu."
    memo, _memo = _memo, None
    if not memo:
        raise LocalError("Hiện không có bản ghi âm nào đang chạy.")
    length = memo.finish()
    return f"Đã lưu bản ghi âm {clock.spoken_length(max(1, round(length)))} vào {memo.path}"


@action("70")
def microphone(m: Match, ctx: Context) -> str:
    on = m.op == "on"
    set_microphone(on)
    ctx.on_undo("Tắt hoặc bật micro", lambda: set_microphone(not on))
    return "Đã tắt micro toàn máy." if on else "Đã bật lại micro."


def set_microphone(muted: bool) -> None:
    with windows.Microphone() as mic:
        mic.muted = muted
