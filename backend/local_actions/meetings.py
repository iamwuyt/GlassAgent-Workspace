"""Nhóm 29 và 30: cuộc họp, lịch và âm thanh."""
from __future__ import annotations

import datetime as dt
import io
import math
import struct
import wave
from urllib.parse import quote
from zoneinfo import ZoneInfo

from . import clock, clocks, files, windows
from .calc import fold
from .common import keep, kept, note_path
from .registry import Context, LocalError, Reply, action
from .router import Match

HOME = "Asia/Ho_Chi_Minh"
MUSIC = ("spotify.exe", "zingmp3.exe", "nhaccuatui.exe", "vlc.exe", "music.ui.exe", "microsoft.media.player.exe", "itunes.exe", "applemusic.exe", "foobar2000.exe", "aimp.exe")
CALENDAR = "https://calendar.google.com/calendar/"


@action("281")
def join(m: Match, ctx: Context) -> str:
    if m.op in ("save", "clip"):
        from . import text

        link = m.args["text"] if m.op == "save" else next(iter(text.links(ctx.clips.read())), "")
        if not link.lower().startswith("https://"):
            raise LocalError("Link họp cần bắt đầu bằng https://.")
        return keep(ctx, "Lưu link họp", "meet", link, f"Đã lưu link họp {link}. Nói \"vào cuộc họp tiếp theo\" để mở.")
    link = kept(ctx, "meet")
    if link:
        windows.open_target(link)
        return f"Đã mở phòng họp {link}"
    windows.open_target(f"{CALENDAR}r/day")
    return "Trên máy tính mình chưa đọc được lịch, nên đã mở Google Calendar để bạn bấm vào cuộc họp. Phòng họp cố định thì lưu một lần: \"lưu link họp là https://...\"."


@action("282")
def until_meeting(_m: Match, ctx: Context) -> str:
    now = clocks._now()
    soon = next((i for i in ctx.timers.state()["items"] if "hop" in fold(i["label"]).split() and i["kind"] == "reminder"), None)
    if soon:
        at = dt.datetime.fromtimestamp(soon["at"] / 1000)
        left = max(60, int((at - now).total_seconds()))
        return f"Còn {clock.spoken_length(left // 60 * 60)} nữa tới \"{soon['label']}\", lúc {clock.spoken_time(at, now)}."
    windows.open_target(f"{CALENDAR}r/day")
    return "Mình không có lời nhắc họp nào. Trên máy tính mình chưa đọc được Google Calendar nên đã mở lịch hôm nay cho bạn xem."


@action("285")
def try_devices(_m: Match, _ctx: Context) -> Reply:
    return Reply("Đã mở khung thử camera và micro. Hình và tiếng chỉ ở trên máy này.", show={"what": "devices"})


@action("286")
def minutes(_m: Match, ctx: Context) -> str:
    now = clocks._now()
    path = files.free_name(note_path("Biên bản họp", f"Biên bản họp {now:%Y-%m-%d %H%M}.md"))
    path.write_text(f"# Biên bản họp {now:%d/%m/%Y}\n\n- Thời gian: {now:%H:%M}\n- Người dự: \n- Chủ đề: \n\n## Nội dung\n\n- \n\n## Quyết định\n\n- \n\n"
                    "## Việc cần làm\n\n- [ ] Việc, người làm, hạn\n", encoding="utf-8")
    ctx.on_undo("Tạo biên bản họp", lambda: files.discard(path))
    windows.open_target(str(path))
    return f"Đã tạo và mở {path}"


@action("287")
def free_time(_m: Match, _ctx: Context) -> str:
    windows.open_target(f"{CALENDAR}r/day")
    return "Trên máy tính mình chưa đọc được lịch, nên đã mở lịch hôm nay để bạn xem khoảng trống. Trên điện thoại, GlassAgent đọc được lịch và trả lời luôn."


def next_slot(now: dt.datetime) -> dt.datetime:
    """Mốc 15 phút gần nhất sắp tới."""
    return (now + dt.timedelta(minutes=15 - now.minute % 15)).replace(second=0, microsecond=0)


@action("288")
def focus_block(m: Match, _ctx: Context) -> str:
    start = next_slot(clocks._now())
    end = start + dt.timedelta(seconds=int(m.args["sec"]))
    windows.open_target(f"{CALENDAR}render?action=TEMPLATE&text={quote('Giờ tập trung')}&dates={start:%Y%m%dT%H%M%S}/{end:%Y%m%dT%H%M%S}")
    return f"Đã mở lịch điền sẵn giờ tập trung từ {start:%H:%M} đến {end:%H:%M}, bạn bấm Lưu là xong."


@action("289")
def their_time(m: Match, _ctx: Context) -> str:
    hour, minute = map(int, m.args["time"].split(":"))
    there = dt.datetime.now(ZoneInfo(m.args["zone"])).replace(hour=hour, minute=minute, second=0, microsecond=0)
    here = there.astimezone(ZoneInfo(HOME))
    day = {-1: " hôm trước", 0: "", 1: " hôm sau"}[(here.date() - there.date()).days]
    return f"{there:%H:%M} ở {m.args['place']} là {here:%H:%M}{day} ở Việt Nam."


# ---------- âm thanh ----------
@action("292")
def duck(m: Match, ctx: Context) -> str:
    level = max(0, min(100, round(float(m.args["n"]))))
    old = windows.app_volume(MUSIC, level)
    if not old:
        raise LocalError("Không thấy ứng dụng nhạc nào đang phát. Nhạc trong trình duyệt thì bạn chỉnh ngay trên trang nhé.")
    ctx.on_undo("Hạ nhạc nền", lambda: [windows.app_volume((exe,), before) for exe, before in old.items()])
    return f"Nhạc nền đang ở {level}%, tiếng cuộc họp giữ nguyên. Nói \"hoàn tác\" để trả lại."


@action("293")
def seek(m: Match, _ctx: Context) -> str:
    seconds = int(m.args["sec"])
    title = windows.seek(seconds if m.op == "fwd" else -seconds)
    return f"Đã tua {'tới' if m.op == 'fwd' else 'lùi'} {clock.spoken_length(seconds)}" + (f" trong \"{title}\"." if title else ".")


@action("296")
def next_mic(_m: Match, ctx: Context) -> str:
    found = windows.outputs(1)
    now = next((o for o in found if o.current), None)
    if len(found) < 2:
        raise LocalError(f"Máy chỉ có một micro: {found[0].name}." if found else "Không thấy micro nào đang nối với máy.")
    ahead = found.index(now) + 1 if now else 0
    choice = (found[ahead:] + found[:ahead])[0]
    windows.use_output(choice.id)
    if now:
        ctx.on_undo("Đổi micro", lambda: windows.use_output(now.id))
    return f"Đã chuyển sang micro {choice.name}."


def ear_test(rate: int = 22050) -> bytes:
    """Hai tiếng bíp: trước ở loa trái, sau ở loa phải cao hơn."""
    frames = bytearray()
    for side, pitch in ((0, 440), (None, 0), (1, 660)):
        length = int(rate * (0.6 if side is not None else 0.25))
        for i in range(length):
            fade = min(1.0, i / 400, (length - i) / 400)
            value = int(9000 * fade * math.sin(2 * math.pi * pitch * i / rate)) if side is not None else 0
            frames += struct.pack("<hh", value if side == 0 else 0, value if side == 1 else 0)
    out = io.BytesIO()
    with wave.open(out, "wb") as sound:
        sound.setnchannels(2)
        sound.setsampwidth(2)
        sound.setframerate(rate)
        sound.writeframes(bytes(frames))
    return out.getvalue()


@action("297")
def ears(_m: Match, _ctx: Context) -> str:
    windows.play_wav(ear_test())
    return "Mình vừa phát hai tiếng: tiếng trầm ở bên trái, tiếng cao ở bên phải. Nếu nghe ngược thì tai nghe đang đeo ngược hoặc loa cắm nhầm dây."


@action("300")
def recordings(_m: Match, _ctx: Context) -> str:
    folder = files.home()
    found = sorted(folder.glob("Ghi âm *.wav"), key=lambda p: -p.stat().st_mtime)
    windows.open_target(str(folder))
    return f"Đã mở {folder}. " + (f"Có {len(found)} bản ghi âm, mới nhất là \"{found[0].name}\"." if found else "Chưa có bản ghi âm nào.")
