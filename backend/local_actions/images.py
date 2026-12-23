"""Nhóm 13: sửa ảnh hàng loạt và lấy màu. Luôn làm ra ảnh mới, ảnh gốc giữ nguyên."""
from __future__ import annotations

import base64
import io
import time
from pathlib import Path
from typing import Any, List, Optional, Tuple

from . import files, windows
from .media import IMAGES, _convert, _images, _save, _unread
from .registry import Context, LocalError, Reply, action, slow
from .router import Match

MAX_INLINE = 512 * 1024
ICONS = (64, 128, 256, 512)
GRID_EDGE, GRID_GAP = 1200, 16
AIM_SEC = 3
# Vùng che theo phần của ảnh: trái, trên, phải, dưới.
SPOTS = {
    "tl": (0, 0, .5, .34), "tr": (.5, 0, 1, .34), "bl": (0, .66, .5, 1), "br": (.5, .66, 1, 1),
    "top": (0, 0, 1, .5), "bottom": (0, .5, 1, 1), "left": (0, 0, .5, 1), "right": (.5, 0, 1, 1), "mid": (.2, .25, .8, .75),
}
SPOT_NAMES = {
    "tl": "góc trên bên trái", "tr": "góc trên bên phải", "bl": "góc dưới bên trái", "br": "góc dưới bên phải",
    "top": "nửa trên", "bottom": "nửa dưới", "left": "nửa trái", "right": "nửa phải", "mid": "phần giữa",
}


def _batch(ctx: Context, label: str, where: str, done: str, change: Any, quality: int = 92) -> str:
    folder, found = _images()
    target, count, missed = _convert(ctx, label, folder, found, where, change, quality=quality)
    return f"{done.format(count=count)}, để ở {target}. Ảnh gốc giữ nguyên.{_unread(missed)}"


@action("121")
def no_traces(_m: Match, ctx: Context) -> str:
    def bare(image: Any) -> Any:
        image = image.copy()
        image.info = {k: v for k, v in image.info.items() if k == "transparency"}
        return image
    return _batch(ctx, "Xóa thông tin ẩn", "Ảnh sạch thông tin", "Đã xóa vị trí, tên máy và mọi thông tin ẩn trong {count} ảnh", bare, quality=95)


@action("122")
def turn(m: Match, ctx: Context) -> str:
    from PIL import Image

    how, said = {
        "90": (Image.Transpose.ROTATE_270, "xoay 90° sang phải"), "270": (Image.Transpose.ROTATE_90, "xoay 90° sang trái"),
        "180": (Image.Transpose.ROTATE_180, "xoay 180°"), "flip": (Image.Transpose.FLIP_LEFT_RIGHT, "lật gương"), "upside": (Image.Transpose.FLIP_TOP_BOTTOM, "lật dọc"),
    }[m.op]
    return _batch(ctx, "Xoay hoặc lật ảnh", f"Ảnh {said}", f"Đã {said} {{count}} ảnh", lambda image: image.transpose(how))


def _font(size: int) -> Any:
    from PIL import ImageFont

    for name in ("segoeuib.ttf", "segoeui.ttf", "arial.ttf", "DejaVuSans-Bold.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default(size)


def stamp_on(image: Any, words: str) -> Any:
    from PIL import Image, ImageDraw

    canvas = image.convert("RGBA")
    layer = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    pen, size = ImageDraw.Draw(layer), max(12, min(canvas.size) // 22)
    font = _font(size)
    width = pen.textlength(words, font=font)
    if width > canvas.width * 0.9:
        size = max(8, int(size * canvas.width * 0.9 / width))
        font = _font(size)
    at, edge = (canvas.width - size * 0.8, canvas.height - size * 0.8), max(1, size // 14)
    pen.text(at, words, font=font, anchor="rs", fill=(255, 255, 255, 215), stroke_width=edge, stroke_fill=(0, 0, 0, 120))
    out = Image.alpha_composite(canvas, layer)
    return out if image.mode in ("RGBA", "LA", "PA") or "transparency" in image.info else out.convert("RGB")


@action("123")
def watermark(m: Match, ctx: Context) -> str:
    words = m.args.get("text", "")[:80] or str(ctx.store.config["settings"].get("stamp_text") or "")
    if not words:
        raise LocalError("Bạn nói rõ chữ cần đóng dấu, ví dụ: \"đóng dấu © Tiệm Lan lên ảnh\". Lần sau mình sẽ nhớ chữ này.")
    done = _batch(ctx, "Đóng dấu ảnh", "Ảnh đóng dấu", f"Đã đóng dấu \"{words}\" lên {{count}} ảnh", lambda image: stamp_on(image, words))
    ctx.store.update_settings({"stamp_text": words})
    return done


def middle(image: Any, wide: int, high: int) -> Any:
    """Cắt phần giữa lớn nhất có tỷ lệ wide:high."""
    width = min(image.width, image.height * wide // high)
    height = min(image.height, image.width * high // wide)
    left, top = (image.width - width) // 2, (image.height - height) // 2
    return image.crop((left, top, left + max(1, width), top + max(1, height)))


@action("124")
def crop(m: Match, ctx: Context) -> str:
    wide, high = map(int, m.op.split(":"))
    return _batch(ctx, "Cắt ảnh", f"Ảnh {wide}x{high}", f"Đã cắt {{count}} ảnh theo tỷ lệ {m.op}, lấy phần giữa", lambda image: middle(image, wide, high))


@slow("125", f"Bạn đưa chuột tới chỗ cần lấy màu, {AIM_SEC} giây nữa mình lấy mã…")
def eyedropper(_m: Match, ctx: Context) -> Reply:
    from PIL import Image

    time.sleep(AIM_SEC)
    color = windows.cursor_color()
    code = "#{:02X}{:02X}{:02X}".format(*color)
    ctx.clips.write(code, ctx, "Lấy mã màu")
    swatch = io.BytesIO()
    Image.new("RGB", (240, 120), color).save(swatch, "JPEG", quality=95)
    return Reply(f"Màu ở con trỏ là {code}, đã chép vào clipboard.", image=base64.b64encode(swatch.getvalue()).decode())


def gray(image: Any) -> Any:
    from PIL import Image

    if image.mode in ("RGBA", "LA", "PA") or "transparency" in image.info:
        image = image.convert("RGBA")
        light = image.convert("L")
        return Image.merge("RGBA", (light, light, light, image.getchannel("A")))
    return image.convert("L").convert("RGB")


@action("126")
def grayscale(_m: Match, ctx: Context) -> str:
    return _batch(ctx, "Đổi ảnh đen trắng", "Ảnh đen trắng", "Đã đổi {count} ảnh sang đen trắng", gray)


def hide(image: Any, spot: str) -> Any:
    """Che một vùng. Thu vùng đó về vài ô màu trước khi làm mờ nên không dựng lại được chữ bên dưới."""
    from PIL import Image, ImageFilter

    left, top, right, bottom = SPOTS[spot]
    box = (int(image.width * left), int(image.height * top), max(1, round(image.width * right)), max(1, round(image.height * bottom)))
    part = image.crop(box).convert("RGBA" if "A" in image.getbands() else "RGB")
    cell = max(24, max(image.size) // 24)
    small = part.resize((max(1, part.width // cell), max(1, part.height // cell)), Image.Resampling.BOX)
    blur = small.resize(part.size, Image.Resampling.BICUBIC).filter(ImageFilter.GaussianBlur(cell / 3))
    out = image.convert(part.mode)
    out.paste(blur, box[:2])
    return out


def _last_shot() -> Optional[Path]:
    folders = [windows.folder("pictures") / name for name in ("GlassAgent", "Screenshots")]
    shots = [p for folder in folders if folder.is_dir() for p in files._files(folder) if p.suffix.lower() in IMAGES]
    return max(shots, key=lambda p: p.stat().st_mtime, default=None)


def _one_image() -> Path:
    """Ảnh đang chọn trong File Explorer, không có thì ảnh chụp màn hình mới nhất."""
    try:
        chosen = [p for p in files.explorer()[1] if p.is_file() and p.suffix.lower() in IMAGES]
    except LocalError:
        chosen = []
    if len(chosen) > 1:
        raise LocalError("Việc này mình làm từng ảnh một, bạn chọn một ảnh thôi nhé.")
    path = chosen[0] if chosen else _last_shot()
    if not path:
        raise LocalError("Bạn chọn ảnh trong File Explorer trước, hoặc chụp màn hình rồi ra lệnh lại nhé.")
    return path


def _read(path: Path) -> Tuple[Any, Optional[bytes]]:
    from PIL import Image, ImageOps

    try:
        with Image.open(path) as image:
            return ImageOps.exif_transpose(image), image.info.get("icc_profile")
    except (OSError, ValueError, Image.DecompressionBombError) as exc:
        raise LocalError(f"\"{path.name}\" bị hỏng nên mình không mở được.") from exc


def _keep(ctx: Context, label: str, image: Any, icc: Optional[bytes], target: Path) -> Path:
    target = files.free_name(target)
    _save(image, target, icc, 92)
    ctx.on_undo(label, lambda: files.discard(target))
    return target


@action("127")
def blur(m: Match, ctx: Context) -> str:
    spot = m.args.get("spot")
    if not spot:
        raise LocalError("Bạn nói rõ chỗ cần che, ví dụ: \"làm mờ góc trên bên phải ảnh\" hoặc \"làm mờ phần dưới ảnh\".")
    path = _one_image()
    image, icc = _read(path)
    target = _keep(ctx, "Làm mờ ảnh", hide(image, spot), icc, path.with_name(f"{path.stem} đã che{path.suffix}"))
    return f"Đã che {SPOT_NAMES[spot]} của \"{path.name}\", lưu thành {target}. Bạn xem lại đã che hết chưa rồi hãy gửi nhé."


@action("128")
def icons(_m: Match, ctx: Context) -> str:
    from PIL import Image

    path = _one_image()
    image = _read(path)[0].convert("RGBA")
    edge = max(image.size)
    square = Image.new("RGBA", (edge, edge), (0, 0, 0, 0))
    square.paste(image, ((edge - image.width) // 2, (edge - image.height) // 2))
    folder = files.free_name(path.with_name(f"{path.stem} icon"))
    folder.mkdir()
    made = [folder / f"icon-{size}.png" for size in ICONS] + [folder / "icon.ico"]

    def back() -> None:
        files.discard(*made)
        files._back([], [folder])
    try:
        for size, target in zip(ICONS, made):
            square.resize((size, size), Image.Resampling.LANCZOS).save(target)
        square.resize((256, 256), Image.Resampling.LANCZOS).save(made[-1], sizes=[(s, s) for s in (16, 32, 48, 64, 128, 256)])
    except BaseException:
        back()
        raise
    ctx.on_undo("Xuất bộ icon", back)
    small = " Ảnh gốc nhỏ hơn 512px nên cỡ lớn có thể hơi mờ." if edge < 512 else ""
    return f"Đã xuất icon cỡ {', '.join(map(str, ICONS))}px và một tệp .ico, để ở {folder}.{small}"


@action("129")
def grid(_m: Match, ctx: Context) -> str:
    from PIL import Image, ImageOps

    folder, found = _images()
    if len(found) != 4:
        raise LocalError(f"Bạn chọn đúng 4 ảnh để ghép lưới 2x2 nhé, đang có {len(found)}.")
    pictures: List[Any] = [_read(path)[0].convert("RGB") for path in sorted(found, key=files.natural)]
    shape = pictures[0].width / pictures[0].height
    wide, high = (GRID_EDGE, round(GRID_EDGE / shape)) if shape >= 1 else (round(GRID_EDGE * shape), GRID_EDGE)
    sheet = Image.new("RGB", (wide * 2 + GRID_GAP * 3, high * 2 + GRID_GAP * 3), "white")
    for i, picture in enumerate(pictures):
        sheet.paste(ImageOps.fit(picture, (max(1, wide), max(1, high))), (GRID_GAP + i % 2 * (wide + GRID_GAP), GRID_GAP + i // 2 * (high + GRID_GAP)))
    target = _keep(ctx, "Ghép ảnh lưới", sheet, None, folder / f"Ảnh lưới {files.stamp()}.jpg")
    return f"Đã ghép 4 ảnh thành lưới 2x2: {target}"


@action("130")
def inline(_m: Match, ctx: Context) -> str:
    path = _one_image()
    weight = path.stat().st_size
    if weight > MAX_INLINE:
        raise LocalError(f"Ảnh nặng {files.size(weight)}. Cách này chỉ hợp với ảnh dưới {files.size(MAX_INLINE)}, bạn thu nhỏ ảnh trước nhé.")
    kind = {".jpg": "jpeg"}.get(path.suffix.lower(), path.suffix.lower()[1:])
    code = f"data:image/{kind};base64,{base64.b64encode(path.read_bytes()).decode()}"
    ctx.clips.write(code, ctx, "Đổi ảnh sang Base64")
    return f"Đã chép chuỗi Base64 của \"{path.name}\" vào clipboard ({len(code)} ký tự)."
