"""Nhóm 32: nén, ghép, cắt viền và lấy màu của ảnh. Luôn làm ra ảnh mới, ảnh gốc giữ nguyên."""
from __future__ import annotations

import base64
import io
import subprocess
from pathlib import Path
from typing import Any, List, Tuple

from . import files, windows
from .images import _batch, _font, _keep, _one_image, _read
from .lines import swatch
from .media import IMAGES, _convert, _images, _unread
from .registry import Context, LocalError, Reply, action, slow
from .router import Match

SIZE = (1920, 1080)


@action("312")
def lighter(_m: Match, ctx: Context) -> str:
    folder, found = _images()
    found = [p for p in found if p.suffix.lower() in (".jpg", ".jpeg")]
    if not found:
        raise LocalError("Không thấy ảnh JPG nào. Ảnh PNG thì bạn nói \"đổi ảnh sang JPG\" sẽ nhẹ hơn nhiều.")
    target, count, missed = _convert(ctx, "Nén ảnh JPG", folder, found, "Ảnh nén", lambda image: image, quality=74)
    old = sum(p.stat().st_size for p in found)
    new = sum(p.stat().st_size for p in target.iterdir())
    if new >= old * 0.95:
        ctx.undos.pop()[1]()  # type: ignore[misc]
        return "Các ảnh này đã nhẹ sẵn, nén thêm chỉ làm giảm chất lượng nên mình không tạo ảnh mới."
    return f"Đã nén {count} ảnh từ {files.size(old)} còn {files.size(new)}, cỡ ảnh không đổi, để ở {target}.{_unread(missed)}"


@slow("313", "Đang đổi ảnh HEIC sang JPG…")
def from_heic(_m: Match, ctx: Context) -> str:
    found = files.pick((".heic", ".heif"), "ảnh HEIC")[:200]
    target, made, reason = files.free_name(found[0].parent / "Ảnh JPG từ HEIC"), [], ""
    target.mkdir()

    def back() -> None:
        files.discard(*made)
        files._back([], [target])
    for path in found:
        out = files.free_name(target / f"{path.stem}.jpg")
        try:
            windows.heic_to_jpg(path, out)
            made.append(out)
        except (OSError, subprocess.SubprocessError) as exc:
            files.discard(out)
            reason = str(exc)
    if not made:
        back()
        raise LocalError("Windows chưa đọc được ảnh HEIC. Bạn cài miễn phí \"HEIF Image Extensions\" trong Microsoft Store rồi ra lệnh lại nhé." + (f" ({reason[:120]})" if reason else ""))
    ctx.on_undo("Đổi HEIC sang JPG", back)
    return f"Đã đổi {len(made)} ảnh HEIC sang JPG, để ở {target}.{_unread(len(found) - len(made))}"


def rounded(image: Any) -> Any:
    """Bo góc và thêm bóng đổ mềm trên nền trong suốt."""
    from PIL import Image, ImageDraw, ImageFilter

    image = image.convert("RGBA")
    edge = min(image.size)
    curve, pad = max(8, edge // 28), max(16, edge // 14)
    mask = Image.new("L", image.size, 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, image.width - 1, image.height - 1), curve, fill=255)
    out = Image.new("RGBA", (image.width + pad * 2, image.height + pad * 2), (0, 0, 0, 0))
    shade = Image.new("L", out.size, 0)
    shade.paste(mask.point(lambda v: v * 90 // 255), (pad, pad + pad // 4))
    out.putalpha(shade.filter(ImageFilter.GaussianBlur(pad / 3)))
    cut = Image.composite(image, Image.new("RGBA", image.size, (0, 0, 0, 0)), mask)
    out.alpha_composite(cut, (pad, pad))
    return out


@action("314")
def card(_m: Match, ctx: Context) -> str:
    path = _one_image()
    image, _ = _read(path)
    target = _keep(ctx, "Bo góc ảnh", rounded(image), None, path.with_name(f"{path.stem} bo góc.png"))
    return f"Đã bo góc và đổ bóng \"{path.name}\", nền trong suốt: {target}"


@action("315")
def before_after(_m: Match, ctx: Context) -> str:
    from PIL import Image, ImageDraw

    folder, found = _images()
    if len(found) != 2:
        raise LocalError(f"Bạn chọn đúng 2 ảnh trong File Explorer nhé, đang có {len(found)}.")
    pictures = [_read(p)[0].convert("RGB") for p in sorted(found, key=files.natural)]
    high = min(1600, *(p.height for p in pictures))
    pictures = [p.resize((max(1, p.width * high // p.height), high)) for p in pictures]
    gap = max(6, high // 100)
    sheet = Image.new("RGB", (sum(p.width for p in pictures) + gap, high), "white")
    pen, size, left = ImageDraw.Draw(sheet), max(16, high // 22), 0
    font = _font(size)
    for picture, word in zip(pictures, ("Trước", "Sau")):
        sheet.paste(picture, (left, 0))
        pen.rounded_rectangle((left + size // 2, size // 2, left + size * 3 / 2 + pen.textlength(word, font=font), size * 2.2), size // 2, fill=(20, 24, 32))
        pen.text((left + size, size * 1.35), word, font=font, anchor="lm", fill="white")
        left += picture.width + gap
    target = _keep(ctx, "Ghép ảnh trước và sau", sheet, None, folder / f"Trước và sau {files.stamp()}.jpg")
    return f"Đã ghép hai ảnh theo thứ tự tên, ảnh đầu là Trước: {target}"


def scanned(image: Any) -> Any:
    """Giấy trắng, chữ đậm: chia ảnh cho nền sáng tối quanh từng chỗ rồi tăng tương phản."""
    from PIL import Image, ImageChops, ImageFilter

    gray = image.convert("L")
    small = gray.resize((max(1, gray.width // 8), max(1, gray.height // 8)), Image.Resampling.BOX)
    paper = small.filter(ImageFilter.MaxFilter(5)).filter(ImageFilter.GaussianBlur(6)).resize(gray.size, Image.Resampling.BICUBIC)
    flat = ImageChops.invert(ImageChops.subtract(paper, gray))
    return flat.point(lambda v: max(0, min(255, (v - 90) * 255 // 125))).filter(ImageFilter.UnsharpMask(1.2, 80, 2)).convert("RGB")


@action("316")
def scan(_m: Match, ctx: Context) -> str:
    return _batch(ctx, "Làm giống bản scan", "Ảnh scan", "Đã làm {count} ảnh giống bản scan", scanned)


@action("317")
def measure(_m: Match, _ctx: Context) -> str:
    from PIL import ImageGrab

    try:
        copied = ImageGrab.grabclipboard()
    except (OSError, NotImplementedError):
        copied = None
    if copied is not None and not isinstance(copied, list):
        return f"Ảnh trong clipboard: {copied.width} x {copied.height} điểm ảnh."
    pool = [Path(p) for p in copied or [] if Path(p).suffix.lower() in IMAGES]
    path = pool[0] if pool else _one_image()
    image, _ = _read(path)
    return f"\"{path.name}\": {image.width} x {image.height} điểm ảnh, {files.size(path.stat().st_size)}."


def edges(image: Any) -> Tuple[int, int, int, int]:
    """Khung còn lại sau khi bỏ viền cùng màu với góc trên bên trái."""
    from PIL import Image, ImageChops

    flat = image.convert("RGB")
    other = ImageChops.difference(flat, Image.new("RGB", flat.size, flat.getpixel((0, 0)))).convert("L")
    return other.point(lambda v: 255 if v > 18 else 0).getbbox() or (0, 0, *flat.size)


@action("318")
def trim(_m: Match, ctx: Context) -> str:
    path = _one_image()
    image, icc = _read(path)
    box = edges(image)
    if box == (0, 0, *image.size):
        return f"\"{path.name}\" không có viền thừa một màu."
    target = _keep(ctx, "Cắt viền ảnh", image.crop(box), icc, path.with_name(f"{path.stem} đã cắt viền{path.suffix}"))
    return f"Đã cắt viền, ảnh từ {image.width}x{image.height} còn {box[2] - box[0]}x{box[3] - box[1]}: {target}"


def palette(image: Any, count: int = 5) -> List[List[int]]:
    """Các màu chiếm nhiều diện tích nhất, bỏ những màu gần như trùng nhau."""
    small = image.convert("RGB")
    small.thumbnail((200, 200))
    table = small.quantize(24)
    colors = table.getpalette() or []
    out: List[List[int]] = []
    for _, at in sorted(table.getcolors() or [], reverse=True):
        color = colors[at * 3:at * 3 + 3]
        if all(sum(abs(a - b) for a, b in zip(color, seen)) > 48 for seen in out):
            out.append(color)
    return out[:count]


@action("319")
def colors(_m: Match, ctx: Context) -> Reply:
    path = _one_image()
    found = palette(_read(path)[0])
    codes = ["#{:02X}{:02X}{:02X}".format(*c) for c in found]
    ctx.clips.write(", ".join(codes), ctx, "Lấy bảng màu")
    return Reply(f"{len(codes)} màu chính của \"{path.name}\": {', '.join(codes)}. Đã chép vào clipboard.", image=swatch(found, 500))


@action("320")
def solid(m: Match, ctx: Context) -> Reply:
    from PIL import Image

    code = m.args["hex"]
    color = tuple(int(code[i:i + 2], 16) for i in (0, 2, 4))
    image, preview = Image.new("RGB", SIZE, color), io.BytesIO()
    target = _keep(ctx, "Tạo ảnh một màu", image, None, files.home() / f"Nền {code}.png")
    image.resize((320, 180)).save(preview, "JPEG", quality=95)
    return Reply(f"Đã tạo ảnh nền #{code}, cỡ {SIZE[0]}x{SIZE[1]}: {target}", image=base64.b64encode(preview.getvalue()).decode())
