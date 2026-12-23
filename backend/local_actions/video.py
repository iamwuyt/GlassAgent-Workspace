"""Nhóm 12: video và âm thanh bằng FFmpeg có sẵn trên máy. Luôn làm ra tệp mới, tệp gốc giữ nguyên."""
from __future__ import annotations

import base64
import io
import os
import re
import shutil
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Any, List, NamedTuple, Optional

from . import calc, clock, files
from .registry import Context, LocalError, Reply, slow, stopped
from .router import Match

VIDEOS = (".mp4", ".mov", ".mkv", ".webm", ".avi", ".m4v", ".wmv", ".flv")
SOUNDS = (".mp3", ".wav", ".m4a", ".flac", ".ogg", ".aac", ".opus", ".wma")
MISSING = ("Máy chưa cài FFmpeg nên mình chưa làm được việc này. Bạn mở PowerShell, chạy lệnh \"winget install Gyan.FFmpeg\", "
           "chờ cài xong rồi mở lại GlassAgent nhé.")
LIMIT = 3 * 3600
H264 = ["-c:v", "libx264", "-preset", "fast", "-pix_fmt", "yuv420p"]
AAC = ["-c:a", "aac", "-b:a", "160k"]
EVEN = "scale=trunc(iw/2)*2:trunc(ih/2)*2"  # H.264 không nhận cạnh lẻ


def find() -> str:
    """Đường dẫn FFmpeg. LocalError kèm cách cài nếu máy chưa có."""
    places = [shutil.which("ffmpeg")]
    local = os.environ.get("LOCALAPPDATA")
    if local:  # winget vừa cài xong mà app chưa mở lại thì PATH chưa có
        places.append(os.path.join(local, "Microsoft", "WinGet", "Links", "ffmpeg.exe"))
        places += map(str, Path(local, "Microsoft", "WinGet", "Packages").glob("Gyan.FFmpeg*/*/bin/ffmpeg.exe"))
    places += [os.path.join(os.environ.get(root) or "", tail) for root, tail in (
        ("ProgramFiles", r"ffmpeg\bin\ffmpeg.exe"), ("SystemDrive", r"\ffmpeg\bin\ffmpeg.exe"), ("ProgramData", r"chocolatey\bin\ffmpeg.exe"),
        ("USERPROFILE", r"scoop\shims\ffmpeg.exe")) if os.environ.get(root)]
    found = next((p for p in places if p and os.path.isfile(p)), None)
    if not found:
        raise LocalError(MISSING)
    return found


def ffmpeg(args: List[str]) -> str:
    """Chạy FFmpeg, trả về những gì nó in ra. Người dùng bấm Dừng thì tắt nó."""
    with tempfile.TemporaryFile() as log:
        job = subprocess.Popen([find(), "-hide_banner", "-nostdin", "-nostats", "-y", *args], stdin=subprocess.DEVNULL, stdout=log, stderr=log,
                               creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        until = time.monotonic() + LIMIT
        while True:
            try:
                job.wait(0.3)
                break
            except subprocess.TimeoutExpired:
                if stopped() or time.monotonic() > until:
                    job.kill()
                    job.wait()
                    raise LocalError("Đã dừng, mình đã xóa tệp đang làm dở." if stopped() else "Việc này chạy quá lâu nên mình đã dừng lại.") from None
        log.seek(0)
        said = log.read().decode("utf-8", "replace")
    if job.returncode:
        last = [line.strip() for line in said.splitlines() if line.strip()][-1:]
        raise LocalError(f"FFmpeg không làm được: {last[0][:200] if last else 'không rõ lý do'}")
    return said


class Clip(NamedTuple):
    path: Path
    seconds: float
    video: str  # tên bộ mã hóa, rỗng nếu không có hình
    audio: str
    width: int
    height: int
    shape: str  # mô tả luồng hình và tiếng, hai tệp giống nhau thì nối thẳng được


def look(path: Path) -> Clip:
    try:
        said = ffmpeg(["-i", str(path), "-t", "0", "-map", "0:v:0?", "-map", "0:a:0?", "-c", "copy", "-f", "null", "-"])
    except LocalError as exc:
        if str(exc).startswith("FFmpeg"):
            raise LocalError(f"\"{path.name}\" bị hỏng hoặc không phải tệp hình, tiếng.") from exc
        raise
    said = said.split("Output #0")[0]
    length = re.search(r"Duration: (\d+):(\d+):([\d.]+)", said)
    picture = next((line for line in said.splitlines() if " Video: " in line and "attached pic" not in line), "")
    sound = next((line for line in said.splitlines() if " Audio: " in line), "")
    size = re.search(r"[ ,](\d{2,5})x(\d{2,5})\b", picture)
    wide, high = (int(size[1]), int(size[2])) if size else (0, 0)
    if re.search(r"rotation of -?90\.", said):
        wide, high = high, wide

    def codec(line: str, kind: str) -> str:
        found = re.search(kind + r": (\w+)", line)
        return found[1] if found else ""
    rate = re.search(r"([\d.]+) fps", picture)
    shape = f"{codec(picture, 'Video')} {wide}x{high} {rate[1] if rate else ''} {re.sub(r', [0-9]+ kb/s.*', '', sound.partition(' Audio: ')[2])}"
    return Clip(path, sum(float(v) * k for v, k in zip(length.groups(), (3600, 60, 1))) if length else 0.0,
                codec(picture, "Video"), codec(sound, "Audio"), wide, high, shape)


def _one() -> Clip:
    find()  # báo thiếu FFmpeg trước khi bắt người dùng chọn tệp
    clip = look(files.pick_one(VIDEOS, "tệp video"))
    if not clip.video:
        raise LocalError(f"\"{clip.path.name}\" không có hình.")
    return clip


def _make(ctx: Context, label: str, target: Path, args: List[str]) -> Path:
    """Chạy FFmpeg ra `target`. Hỏng giữa chừng thì không để lại tệp dở."""
    target = files.free_name(target)
    try:
        ffmpeg([*args, str(target)])
        if not target.is_file() or not target.stat().st_size:
            raise LocalError("FFmpeg không tạo được tệp nào.")
    except BaseException:
        files.discard(target)
        raise
    ctx.on_undo(label, lambda: files.discard(target))
    return target


def _named(clip: Clip, tail: str, suffix: Optional[str] = None) -> Path:
    return clip.path.with_name(f"{clip.path.stem} {tail}{suffix or clip.path.suffix}")


def _at(seconds: float) -> str:
    minutes, rest = divmod(seconds, 60)
    return f"{int(minutes)}:{rest:04.1f}".replace(".0", "") if rest % 1 else f"{int(minutes)}:{int(rest):02d}"


@slow("111", "Đang cắt video…")
def cut(m: Match, ctx: Context) -> str:
    clip, start, end = _one(), float(m.args["cut"]), float(m.args["end"])
    if clip.seconds and start >= clip.seconds:
        raise LocalError(f"Video chỉ dài {_at(clip.seconds)}.")
    end = min(end, clip.seconds) if clip.seconds else end
    if end <= start:
        raise LocalError("Mốc cuối phải đứng sau mốc đầu.")
    name = f"{_at(start)}-{_at(end)}".replace(":", ".")
    target = _make(ctx, "Cắt video", _named(clip, name), [
        "-ss", str(start), "-to", str(end), "-i", str(clip.path), "-map", "0:v:0", "-map", "0:a?", "-c", "copy", "-avoid_negative_ts", "make_zero"])
    near = " Vì giữ nguyên nét nên điểm đầu có thể sớm hơn một, hai giây." if start else ""
    return f"Đã cắt đoạn {_at(start)} đến {_at(end)}, lưu thành {target}.{near}"


@slow("112", "Đang tách âm thanh…")
def to_mp3(_m: Match, ctx: Context) -> str:
    clip = _one()
    if not clip.audio:
        raise LocalError(f"\"{clip.path.name}\" không có tiếng.")
    target = _make(ctx, "Tách âm thanh", clip.path.with_suffix(".mp3"), ["-i", str(clip.path), "-vn", "-map", "0:a:0", "-acodec", "libmp3lame", "-q:a", "2"])
    return f"Đã tách âm thanh thành {target} ({files.size(target.stat().st_size)})."


@slow("113", "Đang nén video, tệp dài có thể mất vài phút…")
def shrink(_m: Match, ctx: Context) -> str:
    clip = _one()
    target = _make(ctx, "Nén video", _named(clip, "nén", ".mp4"), [
        "-i", str(clip.path), "-map", "0:v:0", "-map", "0:a:0?", "-vf", EVEN, *H264, "-crf", "24", "-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart"])
    old, new = clip.path.stat().st_size, target.stat().st_size
    if new >= old * 0.97:
        ctx.undos.pop()
        files.discard(target)
        return f"\"{clip.path.name}\" ({files.size(old)}) đã gọn sẵn, nén thêm cũng không nhẹ hơn nên mình không tạo tệp mới."
    return f"Đã nén từ {files.size(old)} còn {files.size(new)}, lưu thành {target}"


@slow("114", "Đang đổi sang khung dọc…")
def upright(_m: Match, ctx: Context) -> str:
    clip = _one()
    if clip.width * 16 <= clip.height * 9:
        return f"\"{clip.path.name}\" đã là khung dọc rồi."
    target = _make(ctx, "Đổi khung dọc", _named(clip, "dọc", ".mp4"), [
        "-i", str(clip.path), "-map", "0:v:0", "-map", "0:a:0?", "-vf", f"crop=ih*9/16:ih,{EVEN}", *H264, "-crf", "20", *AAC, "-movflags", "+faststart"])
    return f"Đã cắt khung dọc 9:16 lấy phần giữa, lưu thành {target}"


@slow("115", "Đang đổi tốc độ video…")
def speed(m: Match, ctx: Context) -> str:
    rate = float(m.args["n"])
    if not 0.25 <= rate <= 4:
        raise LocalError("Mình đổi được từ 0,25 đến 4 lần.")
    clip = _one()
    if rate == 1:
        return "Tốc độ 1 lần là tốc độ gốc nên không cần đổi."
    steps, left = [], rate  # atempo chỉ nhận từ 0,5 đến 2 mỗi lần
    while not 0.5 <= left <= 2:
        steps.append(2.0 if left > 2 else 0.5)
        left /= steps[-1]
    tempo = ",".join(f"atempo={s:g}" for s in [*steps, left])
    target = _make(ctx, "Đổi tốc độ video", _named(clip, f"{rate:g}x", ".mp4"), [
        "-i", str(clip.path), "-map", "0:v:0", "-map", "0:a:0?", "-vf", f"setpts=PTS/{rate:g},{EVEN}", *(["-af", tempo] if clip.audio else []),
        *H264, "-crf", "20", *AAC, "-movflags", "+faststart"])
    return f"Đã đổi video sang {calc.pretty(rate)} lần tốc độ, tiếng vẫn khớp, lưu thành {target}"


@slow("116", "Đang bỏ tiếng của video…")
def silence(_m: Match, ctx: Context) -> str:
    clip = _one()
    if not clip.audio:
        return f"\"{clip.path.name}\" vốn không có tiếng."
    target = _make(ctx, "Bỏ tiếng video", _named(clip, "không tiếng"), ["-i", str(clip.path), "-map", "0:v:0", "-an", "-c:v", "copy"])
    return f"Đã bỏ tiếng, hình giữ nguyên nét, lưu thành {target}"


@slow("117", "Đang lấy ảnh từ video…")
def cover(m: Match, ctx: Context) -> Reply:
    from PIL import Image

    clip, at = _one(), float(m.args["cut"])
    if clip.seconds and at >= clip.seconds:
        if at > 1:
            raise LocalError(f"Video chỉ dài {_at(clip.seconds)}.")
        at = 0  # video ngắn hơn một giây
    target = _make(ctx, "Lấy ảnh bìa", _named(clip, _at(at).replace(":", "."), ".jpg"), ["-ss", str(at), "-i", str(clip.path), "-frames:v", "1", "-q:v", "2"])
    preview = io.BytesIO()
    with Image.open(target) as image:
        image.thumbnail((900, 900))
        image.convert("RGB").save(preview, "JPEG", quality=80)
    return Reply(f"Đã lấy khung hình ở {_at(at)}, lưu thành {target}", image=base64.b64encode(preview.getvalue()).decode())


@slow("118", "Đang nối các đoạn video…")
def join(_m: Match, ctx: Context) -> str:
    find()
    found = files.pick(VIDEOS, "tệp video")
    if not 2 <= len(found) <= 20:
        raise LocalError(f"Bạn chọn từ 2 đến 20 đoạn video để nối nhé, đang có {len(found)}.")
    clips = [look(path) for path in found]
    blind = next((c for c in clips if not c.video), None)
    if blind:
        raise LocalError(f"\"{blind.path.name}\" không có hình.")
    target = found[0].with_name(f"Video nối {files.stamp()}.mp4")
    order = " theo thứ tự tên"
    if len({c.shape for c in clips}) == 1 and clips[0].video in ("h264", "hevc"):
        with tempfile.TemporaryDirectory() as folder:
            listing = Path(folder) / "list.txt"
            listing.write_text("".join("file '" + str(p).replace("'", r"'\''") + "'\n" for p in found), encoding="utf-8")
            try:
                made = _make(ctx, "Nối video", target, ["-f", "concat", "-safe", "0", "-i", str(listing), "-c", "copy", "-movflags", "+faststart"])
                return f"Đã nối {len(clips)} đoạn{order}, hình giữ nguyên nét, lưu thành {made}"
            except LocalError:
                if stopped():
                    raise
    first = clips[0]
    wide, high = first.width // 2 * 2, first.height // 2 * 2
    inputs: List[str] = []
    chain, pads = [], ""
    for i, clip in enumerate(clips):
        inputs += ["-i", str(clip.path)]
        chain.append(f"[{i}:v:0]scale={wide}:{high}:force_original_aspect_ratio=decrease,pad={wide}:{high}:(ow-iw)/2:(oh-ih)/2,setsar=1,fps=30,format=yuv420p[v{i}]")
        source = f"[{i}:a:0]" if clip.audio else f"anullsrc=r=48000:cl=stereo,atrim=duration={max(clip.seconds, 0.1):.3f},"
        chain.append(f"{source}aresample=48000,aformat=channel_layouts=stereo[a{i}]")
        pads += f"[v{i}][a{i}]"
    chain.append(f"{pads}concat=n={len(clips)}:v=1:a=1[v][a]")
    made = _make(ctx, "Nối video", target, [*inputs, "-filter_complex", ";".join(chain), "-map", "[v]", "-map", "[a]", *H264, "-crf", "20", *AAC, "-movflags", "+faststart"])
    return f"Đã nối {len(clips)} đoạn{order} về cùng khung {wide}x{high}, lưu thành {made}"


@slow("119", "Đang làm đều âm lượng…")
def even_out(_m: Match, ctx: Context) -> str:
    find()
    path = files.pick_one((*SOUNDS, *VIDEOS), "tệp âm thanh hoặc video")
    clip = look(path)
    if not clip.audio:
        raise LocalError(f"\"{path.name}\" không có tiếng.")
    codecs: Any = {".mp3": ["-c:a", "libmp3lame", "-q:a", "2"], ".wav": ["-c:a", "pcm_s16le"], ".flac": ["-c:a", "flac"], ".webm": ["-c:a", "libopus", "-b:a", "128k"]}
    suffix = path.suffix.lower()
    if clip.video:
        kept, out = ["-map", "0:v:0", "-c:v", "copy"], codecs.get(suffix, AAC)
    else:
        kept, out = ["-vn"], codecs.get(suffix, AAC)
        suffix = suffix if suffix in codecs else ".m4a"
    target = _make(ctx, "Làm đều âm lượng", _named(clip, "đều tiếng", suffix), [
        "-i", str(path), *kept, "-map", "0:a:0", "-af", "loudnorm=I=-16:TP=-1.5:LRA=11", "-ar", "48000", *out])
    return f"Đã đưa âm lượng về mức chuẩn -16 LUFS, lưu thành {target}"


@slow("120", "Đang đổi sang MP4…")
def to_mp4(_m: Match, ctx: Context) -> str:
    clip = _one()
    if clip.path.suffix.lower() == ".mp4" and clip.video == "h264":
        return f"\"{clip.path.name}\" đã là MP4 chuẩn rồi."
    base = ["-i", str(clip.path), "-map", "0:v:0", "-map", "0:a:0?", "-movflags", "+faststart"]
    target = clip.path.with_suffix(".mp4")
    if clip.video == "h264" and clip.audio in ("", "aac", "mp3"):
        made = _make(ctx, "Đổi sang MP4", target, [*base, "-c", "copy"])
        return f"Đã đổi sang MP4, hình giữ nguyên nét: {made}"
    made = _make(ctx, "Đổi sang MP4", target, [*base, "-vf", EVEN, *H264, "-crf", "20", *AAC])
    return f"Đã đổi sang MP4 dài {clock.spoken_length(max(1, round(clip.seconds)))}: {made}"
