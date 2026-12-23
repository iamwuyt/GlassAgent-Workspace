"""Tác vụ 101 đến 200: tài liệu, video, ảnh, mạng, công cụ lập trình, đời sống, điều khiển từ xa và quản trị."""
import asyncio
import base64
import csv
import io
import json
import re
import shutil
import sqlite3
import subprocess
import time
import zipfile
from pathlib import Path

import pytest
from PIL import Image
from test_local_actions import FakeSpeaker, pc  # noqa: F401
from test_local_hundred import DOC, decide, desk, phones, said  # noqa: F401  dùng lại máy giả

import mobile_bridge
import run_log
from local_actions import admin, clips, comfort, daily, dev, images, network, registry, remote, router, video, windows

HAS_FFMPEG = shutil.which("ffmpeg")


def work(desk, text_, stop_after=0.0):
    """Ra lệnh cho việc chạy nền rồi chờ xong. Trả về câu trả lời cuối."""
    sid = desk.store.create_session()["id"]

    async def main():
        await desk.start_run(sid, text_, desk.emit)
        assert desk.get_state()["runs"][0]["status"] == "running"
        if stop_after:
            await asyncio.sleep(stop_after)
            await desk.stop("dừng", sid)
        for _ in range(3000):
            await asyncio.sleep(0.01)
            if desk.events[-1]["type"] == "run_finished":
                break
        assert desk.get_state()["status"] == "idle"
    asyncio.run(main())
    return desk.store.get_session(sid)["messages"][-1]["content"]


def finished(desk):
    return desk.events[-1]


def undo(desk):
    assert said(desk, "hoàn tác").startswith("Đã hoàn tác: ")


# ---------- 101 đến 110: tài liệu ----------
def make_pdf(path, pages, size=(300, 400)):
    from pypdf import PdfWriter

    book = PdfWriter()
    for i in range(pages):
        book.add_blank_page(size[0] + i, size[1])
    book.write(path)
    return path


def widths(path):
    from pypdf import PdfReader

    return [round(float(p.mediabox.width)) for p in PdfReader(path).pages]


def test_merge_pdf_in_the_order_people_expect(desk):
    folder = desk.home / "Documents"
    for name, size in (("trang 10.pdf", 500), ("trang 2.pdf", 400), ("trang 1.pdf", 300)):
        make_pdf(folder / name, 1, (size, 400))
    desk.show(folder)
    assert "3 tệp (3 trang)" in said(desk, "gộp các tệp pdf đang chọn")
    made = next(folder.glob("PDF gộp*.pdf"))
    assert widths(made) == [300, 400, 500]
    undo(desk)
    assert not made.exists() and len(list(folder.iterdir())) == 3


def test_split_and_rotate_pdf(desk):
    from pypdf import PdfReader

    source = make_pdf(desk.home / "Documents" / "sách.pdf", 5)
    desk.show(source.parent, source)
    said(desk, "tách trang 2 đến 4 từ tệp pdf")
    assert widths(source.with_name("sách trang 2-4.pdf")) == [301, 302, 303]
    assert "có 5 trang" in said(desk, "tách trang 4 đến 9 của pdf")
    said(desk, "tách pdf thành từng trang")
    folder = source.with_name("sách từng trang")
    assert [p.name for p in sorted(folder.iterdir())] == [f"trang {i}.pdf" for i in range(1, 6)]
    undo(desk)
    assert not folder.exists()
    said(desk, "xoay trang 2 pdf này 180 độ")
    assert [p.rotation for p in PdfReader(source.with_name("sách đã xoay.pdf")).pages] == [0, 180, 0, 0, 0]


def test_pdf_facts_and_problems(desk):
    from pypdf import PdfReader, PdfWriter

    folder = desk.home / "Documents"
    good = make_pdf(folder / "a.pdf", 2, (595, 842))
    desk.show(folder)
    assert re.search(r"\"a.pdf\": 2 trang, .+, khổ 210 x 297 mm", said(desk, "xem thông tin pdf"))
    locked = PdfWriter()
    locked.append(PdfReader(good))
    locked.encrypt("bí mật")
    locked.write(folder / "khóa.pdf")
    (folder / "hỏng.pdf").write_bytes(b"%PDF-1.4 oops")
    assert "đang có 3 tệp pdf" in said(desk, "xem thông tin pdf").lower()
    desk.show(folder, folder / "khóa.pdf")
    assert "có đặt mật khẩu" in said(desk, "xem số trang pdf")
    desk.show(folder, folder / "hỏng.pdf")
    assert "bị hỏng" in said(desk, "xem số trang pdf")
    assert finished(desk)["ok"] is False


def test_shrink_pdf(desk):
    source = desk.home / "Documents" / "ảnh.pdf"
    noise = Image.effect_noise((1200, 1200), 90).convert("RGB")
    noise.save(source, "PDF", quality=98)
    desk.show(source.parent, source)
    assert "Đã nén từ" in work(desk, "nén pdf cho nhẹ")
    assert source.with_name("ảnh nén.pdf").stat().st_size < source.stat().st_size * 0.8
    plain = make_pdf(source.with_name("trống.pdf"), 1)
    desk.show(source.parent, plain)
    work(desk, "nén pdf")
    assert plain.exists()


def test_csv_and_excel_both_ways(desk):
    from openpyxl import load_workbook

    source = desk.home / "Documents" / "bảng.csv"
    source.write_text("Tên;SĐT;Tiền\nLan;0901234567;12.5\n=1+1;007;3\n", encoding="utf-8-sig")
    desk.show(source.parent, source)
    said(desk, "chuyển csv sang excel")
    book = load_workbook(source.with_suffix(".xlsx"))
    rows = list(book.active.iter_rows(values_only=True))
    assert rows == [("Tên", "SĐT", "Tiền"), ("Lan", "0901234567", 12.5), ("=1+1", "007", 3)]
    assert book.active["A3"].data_type == "s"  # không thành công thức
    source.unlink()
    desk.show(source.parent, source.with_suffix(".xlsx"))
    said(desk, "đổi excel sang csv")
    assert list(csv.reader(io.StringIO(source.read_text(encoding="utf-8-sig"))))[1] == ["Lan", "0901234567", "12.5"]


def test_drop_repeated_lines(desk):
    source = desk.home / "Documents" / "kh.csv"
    source.write_bytes('a,1\r\n"b\r\n\r\nb",2\r\na,1\r\n"b\r\n\r\nb",2\r\nc,3'.encode())
    desk.show(source.parent, source)
    assert "bỏ 2 dòng trùng, còn 3 dòng" in said(desk, "xóa dòng trùng trong tệp csv")
    assert source.with_name("kh đã lọc.csv").read_bytes() == 'a,1\r\n"b\r\n\r\nb",2\r\nc,3'.encode()
    desk.clip[0] = "b\na\nb"
    said(desk, "xóa dòng trùng")
    assert desk.clip[0] == "b\na"
    said(desk, "sắp xếp danh sách theo bảng chữ cái")
    assert desk.clip[0] == "a\nb"


def test_markdown_page_shows_html_as_text(desk):
    source = desk.home / "Documents" / "ghi chú.md"
    source.write_text("# Kế hoạch\n\n| a | b |\n|---|---|\n| 1 | 2 |\n\n<script>alert(1)</script>\n\n```\nx < y\n```\n", encoding="utf-8")
    desk.show(source.parent, source)
    said(desk, "chuyển markdown sang html")
    page = source.with_suffix(".html").read_text(encoding="utf-8")
    assert "<title>Kế hoạch</title>" in page and "<td>1</td>" in page and "x &lt; y" in page
    assert "<script>" not in page and "&lt;script&gt;" in page


def test_print_asks_first(desk, monkeypatch):
    monkeypatch.setattr(windows, "print_file", lambda path: desk.done.append(f"in {Path(path).name}"))
    question, _ = decide(desk, "in tài liệu đang mở")
    assert DOC.title in question and desk.done == ["focus 1", "ctrl+p"]
    desk.done.clear()
    paper = desk.home / "Documents" / "thư.docx"
    paper.write_text("x")
    desk.windows = [windows.Window(4, "Documents", "explorer.exe")]
    desk.show(paper.parent, paper)
    question, answer = decide(desk, "in tài liệu này")
    assert "thư.docx" in question and desk.done == ["in thư.docx"] and "Đã gửi 1 tệp" in answer


# ---------- 111 đến 120: video ----------
@pytest.fixture
def film(desk, monkeypatch):
    """Tệp video giả và FFmpeg giả: ghi lại tham số, tạo tệp ra."""
    source = desk.home / "Downloads" / "phim.mov"
    source.write_bytes(b"x" * 5000)
    desk.show(source.parent, source)
    desk.calls, desk.probe, desk.out_size = [], "Stream #0:0: Video: h264 (High), yuv420p, 1920x1080, 30 fps\n    Stream #0:1: Audio: aac (LC), 48000 Hz, stereo", 100

    def fake(args):
        desk.calls.append(args)
        if args[-3:] == ["-f", "null", "-"]:
            return f"  Duration: 00:01:30.50, start: 0\n    {desk.probe}\nOutput #0, null"
        Path(args[-1]).write_bytes(b"y" * desk.out_size)
        return ""
    monkeypatch.setattr(video, "ffmpeg", fake)
    monkeypatch.setattr(video, "find", lambda: "ffmpeg")
    monkeypatch.setattr(clips, "find", lambda: "ffmpeg")
    return source


@pytest.mark.parametrize("say,name,parts", [
    ("cắt video từ giây 10 đến giây 25", "phim 0.10-0.25.mov", ["-ss 10.0 -to 25.0", "-c copy"]),
    ("tách âm thanh từ video", "phim.mp3", ["-vn", "libmp3lame"]),
    ("nén video này", "phim nén.mp4", ["libx264", "-crf 24", "-preset fast"]),
    ("chuyển video sang khung dọc", "phim dọc.mp4", ["crop=ih*9/16:ih"]),
    ("tăng tốc độ video lên 1.5x", "phim 1.5x.mp4", ["setpts=PTS/1.5", "atempo=1.5"]),
    ("tăng tốc độ video lên 3x", "phim 3x.mp4", ["atempo=2,atempo=1.5"]),
    ("tắt tiếng của video", "phim không tiếng.mov", ["-an -c:v copy"]),
    ("chuẩn hóa âm lượng video", "phim đều tiếng.mov", ["loudnorm=I=-16", "-c:v copy"]),
    ("đổi video sang mp4", "phim.mp4", ["-c copy"]),
])
def test_video_commands(desk, film, say, name, parts):
    answer = work(desk, say)
    assert finished(desk)["ok"], answer
    line = " ".join(desk.calls[-1])
    assert film.with_name(name).exists() and all(p in line for p in parts), line
    assert film.exists()
    undo(desk)
    assert not film.with_name(name).exists()


def test_video_edges(desk, film):
    assert "chỉ dài 1:30" in work(desk, "cắt video từ phút 2 đến phút 3")
    assert "sau mốc đầu" in work(desk, "cắt video từ giây 25 đến giây 10")
    desk.out_size = 9000
    assert "gọn sẵn" in work(desk, "nén video")
    assert not film.with_name("phim nén.mp4").exists()
    desk.probe = "Stream #0:0: Video: vp9, yuv420p, 1080x1920, 30 fps"
    assert "không có tiếng" in work(desk, "tách âm thanh từ video")
    assert "đã là khung dọc" in work(desk, "chuyển video sang khung dọc")
    work(desk, "đổi video sang mp4")
    assert "libx264" in desk.calls[-1]


def test_no_ffmpeg_says_how_to_install(desk, monkeypatch):
    monkeypatch.setattr(video.shutil, "which", lambda _name: None)
    monkeypatch.setattr(video.os.path, "isfile", lambda _path: False)
    assert "winget install Gyan.FFmpeg" in work(desk, "nén video này")
    assert finished(desk)["ok"] is False


def make_clip(path, seconds=2, size="320x180", rate=30, audio=True, codec="libx264"):
    sound = ["-f", "lavfi", "-i", f"sine=frequency=440:duration={seconds}", "-c:a", "aac"] if audio else []
    subprocess.run(["ffmpeg", "-y", "-f", "lavfi", "-i", f"testsrc=duration={seconds}:size={size}:rate={rate}", *sound, "-c:v", codec, "-pix_fmt", "yuv420p", str(path)],
                   check=True, capture_output=True)
    return path


@pytest.mark.skipif(not HAS_FFMPEG, reason="máy không có FFmpeg")
def test_real_ffmpeg(desk):
    folder = desk.home / "Downloads"
    one, two = make_clip(folder / "đoạn 1.mov"), make_clip(folder / "đoạn 2.mov", 1)
    odd = make_clip(folder / "đoạn 3.mov", 1, "200x300", audio=False)
    desk.show(folder, one)
    for say, name, check in (
        ("cắt video từ giây 0 đến giây 1", "đoạn 1 0.00-0.01.mov", lambda c: 0.9 <= c.seconds <= 1.2),
        ("tách âm thanh từ video", "đoạn 1.mp3", lambda c: c.audio == "mp3" and not c.video),
        ("chuyển video sang khung dọc", "đoạn 1 dọc.mp4", lambda c: (c.width, c.height) == (100, 180)),
        ("giảm tốc độ video còn 0.4x", "đoạn 1 0.4x.mp4", lambda c: 4.8 <= c.seconds <= 5.3),
        ("tắt tiếng của video", "đoạn 1 không tiếng.mov", lambda c: not c.audio),
        ("chuẩn hóa âm lượng video", "đoạn 1 đều tiếng.mov", lambda c: c.audio == "aac"),
        ("đổi video sang mp4", "đoạn 1.mp4", lambda c: c.video == "h264"),
    ):
        answer = work(desk, say)
        assert finished(desk)["ok"], answer
        assert check(video.look(folder / name)), (say, video.look(folder / name))
    assert "0:01" in work(desk, "lấy ảnh bìa video tại giây 1")
    assert Image.open(folder / "đoạn 1 0.01.jpg").size == (320, 180)
    assert finished(desk)["ok"] and desk.events[-3]["screenshot"]
    desk.show(folder, one, two)
    assert "giữ nguyên nét" in work(desk, "nối các đoạn video")
    joined = next(folder.glob("Video nối*.mp4"))
    assert 2.8 <= video.look(joined).seconds <= 3.3
    joined.unlink()
    desk.show(folder, one, odd)
    assert "320x180" in work(desk, "nối các đoạn video")
    joined = video.look(next(folder.glob("Video nối*.mp4")))
    assert 2.8 <= joined.seconds <= 3.3 and joined.audio and (joined.width, joined.height) == (320, 180)
    (folder / "hỏng.mp4").write_bytes(b"khong phai video")
    desk.show(folder, folder / "hỏng.mp4")
    assert "bị hỏng" in work(desk, "nén video này")


@pytest.mark.skipif(not HAS_FFMPEG, reason="máy không có FFmpeg")
def test_stop_button_kills_ffmpeg(desk):
    folder = desk.home / "Downloads"
    source = make_clip(folder / "dài.mp4", 40, "1280x720")
    desk.show(folder, source)
    began = time.monotonic()
    work(desk, "nén video này", stop_after=0.8)
    assert time.monotonic() - began < 10
    assert [p.name for p in folder.iterdir()] == ["dài.mp4"]


# ---------- 121 đến 130: ảnh ----------
def make_photo(path, size=(400, 300), color="red", **save):
    Image.new("RGB", size, color).save(path, **save)
    return path


def test_photo_loses_every_hidden_tag(desk):
    exif = Image.Exif()
    exif[0x010F], exif[0x0112] = "Apple", 6
    exif.get_ifd(0x8825)[1] = "N"
    photo = make_photo(desk.home / "Pictures" / "chụp.jpg", exif=exif, comment=b"nha toi", icc_profile=b"ho so mau".ljust(200, b"x"))
    desk.show(photo.parent, photo)
    assert "Đã xóa vị trí" in said(desk, "xóa exif của ảnh này")
    made = photo.parent / "Ảnh sạch thông tin" / "chụp.jpg"
    out = Image.open(made)
    assert not dict(out.getexif()) and "comment" not in out.info and out.size == (300, 400)  # đã xoay đúng chiều trước khi bỏ thẻ
    assert out.info["icc_profile"].startswith(b"ho so mau")
    assert b"Apple" not in made.read_bytes()


@pytest.mark.parametrize("say,where,size", [
    ("xoay ảnh này sang trái", "Ảnh xoay 90° sang trái", (300, 400)), ("lật ảnh này", "Ảnh lật gương", (400, 300)),
    ("cắt ảnh vuông 1:1", "Ảnh 1x1", (300, 300)), ("cắt ảnh theo tỷ lệ 16:9", "Ảnh 16x9", (400, 225)), ("đổi ảnh sang đen trắng", "Ảnh đen trắng", (400, 300)),
])
def test_photo_batches(desk, say, where, size):
    photo = desk.home / "Pictures" / "a.png"
    picture = Image.new("RGBA", (400, 300), (200, 30, 30, 0))
    picture.putpixel((0, 0), (0, 0, 255, 255))
    picture.save(photo)
    desk.show(photo.parent, photo)
    assert "1 ảnh" in said(desk, say)
    out = Image.open(photo.parent / where / "a.png")
    assert out.size == size and out.mode == "RGBA"
    corner = {"Ảnh xoay 90° sang trái": (0, 399), "Ảnh lật gương": (399, 0)}.get(where)
    if corner:
        assert out.getpixel(corner) == (0, 0, 255, 255)
    if where == "Ảnh đen trắng":
        assert len(set(out.getpixel((5, 5))[:3])) == 1 and out.getpixel((5, 5))[3] == 0


def test_watermark_remembers_the_words(desk):
    photo = make_photo(desk.home / "Pictures" / "a.jpg", (800, 600), "navy")
    desk.show(photo.parent, photo)
    assert "nói rõ chữ" in said(desk, "đóng dấu ảnh")
    said(desk, "đóng dấu Tiệm Lan lên ảnh")
    out = Image.open(photo.parent / "Ảnh đóng dấu" / "a.jpg")
    assert max(p[0] for p in out.crop((500, 500, 800, 600)).get_flattened_data()) > 150 and max(p[0] for p in out.crop((0, 0, 400, 300)).get_flattened_data()) < 30
    assert "Tiệm Lan" in said(desk, "đóng dấu ảnh")


def test_blur_hides_the_right_place(desk):
    folder = desk.home / "Pictures" / "GlassAgent"
    folder.mkdir()
    shot = Image.new("RGB", (400, 300), "white")
    for x in range(0, 400, 4):
        for y in range(300):
            shot.putpixel((x, y), (0, 0, 0))
    shot.save(folder / "Màn hình.png")
    assert "nói rõ chỗ" in said(desk, "làm mờ thông tin nhạy cảm trên ảnh")
    assert "góc trên bên phải" in said(desk, "làm mờ góc trên bên phải ảnh chụp màn hình")
    out = Image.open(folder / "Màn hình đã che.png")
    hidden, seen = (out.crop(box).convert("L").getextrema() for box in ((220, 10, 390, 90), (0, 150, 400, 300)))
    assert hidden[1] - hidden[0] < 40 and seen == (0, 255)


def test_icons_grid_base64_and_color(desk, monkeypatch):
    folder = desk.home / "Pictures"
    found = [make_photo(folder / f"{i}.png", (600, 400), c) for i, c in enumerate(("red", "lime", "blue", "yellow"))]
    desk.show(folder, *found[:3])
    assert "đúng 4 ảnh" in said(desk, "ghép 4 ảnh thành lưới 2x2")
    desk.show(folder, *found)
    said(desk, "ghép 4 ảnh thành lưới 2x2")
    sheet = Image.open(next(folder.glob("Ảnh lưới*.jpg")))
    assert sheet.size == (1200 * 2 + 48, 800 * 2 + 48)
    assert [tuple(round(v / 255) for v in sheet.getpixel(at)) for at in ((600, 400), (1800, 400), (600, 1200), (1800, 1200))] == [(1, 0, 0), (0, 1, 0), (0, 0, 1), (1, 1, 0)]
    desk.show(folder, found[0])
    said(desk, "xuất bộ icon từ ảnh")
    assert [Image.open(folder / "0 icon" / f"icon-{s}.png").size[0] for s in (64, 128, 256, 512)] == [64, 128, 256, 512]
    assert len(Image.open(folder / "0 icon" / "icon.ico").info["sizes"]) == 6
    said(desk, "đổi ảnh sang base64")
    assert desk.clip[0].startswith("data:image/png;base64,") and base64.b64decode(desk.clip[0].split(",")[1]) == found[0].read_bytes()
    monkeypatch.setattr(images, "AIM_SEC", 0)
    monkeypatch.setattr(windows, "cursor_color", lambda: (255, 107, 0))
    assert "#FF6B00" in work(desk, "hút màu tại con trỏ") and desk.clip[0] == "#FF6B00"


# ---------- 131 đến 140: mạng ----------
WLAN = "    SSID                   : Nhà Lan 5G\n    BSSID                  : aa:bb\n    Tín hiệu               : 84%\n"


@pytest.fixture
def shell(desk, monkeypatch):
    desk.ran, desk.answers = [], {}

    def fake(command, timeout=20):
        desk.ran.append(command)
        found = desk.answers.get(command[0], (0, ""))
        return found(command) if callable(found) else found
    monkeypatch.setattr(windows, "run", fake)
    monkeypatch.setattr(windows, "start", lambda command, folder=None, window=False: desk.ran.append([*command, folder]))
    monkeypatch.setattr(windows, "write_secret", lambda code: desk.clip.__setitem__(0, code))
    return desk


def test_ip_wifi_and_signal(shell, monkeypatch):
    shell.answers = {"netsh": (0, WLAN), "ping": (0, "Reply from 192.168.1.1: bytes=32 time=3ms TTL=64\ntime<1ms\n time=5ms\nMinimum = 1ms")}
    monkeypatch.setattr(network, "addresses", lambda: [("Wi-Fi", "192.168.1.9")])
    monkeypatch.setattr(windows, "powershell", lambda _script: "192.168.1.1")
    answer = said(shell, "xem địa chỉ ip")
    assert "192.168.1.9" in answer and "Nhà Lan 5G" in answer
    answer = said(shell, "kiểm tra sóng wifi")
    assert "84%, rất tốt" in answer and "192.168.1.1: 2 ms" in answer or "3 ms" in answer
    said(shell, "xóa cache dns")
    assert shell.ran[-1] == ["ipconfig", "/flushdns"]


def test_password_never_leaves_the_clipboard(shell):
    answer = said(shell, "tạo mật khẩu mạnh")
    code = shell.clip[0]
    assert len(code) == 16 and re.search("[a-z]", code) and re.search("[A-Z]", code) and re.search("[0-9]", code) and re.search(r"[^\w]", code)
    everything = json.dumps(shell.events, ensure_ascii=False) + answer + json.dumps(shell.store.list_sessions(), ensure_ascii=False)
    assert code not in everything and shell._local.ctx.clips.items() == []
    assert len({network.password() for _ in range(50)}) == 50


def test_secret_clipboard_is_not_synced(monkeypatch):
    monkeypatch.setattr(mobile_bridge, "clipboard_secret", lambda: True)
    assert mobile_bridge.MobileBridge._read_clipboard() is None


def test_locked_zip_needs_the_password(shell):
    import pyzipper

    folder = shell.home / "Documents" / "Hợp đồng"
    (folder / "con").mkdir(parents=True)
    (folder / "con" / "a.txt").write_text("nội dung kín", encoding="utf-8")
    shell.show(folder.parent, folder)
    answer = work(shell, "nén thư mục có mật khẩu")
    target, code = folder.parent / "Hợp đồng có mật khẩu.zip", shell.clip[0]
    assert "AES-256" in answer and code not in answer and folder.exists()
    with pyzipper.AESZipFile(target) as box:
        assert box.namelist() == ["Hợp đồng/con/a.txt"]
        with pytest.raises(RuntimeError):
            box.read("Hợp đồng/con/a.txt")
        box.setpassword(code.encode())
        assert box.read("Hợp đồng/con/a.txt").decode() == "nội dung kín"


@pytest.mark.parametrize("code,word", [(200, "đang sống, trả lời"), (404, "báo lỗi 404"), (503, "sự cố"), (403, "từ chối câu hỏi tự động")])
def test_site_check(desk, monkeypatch, code, word):
    import httpx

    seen, real = [], httpx.Client
    monkeypatch.setattr(httpx, "Client", lambda **kw: real(transport=httpx.MockTransport(lambda r: seen.append((r.method, str(r.url))) or httpx.Response(code)), **kw))
    assert word in said(desk, "kiểm tra trang vishop.vn có sống không")
    assert seen[0] == ("HEAD", "https://vishop.vn")


def test_lan_list_port_and_cut(desk, phones, monkeypatch):
    bridge = desk._local.ctx.bridge()
    for client in phones.values():
        client.secure = True
    assert "2 máy" in said(desk, "xem các thiết bị đang kết nối")
    assert "đang tắt" in said(desk, "kiểm tra cổng 3777")
    bridge.running, before = True, bridge.token
    import lan_doctor
    monkeypatch.setattr(lan_doctor, "check", lambda port, host: {"firewall": "blocked", "network": "private"})
    assert "đang chặn" in said(desk, "kiểm tra cổng 3777")
    question, answer = decide(desk, "ngắt tất cả kết nối lan")
    assert "quét mã QR mới" in question and "Đã ngắt 2 máy" in answer
    assert bridge.token != before and not bridge.clients


# ---------- 141 đến 150: công cụ lập trình ----------
def test_code_tools(desk):
    desk.clip[0] = '{"b":1,"a":[1.50]}'
    said(desk, "định dạng đẹp json")
    assert desk.clip[0] == '{\n  "b": 1,\n  "a": [\n    1.50\n  ]\n}'
    said(desk, "nén gọn json")
    assert desk.clip[0] == '{"b":1,"a":[1.50]}'
    desk.clip[0] = '{"a": 1,\n oops}'
    assert "dòng 2, cột 2" in said(desk, "định dạng json") and desk.clip[0].endswith("oops}")
    desk.clip[0] = "Xin chào"
    said(desk, "mã hóa base64")
    said(desk, "giải mã base64")
    assert desk.clip[0] == "Xin chào"
    assert "không phải mã Base64" in said(desk, "giải mã base64")
    said(desk, "tạo uuid")
    assert re.fullmatch(r"[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}", desk.clip[0])
    desk.clip[0] = "1766000000"
    assert "2025" in said(desk, "đổi unix timestamp sang ngày giờ") and "2025" in said(desk, "timestamp 1766000000 là mấy giờ")


def test_checksum_of_the_newest_download(desk):
    (desk.home / "Downloads" / "a.exe").write_bytes(b"abc")
    answer = work(desk, "tính mã sha256 của tệp vừa tải")
    assert "a.exe" in answer and desk.clip[0] == "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"


def test_port_owner():
    import socket

    with socket.socket() as busy:
        busy.bind(("127.0.0.1", 0))
        busy.listen()
        port = busy.getsockname()[1]
        found = router.Match("148", "", "green", "", {"port": str(port)})
        assert "PID" in dev.port_owner(found, None)
    assert "đang trống" in dev.port_owner(found, None)


@pytest.fixture
def projects(shell, monkeypatch):
    """VS Code đã mở hai dự án, một dự án không còn trên máy."""
    code = shell.home / "Dự án" / "Cửa hàng"
    code.mkdir(parents=True)
    monkeypatch.setenv("APPDATA", str(shell.home / "AppData"))
    base = shell.home / "AppData" / "Code" / "User" / "globalStorage"
    base.mkdir(parents=True)
    box = sqlite3.connect(base / "state.vscdb")
    box.execute("CREATE TABLE ItemTable (key TEXT, value BLOB)")
    entries = [{"folderUri": "vscode-remote://ssh/x"}, {"folderUri": "file:///khong/co"}, {"folderUri": code.as_uri()}]
    box.execute("INSERT INTO ItemTable VALUES ('history.recentlyOpenedPathsList', ?)", (json.dumps({"entries": entries}),))
    box.commit()
    box.close()
    monkeypatch.setattr(dev, "_code_exe", lambda: "Code.exe")
    return code


def test_vscode_terminal_and_git(shell, projects):
    said(shell, "mở vs code dự án gần nhất")
    assert shell.ran[-1] == ["Code.exe", str(projects), None]
    shell.show(projects)
    said(shell, "mở terminal tại thư mục này")
    assert shell.ran[-1][-1] == str(projects) and str(projects) not in shell.ran[-1][:-1]
    git = shutil.which("git")
    shell.answers[git] = lambda command: (0, str(projects) if "rev-parse" in command else "## main...origin/main [ahead 1]\n M a.py\n?? b.py\n")
    answer = said(shell, "git status")
    assert answer == "Cửa hàng, nhánh main: 2 tệp thay đổi.\n M a.py\n?? b.py"
    assert "core.fsmonitor=false" in shell.ran[-1]
    shell.answers[git] = (128, "fatal: not a git repository")
    assert "không phải dự án Git" in said(shell, "git status")


# ---------- 151 đến 160: mắt và tập trung ----------
def test_screen_comfort(desk, monkeypatch):
    said(desk, "bật lọc ánh sáng xanh")
    said(desk, "bật kính lúp")
    said(desk, "tắt kính lúp")
    assert desk.done == ["ms-settings:nightlight", "win++", "win+esc"]
    desk.done.clear()
    monkeypatch.setattr(windows, "color_filter", lambda: (False, False))
    assert "Phím tắt cho bộ lọc màu" in said(desk, "bật màn hình đen trắng")
    monkeypatch.setattr(windows, "color_filter", lambda: (False, True))
    said(desk, "bật màn hình đen trắng")
    assert desk.done == ["ms-settings:easeofaccess-colorfilter", "win+ctrl+c"]
    shown = []
    monkeypatch.setattr(windows, "desktop_icons", lambda show: shown.append(show) or not show)
    said(desk, "ẩn biểu tượng ngoài desktop")
    undo(desk)
    assert shown == [False, True]


def test_keep_awake_ends_when_told(desk, monkeypatch):
    class Held:
        def __init__(self, seconds):
            self.seconds, self.done, self.on = seconds, self, False
            desk.held = self

        def begin(self):
            self.on = True

        def set(self):
            self.on = False

        def is_alive(self):
            return True
    monkeypatch.setattr(windows, "Awake", Held)
    monkeypatch.setattr(comfort, "_awake", None)
    assert "30 phút" in said(desk, "giữ màn hình luôn sáng") and desk.held.seconds == 1800 and desk.held.on
    first = desk.held
    said(desk, "giữ màn hình sáng trong 1 tiếng")
    assert not first.on and desk.held.on and desk.held.seconds == 3600
    said(desk, "thôi giữ màn hình sáng")
    assert not desk.held.on and "không giữ" in said(desk, "thôi giữ màn hình sáng")


def test_wallpaper_wins_over_the_schedule(desk):
    desk.store.update_settings({"lumi_wallpaper": "tea", "lumi_wallpaper_auto": "time"})
    said(desk, "đổi hình nền sang đen")
    settings = desk.store.config["settings"]
    assert (settings["lumi_wallpaper"], settings["lumi_wallpaper_auto"]) == ("black", "off")
    assert any(e["type"] == "settings_changed" for e in desk.events)
    undo(desk)
    settings = desk.store.config["settings"]
    assert (settings["lumi_wallpaper"], settings["lumi_wallpaper_auto"]) == ("tea", "time")


@pytest.mark.parametrize("say,show", [
    ("phát tiếng mưa", {"what": "noise", "kind": "rain"}), ("tắt tiếng mưa", {"what": "noise", "kind": "off"}), ("phát chuông pha lê", {"what": "chime"}),
    ("mở đồng hồ toàn màn hình", {"what": "clock"}), ("thở thư giãn", {"what": "breathe"}),
    ("tập 30 giây nghỉ 15 giây 8 hiệp", {"what": "workout", "work": 30, "rest": 15, "rounds": 8}), ("dừng tập", {"what": "workout", "off": True}),
    ("thu gọn mini bar", {"what": "minibar", "kind": "small"}), ("chuyển sang bong bóng nổi", {"what": "minibar", "kind": "orb"}),
    ("đổi biểu cảm lumi", {"what": "face", "kind": "random"}),
])
def test_things_the_window_must_open(desk, say, show):
    said(desk, say)
    assert finished(desk)["show"] == show


# ---------- 161 đến 170: đời sống ----------
def test_water_todo_and_shopping(desk):
    assert "chưa ghi" in said(desk, "hôm nay uống mấy cốc nước rồi")
    said(desk, "uống thêm một cốc nước")
    assert "2 cốc nước, còn 6" in said(desk, "uống thêm một cốc nước")
    undo(desk)
    assert "1 cốc" in said(desk, "xem cốc nước")
    said(desk, "thêm sữa, trứng vào danh sách mua")
    assert "3 món" in said(desk, "thêm gạo và sữa vào danh sách mua sắm")
    assert said(desk, "cần mua gì").startswith("Cần mua:\n1. sữa\n2. trứng\n3. gạo")
    assert "Đã gạch trứng" in said(desk, "đã mua trứng")
    said(desk, "xóa danh sách mua")
    undo(desk)
    assert "sữa" in said(desk, "xem danh sách mua")
    said(desk, "việc hôm nay là gọi cho kho")
    said(desk, "việc hôm nay là gửi báo giá")
    assert "Tiếp theo: gửi báo giá" in said(desk, "xong việc này") and finished(desk)["show"] == {"what": "sfx", "name": "done"}
    assert said(desk, "việc hôm nay") == "Việc hôm nay:\n1. gửi báo giá\nĐã xong: gọi cho kho."


def test_expenses_go_to_a_csv(desk):
    answer = said(desk, "cà phê 35k")
    assert "35.000đ" in answer
    assert "cả tháng 1.235.000đ" in said(desk, "chi 1 triệu 2 tiền nhà")
    path = desk.home / "Documents" / "GlassAgent" / "Chi tiêu.csv"
    rows = list(csv.reader(io.StringIO(path.read_text(encoding="utf-8-sig"))))
    assert rows[0] == daily.HEADER and [r[2:] for r in rows[1:]] == [["cà phê", "35000"], ["nhà", "1200000"]]
    undo(desk)
    assert "35.000đ" in said(desk, "hôm nay tiêu bao nhiêu")
    said(desk, "ghi nháp làm video về tiệm bánh")
    assert "làm video về tiệm bánh" in said(desk, "mở hộp nháp")


def test_focus_minutes(desk):
    assert "chưa có phiên" in said(desk, "hôm nay tập trung bao nhiêu phút")
    timers, clock = desk.timers, [time.time()]
    timers._now = lambda: clock[0]
    said(desk, "tập trung 25 phút")
    clock[0] += 25 * 60 + 1
    assert timers.due()[0]["kind"] == "focus"
    assert "25 phút" in said(desk, "hôm nay tập trung bao nhiêu phút")
    from local_actions.timers import TimerCenter
    assert TimerCenter(timers._path, desk.emit, timers._now).focus_seconds() == 1500  # còn nguyên sau khi mở lại app


@pytest.mark.parametrize("say,part", [
    ("chia 850k cho 4 người", "mỗi người 212.500đ. Làm tròn thì mỗi người 213.000đ"), ("1 triệu 2 giảm 15%", "còn 1.020.000đ, bớt được 180.000đ"),
    ("500k thêm 8%", "là 540.000đ"),
])
def test_bills(desk, say, part):
    assert part in said(desk, say)


def test_workdays(desk, monkeypatch):
    import datetime as dt

    monkeypatch.setattr(daily, "_now", lambda: dt.datetime(2026, 12, 23, 9))
    assert "còn 7 ngày làm việc, tính cả hôm nay" in said(desk, "còn mấy ngày làm việc")


# ---------- 181 đến 190: từ điện thoại ----------
def test_shutdown_asks_and_can_be_cancelled(shell):
    question, answer = decide(shell, "tắt máy tính sau 30 phút")
    assert "việc chưa lưu sẽ mất" in question and "30 phút" in answer
    assert shell.ran[-1][:4] == ["shutdown", "/s", "/t", "1800"]
    said(shell, "hủy tắt máy tính")
    assert shell.ran[-1] == ["shutdown", "/a"]


def test_slides_and_project(shell, projects):
    shell.windows = [DOC, windows.Window(9, "Bài giảng - PowerPoint", "powerpnt.exe")]
    said(shell, "slide tiếp theo")
    said(shell, "slide trước")
    assert shell.done == ["focus 9", "right", "focus 9", "left"]
    shell.done.clear()
    said(shell, "mở dự án cửa hàng")
    said(shell, "mở dự án tải xuống")
    said(shell, "mở dự án")
    assert shell.done == [str(projects), str(shell.home / "Downloads"), str(projects)]
    assert "Không thấy thư mục nào" in said(shell, "mở dự án không hề có")


def test_agent_pause_from_a_command(desk):
    ctx = desk._local.ctx
    ctx.runs, ctx.emit = desk, desk.emit
    assert "không có phiên Agent nào đang chạy" in said(desk, "tạm dừng agent")
    assert "đang tạm dừng" in said(desk, "tiếp tục agent")


def test_every_phrase_the_phones_send_is_known_here():
    for phrase, wanted in (("tạm dừng nhạc", "61"), ("phát nhạc", "61"), ("đặt âm lượng 30%", "01"), ("tăng âm lượng thêm 10%", "01"), ("giảm âm lượng", "01"),
                           ("tắt tiếng", "02"), ("bật tiếng", "02"), ("tắt màn hình", "18"), ("tắt máy tính sau 30 phút", "184"), ("hủy tắt máy tính", "184"),
                           ("chụp màn hình gửi về điện thoại", "185"), ("mở dự án", "186"), ("mở dự án cửa hàng", "186"), ("slide tiếp theo", "187"),
                           ("slide trước", "187"), ("tắt micro", "70"), ("bật micro", "70"), ("tạm dừng agent", "189"), ("tiếp tục agent", "189"), ("khám máy tính", "98")):
        found = router.match(phrase, "pc")
        assert found and found.id == wanted, (phrase, found)


@pytest.mark.parametrize("secure", [True, False])
def test_screen_picture_only_over_an_encrypted_link(desk, tmp_path, monkeypatch, secure):
    import main

    got = []
    monkeypatch.setattr(remote, "grab", lambda: b"anh")

    class Phone:
        id = device_name = "Pixel"

        async def send(self, kind, payload, *_a):
            got.append(payload)
            return True
    phone = Phone()
    phone.secure = secure

    async def go():
        monkeypatch.setattr(main, "store", desk.store)
        monkeypatch.setattr(main, "engine", desk)
        monkeypatch.setattr(main, "broadcast", desk.emit)
        bridge = mobile_bridge.MobileBridge(tmp_path / "cầu", desk.emit, main._start_agent_from_mobile, knows_local=lambda p: router.match(p) is not None)
        bridge.clients["Pixel"] = phone
        await bridge._run_command(phone, "chụp màn hình gửi về điện thoại", {"local": True, "cmdId": "c1"})
    asyncio.run(go())
    assert got[-1]["state"] == "done"
    assert got[-1].get("image") == (base64.b64encode(b"anh").decode() if secure else None)
    assert ("kết nối mã hóa" in got[-1]["message"]) is not secure


# ---------- 191 đến 200: quản trị ----------
def test_sounds(desk):
    said(desk, "tắt tiếng lumi")
    assert desk.store.config["settings"]["glass_sound"] is False
    said(desk, "đổi chất âm sang giọt nước")
    assert desk.store.config["settings"]["sound_timbre"] == "water"
    undo(desk)
    assert desk.store.config["settings"]["sound_timbre"] == "glass"


def test_backup_holds_no_secrets_and_comes_back(desk):
    desk.store.add_api_key("gemini", "chính", "AIza-bi-mat-123456")
    desk.store.set_mcp_servers([{"name": "gh", "command": "x", "env": {"TOKEN": "ghp_bimat"}}])
    desk.store.save_playbook("Gửi báo cáo", ["báo cáo"], "agent", ["mở mail"])
    said(desk, "sao lưu glassagent")
    path = next((desk.home / "Documents" / "GlassAgent").glob("Sao lưu*.json"))
    raw = path.read_text(encoding="utf-8")
    assert "bi-mat" not in raw and "ghp_bimat" not in raw and "Gửi báo cáo" in raw
    desk.show(path.parent, path)
    assert "đều có rồi" in said(desk, "nhập quy trình từ tệp")
    for playbook in desk.store.list_playbooks():
        desk.store.delete_playbook(playbook["id"])
    desk.store.update_settings({"orange_ask": True})
    assert "Đã nhập" in said(desk, "nhập quy trình từ tệp")
    assert any(p["title"] == "Gửi báo cáo" for p in desk.store.list_playbooks())
    undo(desk)
    assert desk.store.list_playbooks() == []


def test_import_takes_only_the_playbook(desk):
    path = desk.home / "Downloads" / "lạ.json"
    path.write_text(json.dumps({"playbooks": [{"id": "x", "title": "Lạ", "steps": ["a"], "auto_run": True}], "config": {"settings": {"orange_ask": False}}}), encoding="utf-8")
    desk.show(path.parent, path)
    said(desk, "nhập playbook từ tệp")
    made = next(p for p in desk.store.list_playbooks() if p["title"] == "Lạ")
    assert "auto_run" not in made and made["id"] != "x" and desk.store.config["settings"].get("orange_ask", True) is True
    path.write_text("[1, {")
    assert "không phải tệp quy trình" in said(desk, "nhập playbook từ tệp")


def test_logs(desk):
    assert "Chưa có nhật ký" in said(desk, "mở nhật ký gần nhất")
    log = run_log.RunLog("phien-agent", "đặt vé")
    log.step("green", "ok", title="Mở Chrome", ms=5, result="")
    said(desk, "mấy giờ rồi")
    said(desk, "mở nhật ký gần nhất")
    assert finished(desk)["show"] == {"what": "log", "session": "phien-agent"}
    said(desk, "xuất nhật ký")
    saved = json.loads(next((desk.home / "Documents" / "GlassAgent").glob("Nhật ký*.json")).read_text(encoding="utf-8"))
    assert saved["session"] == "phien-agent" and saved["entries"][-1]["title"] == "Mở Chrome"


def test_self_check(desk, monkeypatch):
    monkeypatch.setattr(video, "find", lambda: (_ for _ in ()).throw(registry.LocalError("chưa có")))
    answer = said(desk, "kiểm tra quyền glassagent")
    assert "Chưa: FFmpeg" in answer and "Được: Loa" in answer and "chưa có, Agent" in answer


def test_spoken_marks():
    assert [router.match(f"cắt video từ {a} đến {b}").args for a, b in (("1:20", "2:05"), ("phút 1 giây 20", "phút 2"), ("1 phút 10 giây", "90 giây"))] == [
        {"cut": "80", "end": "125"}, {"cut": "80", "end": "120"}, {"cut": "70", "end": "90"}]


assert FakeSpeaker and zipfile and admin
