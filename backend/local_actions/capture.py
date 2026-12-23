"""Nhóm 46: chụp, quay màn hình và xử lý ảnh vừa chụp."""
from __future__ import annotations

import atexit
import math
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Any, List, Optional, Tuple

from . import clock, files, lan, windows
from .images import SPOT_NAMES, SPOTS, _keep, _last_shot, _one_image, _read, stamp_on
from .registry import Context, LocalError, action, slow
from .router import Match
from .system import keep_shot
from .video import AAC, EVEN, H264, ffmpeg, find

MAX_RECORD = 2 * 3600
RED = (255, 59, 48)


@action("452")
def shoot_window(_m: Match, ctx: Context) -> str:
    import mss

    window = next((w for w in windows.app_windows() if not w.exe.startswith(windows.OURS)), None)
    if not window:
        raise LocalError("Không có cửa sổ nào đang mở để chụp.")
    windows.focus(window)
    time.sleep(0.35)  # chờ cửa sổ lên trên cùng
    left, top, wide, high = windows.bounds(window)
    with mss.mss() as screen:
        shot = screen.grab({"left": left, "top": top, "width": wide, "height": high})
    return f"Đã chụp cửa sổ \"{window.title[:60]}\", lưu vào {keep_shot(ctx, shot, 'Cửa sổ')}"


# ---------- quay màn hình ----------
class Film:
    """Một lần quay: FFmpeg ghi hình, micro ghi riêng ra tệp .wav rồi ghép vào lúc dừng."""

    def __init__(self, target: Path, mic: bool) -> None:
        self.target, self.box = target, tempfile.TemporaryDirectory()
        self.picture = Path(self.box.name) / "hinh.mkv"  # .mkv vẫn xem được nếu máy tắt đột ngột
        self.voice = windows.Recorder(Path(self.box.name) / "tieng.wav") if mic else None
        self.job = subprocess.Popen(
            [find(), "-hide_banner", "-loglevel", "error", "-y", "-f", "gdigrab", "-framerate", "20", "-i", "desktop", "-t", str(MAX_RECORD),
             "-vf", EVEN, "-c:v", "libx264", "-preset", "veryfast", "-crf", "25", "-pix_fmt", "yuv420p", str(self.picture)],
            stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        try:
            if self.voice:
                self.voice.begin()
            time.sleep(0.6)
            if self.job.poll() is not None:
                raise OSError("Không quay được màn hình: " + (self.job.stderr.read().decode("utf-8", "replace").strip()[-160:] if self.job.stderr else ""))
        except OSError:
            self.quit()
            raise

    def quit(self) -> None:
        if self.job.poll() is None:
            try:
                self.job.communicate(b"q", timeout=20)  # phím q để FFmpeg đóng tệp tử tế
            except (OSError, ValueError, subprocess.TimeoutExpired):
                self.job.kill()

    def finish(self) -> Path:
        self.quit()
        try:
            if not self.picture.is_file():
                raise LocalError("Bản quay bị hỏng nên không lưu được.")
            tail = ["-map", "0:v:0", "-c:v", "copy", "-movflags", "+faststart"]
            if self.voice:
                self.voice.finish()
                ffmpeg(["-i", str(self.picture), "-i", str(self.voice.path), "-map", "1:a:0", *AAC, "-shortest", *tail, str(self.target)])
            else:
                ffmpeg(["-i", str(self.picture), *tail, str(self.target)])
        finally:
            self.box.cleanup()
        return self.target


_film: Optional[Film] = None


@atexit.register
def _leave() -> None:
    if _film:
        _film.quit()


def _roll(mic: bool) -> str:
    global _film
    if _film and _film.job.poll() is None:
        return "Mình đang quay màn hình rồi. Nói \"dừng quay\" để lưu."
    windows.need_windows()
    _film = Film(files.free_name(_folder() / f"Quay màn hình {files.stamp()}.mp4"), mic)
    return f"Đang quay màn hình{' kèm micro' if mic else ', không có tiếng'}. Nói hoặc gõ \"dừng quay\" để lưu, tối đa {clock.spoken_length(MAX_RECORD)}."


def _folder() -> Path:
    path = files.home() / "Quay màn hình"
    path.mkdir(parents=True, exist_ok=True)
    return path


@action("453")
def record(_m: Match, _ctx: Context) -> str:
    return _roll(False)


@action("454")
def record_voice(_m: Match, _ctx: Context) -> str:
    return _roll(True)


@slow("455", "Đang lưu bản quay…")
def stop_record(_m: Match, ctx: Context) -> str:
    global _film
    film, _film = _film, None
    if not film:
        raise LocalError("Mình không quay màn hình lúc nào cả.")
    path = film.finish()
    ctx.on_undo("Quay màn hình", lambda: files.discard(path))
    windows.open_target(str(path.parent))
    return f"Đã lưu bản quay vào {path} ({files.size(path.stat().st_size)}), mình mở sẵn thư mục cho bạn."


# ---------- ảnh vừa chụp ----------
def _shot() -> Tuple[Path, Any, Optional[bytes]]:
    path = _one_image()
    return (path, *_read(path))


@action("456")
def dated(_m: Match, ctx: Context) -> str:
    path, image, icc = _shot()
    words = time.strftime("%d/%m/%Y %H:%M:%S", time.localtime(path.stat().st_mtime))
    target = _keep(ctx, "Đóng dấu ngày giờ", stamp_on(image, words), icc, path.with_name(f"{path.stem} có giờ{path.suffix}"))
    return f"Đã đóng dấu {words} (giờ tạo ảnh) lên góc dưới bên phải, lưu thành {target}"


def mark(image: Any, spot: str, op: str) -> Any:
    """Khoanh tròn một vùng, hoặc vẽ mũi tên từ phía giữa ảnh chỉ vào vùng đó."""
    from PIL import Image, ImageDraw

    sharp = 2  # vẽ gấp đôi rồi thu lại cho nét mịn
    canvas = image.convert("RGBA")
    layer = Image.new("RGBA", (canvas.width * sharp, canvas.height * sharp), (0, 0, 0, 0))
    pen, line = ImageDraw.Draw(layer), max(3, round(min(canvas.size) / 130)) * sharp
    left, top, right, bottom = (value * edge * sharp for value, edge in zip(SPOTS[spot], (canvas.width, canvas.height) * 2))
    middle = (left + right) / 2, (top + bottom) / 2
    if op == "circle":
        half = (right - left) * 0.42, (bottom - top) * 0.42
        pen.ellipse((middle[0] - half[0], middle[1] - half[1], middle[0] + half[0], middle[1] + half[1]), outline=(*RED, 255), width=line)
    else:
        away = layer.width / 2 - middle[0], layer.height / 2 - middle[1]
        far = math.hypot(*away)
        way = (away[0] / far, away[1] / far) if far > line else (0.7071, 0.7071)
        long, head = min(layer.size) * 0.3, line * 5
        neck = middle[0] + way[0] * head * 0.8, middle[1] + way[1] * head * 0.8
        pen.line((middle[0] + way[0] * long, middle[1] + way[1] * long, *neck), fill=(*RED, 255), width=line)
        pen.polygon([middle, *((middle[0] + way[0] * head + side * way[1] * head * 0.55, middle[1] + way[1] * head - side * way[0] * head * 0.55) for side in (1, -1))],
                    fill=(*RED, 255))
    out = Image.alpha_composite(canvas, layer.resize(canvas.size, Image.Resampling.LANCZOS))
    return out if "A" in image.getbands() else out.convert("RGB")


@action("457")
def point_out(m: Match, ctx: Context) -> str:
    path, image, icc = _shot()
    spot = m.args["spot"]
    target = _keep(ctx, "Vẽ lên ảnh chụp", mark(image, spot, m.op), icc, path.with_name(f"{path.stem} đánh dấu{path.suffix}"))
    return f"Đã {'khoanh tròn' if m.op == 'circle' else 'vẽ mũi tên vào'} {SPOT_NAMES[spot]} của \"{path.name}\", lưu thành {target}"


@slow("458", "Đang đọc chữ trong ảnh…")
def read_text(_m: Match, ctx: Context) -> str:
    path = _one_image()
    lines = [" ".join(word["t"] for word in line) for line in windows.read_picture(path)]
    if not lines:
        return f"Không thấy chữ nào trong \"{path.name}\"."
    ctx.clips.write("\n".join(lines), ctx, "Lấy chữ trong ảnh")
    said = "\n".join(lines[:12])
    return f"Đã chép {len(lines)} dòng chữ từ \"{path.name}\":\n{said}" + ("\n…" if len(lines) > 12 else "") + "\nChữ sai dấu thì bạn cài thêm tiếng Việt trong Cài đặt Windows, mục Ngôn ngữ."


@action("459")
def send_shot(_m: Match, ctx: Context) -> str:
    phones = lan._need_phones(ctx)
    path = _last_shot()
    if not path:
        raise LocalError("Chưa có ảnh chụp màn hình nào. Bạn nói \"chụp màn hình\" trước nhé.")
    return send_files(ctx, [path], phones)


def send_files(ctx: Context, paths: List[Path], phones: List[Any]) -> str:
    """Gửi ảnh, video sang các điện thoại đang nối."""
    reached, refused = [], {}
    for phone in phones:
        done = ctx.wait(ctx.bridge().files.send_paths([str(p) for p in paths], phone))
        refused.update({item["name"]: item["reason"] for item in done["rejected"]})
        if done["sent"]:
            reached.append((phone.device_name, len(done["sent"])))
    why = "; ".join(f"{name}: {reason.lower()}" for name, reason in refused.items())
    if not reached:
        raise LocalError(f"Chưa gửi được. {why}." if why else "Chưa gửi được, điện thoại vừa mất kết nối.")
    names = ", ".join(name for name, _ in reached)
    return f"Đang gửi {reached[0][1]} tệp sang {names}." + (f" Bỏ qua {why}." if why else "")


@action("460")
def shot_format(m: Match, ctx: Context) -> str:
    from .admin import _setting

    kind = m.args["q"]
    _setting(ctx, "Đổi định dạng ảnh chụp", "shot_format", kind)
    return "Từ giờ ảnh chụp màn hình lưu thành " + ("PNG, nét nhất." if kind == "png" else "JPG, nhẹ hơn để gửi đi.")
