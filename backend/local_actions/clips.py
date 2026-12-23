"""Nhóm 30 và 31: đổi, ghép và cắt ghi âm, video bằng FFmpeg. Phần chạy FFmpeg nằm ở video.py."""
from __future__ import annotations

import math
import tempfile
from pathlib import Path
from typing import List

from . import calc, clock, files
from .media import IMAGES
from .registry import Context, LocalError, slow, stopped
from .router import Match
from .video import AAC, EVEN, H264, SOUNDS, VIDEOS, _at, _make, _named, _one, ffmpeg, find, look

FAST = ["-movflags", "+faststart"]
MAX_REVERSE = 180
GIF_SEC = 5
SUBTITLES = (".srt", ".ass", ".vtt")


def _sound() -> Path:
    find()
    return files.pick_one(SOUNDS, "tệp ghi âm")


@slow("298", "Đang đổi sang MP3…")
def to_mp3(_m: Match, ctx: Context) -> str:
    find()
    found = [p for p in files.pick(SOUNDS, "tệp ghi âm") if p.suffix.lower() != ".mp3"]
    if not found:
        return "Các tệp này đã là MP3 rồi."
    made: List[Path] = []
    try:
        for path in found[:50]:
            made.append(_make(ctx, "Đổi sang MP3", path.with_suffix(".mp3"), ["-i", str(path), "-vn", "-map", "0:a:0", "-c:a", "libmp3lame", "-q:a", "3"]))
    finally:  # nhiều tệp gộp thành một lần hoàn tác
        if made:
            del ctx.undos[-len(made):]
            ctx.on_undo("Đổi sang MP3", lambda: files.discard(*made))
    old, new = sum(p.stat().st_size for p in found[:50]), sum(p.stat().st_size for p in made)
    return f"Đã đổi {len(made)} tệp sang MP3, từ {files.size(old)} còn {files.size(new)}: {made[0]}"


@slow("299", "Đang cắt khoảng lặng…")
def trim_silence(_m: Match, ctx: Context) -> str:
    path = _sound()
    before = look(path).seconds
    edge = "silenceremove=start_periods=1:start_threshold=-45dB:start_silence=0.25"
    suffix = path.suffix.lower() if path.suffix.lower() in (".mp3", ".wav", ".flac") else ".m4a"
    out = {".mp3": ["-c:a", "libmp3lame", "-q:a", "2"], ".wav": ["-c:a", "pcm_s16le"], ".flac": ["-c:a", "flac"]}.get(suffix, AAC)
    target = _make(ctx, "Cắt khoảng lặng", path.with_name(f"{path.stem} gọn{suffix}"), ["-i", str(path), "-vn", "-af", f"{edge},areverse,{edge},areverse", *out])
    after = look(target).seconds
    if before - after < 0.3:
        ctx.undos.pop()
        files.discard(target)
        return f"\"{path.name}\" không có khoảng lặng đáng kể ở đầu và cuối."
    return f"Đã bỏ {calc.pretty(round(before - after, 1))} giây lặng ở hai đầu, còn {_at(round(after))}, lưu thành {target}"


@slow("301", "Đang dựng video từ ảnh và nhạc…")
def from_picture(_m: Match, ctx: Context) -> str:
    find()
    chosen = files.explorer()[1]
    pictures, sounds = ([p for p in chosen if p.suffix.lower() in kinds] for kinds in (IMAGES, SOUNDS))
    if len(pictures) != 1 or len(sounds) != 1:
        raise LocalError("Bạn giữ Ctrl rồi chọn đúng một ảnh và một tệp nhạc trong File Explorer, sau đó ra lệnh lại nhé.")
    length = look(sounds[0]).seconds
    target = _make(ctx, "Tạo video từ ảnh", sounds[0].with_name(f"{sounds[0].stem} video.mp4"), [
        "-loop", "1", "-framerate", "10", "-i", str(pictures[0]), "-i", str(sounds[0]), "-map", "0:v:0", "-map", "1:a:0", "-t", f"{length:.3f}",
        "-vf", f"scale='min(1920,iw)':'min(1920,ih)':force_original_aspect_ratio=decrease,{EVEN}", *H264, "-tune", "stillimage", "-crf", "20", *AAC, *FAST])
    return f"Đã dựng video dài {_at(round(length))} từ \"{pictures[0].name}\" và \"{sounds[0].name}\": {target}"


@slow("302", "Đang chèn logo vào video…")
def logo(_m: Match, ctx: Context) -> str:
    find()
    folder, chosen = files.explorer()
    pictures, videos = ([p for p in chosen if p.suffix.lower() in kinds] for kinds in (IMAGES, VIDEOS))
    if len(pictures) != 1 or not 1 <= len(videos) <= 20:
        raise LocalError("Bạn giữ Ctrl rồi chọn một ảnh logo và các video cần chèn trong File Explorer, sau đó ra lệnh lại nhé.")
    target, made = files.free_name(folder / "Video có logo"), []
    target.mkdir()
    before = ctx.undos[:]

    def back() -> None:
        files.discard(*made)
        files._back([], [target])
    try:
        for path in videos:
            clip = look(path)
            wide = max(2, clip.width * 12 // 100 // 2 * 2)
            gap = max(8, clip.width // 60)
            made.append(_make(ctx, "Chèn logo", target / f"{path.stem}.mp4", [
                "-i", str(path), "-i", str(pictures[0]), "-filter_complex", f"[1:v]scale={wide}:-1[l];[0:v:0][l]overlay=W-w-{gap}:{gap},{EVEN}[v]", "-map", "[v]", "-map", "0:a:0?",
                *H264, "-crf", "20", *AAC, *FAST]))
    except BaseException:
        back()
        ctx.undos[:] = before
        raise
    ctx.undos[:] = before
    ctx.on_undo("Chèn logo", back)
    return f"Đã chèn logo ở góc trên bên phải của {len(made)} video, để ở {target}. Video gốc giữ nguyên."


@slow("303", "Đang đổi sang khung dọc nền mờ…")
def blurred_upright(_m: Match, ctx: Context) -> str:
    clip = _one()
    if clip.width * 16 <= clip.height * 9:
        return f"\"{clip.path.name}\" đã là khung dọc rồi."
    look_ = ("[0:v:0]split[a][b];[a]scale=270:480:force_original_aspect_ratio=increase,crop=270:480,boxblur=12:2,scale=1080:1920,setsar=1[bg];"
             "[b]scale=1080:1920:force_original_aspect_ratio=decrease,setsar=1[fg];[bg][fg]overlay=(W-w)/2:(H-h)/2,format=yuv420p[v]")
    target = _make(ctx, "Khung dọc nền mờ", _named(clip, "dọc nền mờ", ".mp4"), [
        "-i", str(clip.path), "-filter_complex", look_, "-map", "[v]", "-map", "0:a:0?", *H264, "-crf", "20", *AAC, *FAST])
    return f"Đã đổi sang khung dọc 1080x1920, hình giữ trọn ở giữa và nền mờ phía sau: {target}"


@slow("304", "Đang tạo ảnh động…")
def to_gif(_m: Match, ctx: Context) -> str:
    clip = _one()
    target = _make(ctx, "Đổi video sang ảnh động", clip.path.with_suffix(".gif"), [
        "-t", str(GIF_SEC), "-i", str(clip.path), "-filter_complex",
        "[0:v:0]fps=12,scale='min(480,iw)':-1:flags=lanczos,split[a][b];[a]palettegen=max_colors=128[p];[b][p]paletteuse=dither=bayer", "-an"])
    more = f" Mình lấy {GIF_SEC} giây đầu, muốn đoạn khác thì bạn cắt video trước." if clip.seconds > GIF_SEC + 0.5 else ""
    return f"Đã tạo ảnh động {files.size(target.stat().st_size)}: {target}.{more}"


@slow("305", "Đang đọc thông số video…")
def about(_m: Match, _ctx: Context) -> str:
    clip = _one()
    size = clip.path.stat().st_size
    rate = clip.shape.split(" ")[2]
    lines = [f"\"{clip.path.name}\"", f"Khung hình: {clip.width}x{clip.height}" + (f", {calc.pretty(float(rate))} hình mỗi giây" if rate else ""),
             f"Dài: {_at(round(clip.seconds))}", f"Nặng: {files.size(size)}" + (f", khoảng {calc.pretty(round(size * 8 / clip.seconds / 1e6, 1))} Mbps" if clip.seconds else ""),
             f"Mã hóa hình: {clip.video}, tiếng: {clip.audio or 'không có'}"]
    return "\n".join(lines)


@slow("306", "Đang xoay video…")
def turn(m: Match, ctx: Context) -> str:
    clip = _one()
    how, said = {"right": ("transpose=1", "90° sang phải"), "left": ("transpose=2", "90° sang trái"), "upside": ("hflip,vflip", "180°")}[m.op]
    target = _make(ctx, "Xoay video", _named(clip, "đã xoay", ".mp4"), [
        "-i", str(clip.path), "-map", "0:v:0", "-map", "0:a:0?", "-vf", f"{how},{EVEN}", *H264, "-crf", "20", *AAC, *FAST])
    return f"Đã xoay video {said}: {target}"


@slow("307", "Đang đảo ngược video…")
def backwards(_m: Match, ctx: Context) -> str:
    clip = _one()
    if clip.seconds > MAX_REVERSE or clip.width * clip.height * clip.seconds > 1920 * 1080 * 60:  # phải giữ mọi khung hình trong RAM
        raise LocalError("Đảo ngược cần rất nhiều bộ nhớ nên mình chỉ làm video ngắn, khoảng một phút ở 1080p. Bạn cắt đoạn cần dùng trước nhé.")
    target = _make(ctx, "Đảo ngược video", _named(clip, "ngược", ".mp4"), [
        "-i", str(clip.path), "-map", "0:v:0", "-map", "0:a:0?", "-vf", f"reverse,{EVEN}", *(["-af", "areverse"] if clip.audio else []), *H264, "-crf", "20", *AAC, *FAST])
    return f"Đã đảo ngược cả hình và tiếng: {target}"


@slow("308", "Đang giảm xuống 1080p…")
def full_hd(_m: Match, ctx: Context) -> str:
    clip = _one()
    if min(clip.width, clip.height) <= 1080:
        return f"\"{clip.path.name}\" là {clip.width}x{clip.height}, không cần giảm."
    size = "-2:1080" if clip.width >= clip.height else "1080:-2"
    target = _make(ctx, "Giảm xuống 1080p", _named(clip, "1080p", ".mp4"), [
        "-i", str(clip.path), "-map", "0:v:0", "-map", "0:a:0?", "-vf", f"scale={size}:flags=lanczos", *H264, "-crf", "20", *AAC, *FAST])
    return f"Đã giảm từ {clip.width}x{clip.height} ({files.size(clip.path.stat().st_size)}) xuống 1080p ({files.size(target.stat().st_size)}): {target}"


def _utf8(path: Path) -> bytes:
    """Phụ đề tải trên mạng có nhiều kiểu mã, FFmpeg chỉ hiểu chắc UTF-8."""
    raw = path.read_bytes()
    for coding in ("utf-8-sig", "utf-16", "cp1258"):
        try:
            return raw.decode(coding).encode()
        except (UnicodeDecodeError, UnicodeError):
            continue
    return raw


@slow("309", "Đang gắn phụ đề vào video…")
def subtitles(_m: Match, ctx: Context) -> str:
    find()
    folder, chosen = files.explorer()
    videos = [p for p in chosen if p.suffix.lower() in VIDEOS] or files.pick(VIDEOS, "tệp video")
    if len(videos) != 1:
        raise LocalError("Bạn chọn đúng một video, kèm tệp phụ đề .srt nếu tên hai tệp khác nhau nhé.")
    video = videos[0]
    subs = [p for p in chosen if p.suffix.lower() in SUBTITLES] or [p for p in files._files(folder) if p.suffix.lower() in SUBTITLES and p.stem.startswith(video.stem)]
    if not subs:
        raise LocalError(f"Không thấy tệp phụ đề. Bạn để tệp .srt cùng tên \"{video.stem}\" cạnh video, hoặc chọn cả hai tệp.")
    with tempfile.TemporaryDirectory() as temp:
        plain = Path(temp) / f"sub{subs[0].suffix.lower()}"
        plain.write_bytes(_utf8(subs[0]))
        where = plain.as_posix().replace(":", r"\:").replace("'", r"\'")
        target = _make(ctx, "Gắn phụ đề", video.with_name(f"{video.stem} có phụ đề.mp4"), [
            "-i", str(video), "-map", "0:v:0", "-map", "0:a:0?", "-vf", f"subtitles=filename='{where}',{EVEN}", *H264, "-crf", "20", *AAC, *FAST])
    return f"Đã gắn \"{subs[0].name}\" vào hình: {target}"


@slow("310", "Đang chia video…")
def chop(m: Match, ctx: Context) -> str:
    clip, each = _one(), int(m.args["sec"])
    if each < 2 or clip.seconds and clip.seconds <= each:
        raise LocalError(f"Video chỉ dài {_at(round(clip.seconds))} nên không cần chia.")
    if clip.seconds / each > 200:
        raise LocalError("Chia như vậy sẽ ra hơn 200 tệp. Bạn chọn đoạn dài hơn nhé.")
    folder = files.free_name(clip.path.with_name(f"{clip.path.stem} chia đoạn"))
    folder.mkdir()

    def back() -> None:
        files.discard(*folder.glob("*"))
        files._back([], [folder])
    try:
        ffmpeg(["-i", str(clip.path), "-map", "0:v:0", "-map", "0:a:0?", "-vf", EVEN, *H264, "-crf", "20", "-force_key_frames", f"expr:gte(t,n_forced*{each})", *AAC,
                "-f", "segment", "-segment_time", str(each), "-segment_time_delta", "0.05", "-reset_timestamps", "1", str(folder / f"Đoạn %0{len(str(math.ceil(clip.seconds / each)))}d.mp4")])
    except BaseException:
        back()
        raise
    ctx.on_undo("Chia video", back)
    return f"Đã chia thành {len(list(folder.glob('*.mp4')))} đoạn, mỗi đoạn {clock.spoken_length(each)}, để ở {folder}." + (" Mình đã dừng giữa chừng." if stopped() else "")
