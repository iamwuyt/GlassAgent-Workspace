"""Tác vụ 201 đến 350: cửa sổ, chuột, tệp, clipboard, tab, cuộc họp, ghi âm, video, ảnh, ghi chú và thu chi."""
import base64
import datetime as dt
import io
import json
import os
import time
import wave
import zipfile
from pathlib import Path

import pytest
from PIL import Image
from test_local_actions import pc  # noqa: F401
from test_local_hundred import BOX, DOC, SHEET, WEB, FakeChrome, decide, desk, said  # noqa: F401  dùng lại máy giả
from test_local_two_hundred import HAS_FFMPEG, film, finished, make_clip, shell, undo, work  # noqa: F401

from local_actions import browser, clocks, common, daily, docs, folders, meetings, pages, pictures, purse, router, screens, sums, text, timers, video, windows

DATA = json.loads((Path(__file__).with_name("local_phrases.json")).read_text(encoding="utf-8"))
NOW = dt.datetime(2026, 12, 23, 14, 7)  # thứ Tư


@pytest.fixture
def clock(desk, monkeypatch):
    for module in (clocks, daily):
        monkeypatch.setattr(module, "_now", lambda: desk.now)
    desk.now = NOW
    return desk


def touch(path, hours=0.0, body=b"x"):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(body)
    when = time.time() - hours * 3600
    os.utime(path, (when, when))
    return path


@pytest.mark.parametrize("case", DATA["sums"], ids=lambda c: c["do"])
def test_sums_shared_with_the_phones(case):
    if case["do"] == "group_of":
        assert sums.group_of(*case["in"], router.RULES["spend"]) == case["out"]
    else:
        assert (getattr(sums, case["do"], None) or getattr(text, case["do"]))(*case["in"]) == case["out"]


# ---------- 201 đến 210 ----------
def test_close_hung_apps_only(shell, monkeypatch):
    killed = []
    monkeypatch.setattr(windows, "owner", lambda w: (w.handle * 10, f"C:/{w.exe}"))
    monkeypatch.setattr(windows, "hung", lambda w: w is SHEET)
    monkeypatch.setattr(windows, "kill", killed.append)
    question, answer = decide(shell, "đóng ứng dụng đang bị treo")
    assert "Excel" in question and "chưa lưu" in question
    assert killed == [20] and answer == "Đã đóng 1 ứng dụng bị treo."
    monkeypatch.setattr(windows, "hung", lambda _w: False)
    assert "Không có ứng dụng nào" in said(shell, "tắt app đơ")


def test_work_set(desk):
    assert "Bạn gõ một lần" in said(desk, "mở bộ 3 ứng dụng làm việc buổi sáng")
    said(desk, "bộ ứng dụng làm việc gồm Zalo, Word và Không Có Thật")
    assert said(desk, "mở bộ 3 ứng dụng làm việc buổi sáng") == "Đã mở Zalo, Word. Không tìm thấy Không Có Thật trên máy."
    assert desk.done == ["zalo.lnk", "word.lnk"]


def test_close_social_asks_and_spares_the_rest(desk, monkeypatch):
    closed = []
    monkeypatch.setattr(windows, "close_window", closed.append)
    chat = windows.Window(9, "Zalo", "zalo.exe")
    desk.windows = [DOC, chat]
    question, _ = decide(desk, "đóng toàn bộ ứng dụng mạng xã hội và giải trí đang chạy", "deny")
    assert "Zalo" in question and closed == []
    decide(desk, "đóng toàn bộ ứng dụng mạng xã hội và giải trí đang chạy")
    assert closed == [chat]


def test_restart_waits_for_unsaved_work(shell, monkeypatch):
    monkeypatch.setattr(windows, "owner", lambda w: (5, "C:/Office/winword.exe"))
    monkeypatch.setattr(windows, "close_window", lambda w: shell.done.append("đóng"))
    monkeypatch.setattr(screens.time, "sleep", lambda _s: None)
    monkeypatch.setattr(windows, "is_open", lambda _w: True)
    assert "chưa đóng" in decide(shell, "khởi động lại ứng dụng hiện tại")[1] and shell.ran == []
    monkeypatch.setattr(windows, "is_open", lambda _w: False)
    assert "Đã mở lại winword" in decide(shell, "khởi động lại ứng dụng hiện tại")[1]
    assert shell.ran[0][0] == "C:/Office/winword.exe"


def test_bring_up_or_open(desk):
    assert "Báo cáo" in said(desk, "đưa Word đang chạy ẩn lên trước") and desk.done == ["focus 1"]
    said(desk, "đưa Zalo đang chạy ẩn lên trước")
    assert desk.done[-1] == "zalo.lnk"


def test_startup_sleep_and_uptime(desk, monkeypatch):
    monkeypatch.setattr(windows, "startup_apps", lambda: ["OneDrive", "Steam"])
    assert "OneDrive, Steam" in said(desk, "xem startup") and desk.done == ["ms-settings:startupapps"]
    monkeypatch.setattr(windows, "sleep", lambda: desk.done.append("ngủ"))
    assert "sẽ dừng" in decide(desk, "bật chế độ sleep")[0] and desk.done[-1] == "ngủ"
    import psutil
    monkeypatch.setattr(psutil, "boot_time", lambda: time.time() - 8 * 86400 - 7200)
    assert "8 ngày 2 giờ" in said(desk, "xem uptime") and "Khởi động lại" in said(desk, "xem uptime")


# ---------- 211 đến 230 ----------
@pytest.mark.parametrize("say,done", [
    ("chuyển cửa sổ này sang màn hình phụ", ["focus 1", "win+shift+right"]),
    ("đưa cửa sổ sang màn hình bên trái", ["focus 1", "win+shift+left"]),
    ("chuyển sang gõ tiếng Anh", ["win+space"]),
    ("bật bàn phím ảo", ["win+ctrl+o"]),
])
def test_keys(desk, say, done, monkeypatch):
    monkeypatch.setattr(screens, "_running", lambda: ["explorer.exe"])
    said(desk, say)
    assert desk.done == done


def test_vietnamese_keyboard_and_screens(shell, monkeypatch):
    monkeypatch.setattr(screens, "_running", lambda: ["unikeynt.exe"])
    said(shell, "tắt bộ gõ tiếng Việt")
    assert shell.done == ["ctrl+shift"]
    said(shell, "nhân bản màn hình")
    assert shell.ran[-1][:2] == ["DisplaySwitch.exe", "/clone"]
    undo(shell)
    assert shell.ran[-1][:2] == ["DisplaySwitch.exe", "/internal"]


def test_slides(desk):
    assert "Không thấy PowerPoint" in said(desk, "bôi đen màn chiếu")
    desk.windows.append(windows.Window(7, "Kế hoạch - PowerPoint", "powerpnt.exe"))
    said(desk, "trình chiếu từ trang hiện tại")
    said(desk, "bôi đen màn chiếu")
    assert desk.done == ["focus 7", "shift+f5", "focus 7", "b"]


def test_talk_timer_and_shortcuts(desk):
    assert "15 phút" in said(desk, "đếm ngược thuyết trình 15 phút")
    assert desk.store and desk.timers.state()["items"][0]["label"] == "Thuyết trình"
    assert said(desk, "bảng phím tắt").startswith("Phím tắt hay dùng của Word:\nCtrl + B in đậm\nCtrl + H")
    desk.windows = [WEB]
    assert "của Chrome" in said(desk, "bảng phím tắt")
    desk.windows = [BOX]
    assert "Alt + ↑ lên thư mục cha" in said(desk, "bảng phím tắt")


def test_window_layout_comes_back(desk, monkeypatch):
    places = {w.handle: {"show": 1, "rect": [w.handle, 0, 500, 400]} for w in desk.windows}
    monkeypatch.setattr(windows, "where", lambda w: dict(places[w.handle]))
    monkeypatch.setattr(windows, "put", lambda w, p: places.__setitem__(w.handle, {"show": p["show"], "rect": p["rect"]}))
    assert "chưa lưu bố cục" in said(desk, "khôi phục bố cục cửa sổ 2 màn hình")
    assert "3 cửa sổ" in said(desk, "lưu bố cục cửa sổ")
    places[1]["rect"] = [900, 900, 1000, 1000]
    desk.windows = [DOC, SHEET]
    assert said(desk, "khôi phục bố cục cửa sổ 2 màn hình") == "Đã xếp lại 2 cửa sổ. Còn 1 cửa sổ trong bố cục hiện không mở."
    assert places[1]["rect"] == [1, 0, 500, 400]
    undo(desk)
    assert places[1]["rect"] == [900, 900, 1000, 1000]


def test_mouse_settings_are_given_back(desk, monkeypatch):
    now = {"speed": 14, "lock": False}
    monkeypatch.setattr(windows, "pointer_speed", lambda v=None: (now["speed"], v is not None and now.update(speed=v))[0])
    monkeypatch.setattr(windows, "click_lock", lambda v=None: (now["lock"], v is not None and now.update(lock=v))[0])
    monkeypatch.setattr(windows, "center_mouse", lambda: desk.done.append("giữa"))
    said(desk, "giảm tốc độ con trỏ chuột")
    said(desk, "bật khóa chuột")
    assert now == {"speed": 5, "lock": True}
    undo(desk)
    undo(desk)
    assert now == {"speed": 14, "lock": False}
    said(desk, "tìm con trỏ chuột")
    assert desk.done == ["giữa"]


def test_auto_scroll_stops(desk, monkeypatch):
    class Fake(windows.Scroller):
        def run(self):
            self.done.wait(5)
    monkeypatch.setattr(windows, "Scroller", Fake)
    monkeypatch.setattr(windows, "center_mouse", lambda: None)
    assert "không cuộn trang nào" in said(desk, "dừng tự cuộn")
    said(desk, "tự cuộn trang")
    held = screens._scroller
    assert held.is_alive() and said(desk, "dừng tự cuộn") == "Đã dừng tự cuộn."
    held.join(1)
    assert not held.is_alive()


# ---------- 231 đến 240: tệp ----------
def test_recent_and_twin_files(desk):
    docs_, down = desk.home / "Documents", desk.home / "Downloads"
    touch(docs_ / "mới.txt")
    touch(docs_ / "con" / "vừa.txt", 3)
    touch(docs_ / "cũ.txt", 30)
    assert said(desk, "tìm tệp sửa đổi trong 24 giờ qua").startswith("2 tệp thay đổi trong 24 giờ qua, mới nhất đứng đầu:\n1. ")
    touch(down / "a.bin", body=b"1" * 2000)
    touch(down / "sâu" / "b.bin", body=b"1" * 2000)
    touch(down / "c.bin", body=b"2" * 2000)
    desk.show(down)
    answer = said(desk, "tìm file trùng lặp")
    assert "1 nhóm" in answer and "a.bin" in answer and "b.bin" in answer and "c.bin" not in answer


def test_spare_copy_and_read_only(desk):
    file = touch(desk.home / "Documents" / "hợp đồng.txt")
    desk.show(file.parent, file)
    said(desk, "tạo bản sao dự phòng cho tệp này")
    assert len(list(file.parent.glob("hợp đồng (dự phòng *).txt"))) == 1
    undo(desk)
    assert len(list(file.parent.iterdir())) == 1
    said(desk, "khóa chỉ đọc cho tệp này")
    assert not file.stat().st_mode & 0o222
    undo(desk)
    assert file.stat().st_mode & 0o200


def test_screenshots_by_month(desk):
    shots = desk.home / "Pictures" / "Screenshots"
    old, new = touch(shots / "a.png", 24 * 70), touch(shots / "b.png", 1)
    assert "1 ảnh chụp màn hình cũ hơn 30 ngày" in said(desk, "tìm ảnh chụp màn hình cũ hơn 30 ngày")
    assert "2 ảnh" in decide(desk, "chuyển ảnh chụp màn hình vào thư mục theo tháng")[0]
    assert not old.exists() and not new.exists() and len(list(shots.glob("20??-??/*.png"))) == 2
    undo(desk)
    assert sorted(p.name for p in shots.iterdir()) == ["a.png", "b.png"]


def test_tree_empty_folders_and_extensions(desk):
    root = desk.home / "Documents" / "dự án"
    for name in ("a10.jpeg", "a2.jpeg", "con/x.txt"):
        touch(root / name)
    (root / "rỗng" / "trong").mkdir(parents=True)
    desk.show(root)
    said(desk, "chép cây thư mục")
    assert desk.clip[0] == "dự án\n├── con/\n│   └── x.txt\n├── rỗng/\n│   └── trong/\n├── a2.jpeg\n└── a10.jpeg"
    assert "2 thư mục" in decide(desk, "xóa thư mục rỗng trong dự án")[0]
    assert not (root / "rỗng").exists() and (root / "con").exists()
    undo(desk)
    assert (root / "rỗng" / "trong").is_dir()
    assert "Chỉ đổi tên" in decide(desk, "đổi đuôi jpeg thành jpg")[0]
    assert sorted(p.name for p in root.glob("*.jpg")) == ["a10.jpg", "a2.jpg"]
    undo(desk)
    assert not list(root.glob("*.jpg"))


def test_usb_copy_takes_only_what_changed(desk, monkeypatch):
    usb, source = desk.home / "USB", desk.home / "Documents" / "việc"
    usb.mkdir()
    touch(source / "một.txt", 5)
    touch(source / "con" / "hai.txt", 5)
    desk.show(source)
    monkeypatch.setattr(windows, "usb_drives", lambda: [])
    assert "Không thấy USB" in said(desk, "sao lưu thư mục này sang USB")
    monkeypatch.setattr(windows, "usb_drives", lambda: [usb])
    assert "2 tệp" in decide(desk, "sao lưu thư mục này sang USB")[0]
    assert (usb / "Sao lưu GlassAgent" / "việc" / "con" / "hai.txt").read_bytes() == b"x"
    assert "giống hệt" in said(desk, "sao lưu thư mục này sang USB")
    touch(source / "một.txt", 1, b"moi")
    assert "Chép 1 tệp" in decide(desk, "sao lưu thư mục này sang USB")[0]


def test_newest_download_never_runs_a_program(desk):
    down = desk.home / "Downloads"
    touch(down / "đang tải.crdownload")
    touch(down / "bảng giá.pdf", 1)
    os.utime(touch(down / "cài đặt.exe", 2), (1, 1))
    (down / "bảng giá.pdf").unlink()  # giờ tạo tệp trên Linux không giả được nên thử từng tệp một
    assert "không tự mở" in said(desk, "mở file vừa tải về") and desk.done == [str(down)]
    (down / "cài đặt.exe").unlink()
    touch(down / "bảng giá.pdf")
    said(desk, "mở file vừa tải về")
    assert desk.done[-1].endswith("bảng giá.pdf")


# ---------- 241 đến 260 ----------
def test_clipboard_lists(desk):
    desk.clip[0] = "gửi an@a.vn, AN@a.vn và b@b.vn"
    assert "2 địa chỉ email" in said(desk, "lấy hết email trong đoạn vừa copy") and desk.clip[0] == "an@a.vn\nb@b.vn"
    undo(desk)
    assert desk.clip[0].startswith("gửi an@a.vn")
    assert "không có số điện thoại" in said(desk, "lọc số điện thoại trong đoạn này")
    desk.clip[0] = "một\nhai"
    said(desk, "thêm TODO vào đầu mỗi dòng")
    assert desk.clip[0] == "TODO một\nTODO hai"
    desk.clip[0] = "Tên\tGiá\nBút|chì\t5"
    said(desk, "đổi bảng excel sang markdown")
    assert desk.clip[0] == "| Tên | Giá |\n| --- | --- |\n| Bút\\|chì | 5 |"
    desk.clip[0] = "chỉ chữ"
    assert "không phải bảng" in said(desk, "đổi bảng excel sang markdown")


def test_compare_last_two_copies(desk):
    clips = desk._local.ctx.clips if hasattr(desk, "_local") else next(v for v in vars(desk).values() if hasattr(v, "ctx")).ctx.clips
    assert "cần hai đoạn" in said(desk, "so sánh 2 đoạn vừa copy")
    clips.add("một\nhai\nba")
    clips.add("một\nhai rưỡi\nba")
    assert said(desk, "so sánh 2 đoạn vừa copy").endswith("bỏ 1 dòng và thêm 1 dòng:\nBỏ: hai\nThêm: hai rưỡi")


def test_everyday_sums(desk):
    assert "#FF8800" in said(desk, "đổi màu 255, 136, 0 sang hex")
    assert "16:9" in said(desk, "tính tỷ lệ khung hình 1920x1080")
    assert "1,5 rem" in said(desk, "24px sang rem") and "24 px" in said(desk, "1,5 rem bằng bao nhiêu px")
    desk.clip[0] = "1.000\n2.500đ"
    assert "tổng 3.500" in said(desk, "tính tổng các số vừa copy")
    desk.clip[0] = "1.250.000đ"
    said(desk, "đọc số tiền vừa copy thành chữ")
    assert desk.clip[0] == "Một triệu hai trăm năm mươi nghìn đồng"


# ---------- 261 đến 280: trang web ----------
@pytest.fixture
def web(desk, monkeypatch):
    """Chrome giả trả lời được các lệnh CDP mà nhóm này dùng."""
    fake = FakeChrome(["https://a.vn/x", "https://b.vn/", "https://c.vn/"])
    desk.sent, desk.at = [], 0
    for module in (browser, pages):
        monkeypatch.setattr(module, "tabs", lambda _ctx: ("http://127.0.0.1:9222", list(fake.tabs)))
    monkeypatch.setattr(browser.httpx, "Client", lambda **_kw: fake)
    page = base64.b64encode(b"noi dung").decode()
    answers = {"Page.printToPDF": {"data": page}, "Page.captureScreenshot": {"data": page}, "Page.getLayoutMetrics": {"cssContentSize": {"width": 800, "height": 20000}},
               "Network.getCookies": {"cookies": [{"name": "sid", "domain": ".a.vn", "path": "/"}]}}
    monkeypatch.setattr(pages, "_cdp", lambda _ctx, tab, method, params=None: desk.sent.append((tab["id"], method, params)) or answers.get(method, {}))

    def js(_ctx, tab, code):
        if "visibility" in code:
            return "visible" if fake.tabs.index(tab) == desk.at else "hidden"
        return {"0": 5 << 20, "1": 90 << 20}.get(tab["id"], 0)
    monkeypatch.setattr(pages, "_js", js)
    desk.web = fake
    return desk


def test_page_actions(web):
    assert "a.vn/x" not in said(web, "chép tiêu đề kèm link") and web.clip[0] == "[Trang 0](https://a.vn/x)"
    assert "3 tab" in said(web, "đang mở bao nhiêu tab") and "1. 90 MB: Trang [1]" in said(web, "tab nào ngốn ram nhất")
    folder = web.home / "Documents" / "GlassAgent"
    said(web, "lưu trang web này thành pdf")
    assert (folder / "Trang [0].pdf").read_bytes() == b"noi dung"
    undo(web)
    assert not (folder / "Trang [0].pdf").exists()
    assert "phần đầu" in said(web, "chụp toàn bộ trang web này")
    assert web.sent[-1][2]["clip"]["height"] == 16000
    assert said(web, "tìm tab b.vn") == "Đã chuyển tới tab \"Trang [1]\"."


def test_forget_one_site_asks_first(web):
    question, answer = decide(web, "xóa cookie của trang này", "deny")
    assert "a.vn" in question and "đăng xuất" in question and web.sent == []
    decide(web, "xóa cookie của trang này")
    assert [m for _, m, _ in web.sent] == ["Network.getCookies", "Network.deleteCookies", "Storage.clearDataForOrigin", "Page.reload"]
    assert web.sent[2][2]["origin"] == "https://a.vn"


def test_close_tabs_to_the_right(web, monkeypatch):
    monkeypatch.setattr(pages.time, "sleep", lambda _s: None)
    web.windows = [windows.Window(3, "Trang [0] - Google Chrome", "chrome.exe")]
    real = windows.press
    monkeypatch.setattr(windows, "press", lambda *k: (real(*k), setattr(web, "at", len(web.web.tabs) - 1)))
    first = pages._activate
    monkeypatch.setattr(pages, "_activate", lambda base, tab: setattr(web, "at", web.web.tabs.index(tab)))
    assert said(web, "đóng các tab bên phải") == "Đã đóng 2 tab bên phải."
    assert [t["url"] for t in web.web.tabs] == ["https://a.vn/x"] and first
    undo(web)
    assert [t["url"] for t in web.web.tabs] == ["https://a.vn/x", "https://b.vn/", "https://c.vn/"]


def test_mail_helpers(clock):
    said(clock, "chép lời chào đầu email")
    assert clock.clip[0].startswith("Chào buổi chiều")
    clock.clip[0] = "Chào anh, em gửi báo giá đính kèm ạ"
    assert "có nhắc tới tệp" in said(clock, "kiểm tra email nháp có quên đính kèm không")
    clock.clip[0] = "Mai gặp nhé"
    assert "không nhắc tới" in said(clock, "kiểm tra email nháp có quên đính kèm không")
    clock.clip[0] = "An <an@a.vn>, AN@a.vn; b@b.vn"
    assert "đã bỏ 1 địa chỉ trùng" in said(clock, "lọc email trùng trong dòng người nhận") and clock.clip[0] == "an@a.vn, b@b.vn"


# ---------- 281 đến 300 ----------
def test_meetings(clock):
    assert "chưa đọc được lịch" in said(clock, "vào cuộc họp tiếp theo")
    said(clock, "lưu link họp là https://meet.google.com/abc-defg-hij")
    said(clock, "vào cuộc họp tiếp theo")
    assert clock.done[-1] == "https://meet.google.com/abc-defg-hij"
    clock.timers.add("reminder", "Họp nhóm bán hàng", at=NOW.timestamp() + 5400)
    assert "1 giờ 30 phút nữa tới \"Họp nhóm bán hàng\"" in said(clock, "còn bao lâu nữa đến cuộc họp")
    said(clock, "đặt lịch tập trung 2 tiếng")
    assert clock.done[-1].endswith("dates=20261223T141500/20261223T161500")
    said(clock, "tạo biên bản họp hôm nay")
    path = Path(clock.done[-1])
    assert path.name == "Biên bản họp 2026-12-23 1407.md" and "23/12/2026" in path.read_text(encoding="utf-8")
    assert said(clock, "kiểm tra camera và micro") and next(e for e in clock.events[::-1] if e.get("show"))["show"] == {"what": "devices"}
    assert "ở Việt Nam" in said(clock, "3 giờ chiều New York là mấy giờ Việt Nam")


def test_next_slot():
    assert meetings.next_slot(NOW.replace(minute=45)) == NOW.replace(hour=15, minute=0)


def test_sound_devices(desk, monkeypatch):
    chosen, heard, music = [], [], {"spotify.exe": 80}
    mics = [windows.Output("a", "Micro trong", True), windows.Output("b", "Tai nghe", False)]
    monkeypatch.setattr(windows, "outputs", lambda flow=0: mics if flow else [])
    monkeypatch.setattr(windows, "use_output", chosen.append)
    monkeypatch.setattr(windows, "play_wav", heard.append)

    def volume(exes, level):
        old = {e: v for e, v in music.items() if e in exes}
        music.update({e: level for e in old})
        return old
    monkeypatch.setattr(windows, "app_volume", volume)
    monkeypatch.setattr(windows, "seek", lambda s: desk.done.append(s) or "Bài ca")
    assert "Tai nghe" in said(desk, "chuyển micro khác")
    undo(desk)
    assert chosen == ["b", "a"]
    said(desk, "giảm nhạc nền xuống 20%")
    assert music == {"spotify.exe": 20}
    undo(desk)
    assert music == {"spotify.exe": 80}
    assert said(desk, "tua lại") == "Đã tua lùi 15 giây trong \"Bài ca\"." and desk.done == [-15]
    said(desk, "thử loa trái phải")
    with wave.open(io.BytesIO(heard[0])) as wav:
        assert (wav.getnchannels(), wav.getframerate()) == (2, 22050)
        first = wav.readframes(2000)
    assert any(first[0::4]) and not any(first[2::4]) and not any(first[3::4])


# ---------- 301 đến 310 ----------
@pytest.mark.parametrize("say,name,parts", [
    ("đổi video này sang dọc có nền mờ", "phim dọc nền mờ.mp4", ["boxblur", "scale=1080:1920"]),
    ("đổi video này sang gif", "phim.gif", ["-t 5", "palettegen"]),
    ("xoay video này", "phim đã xoay.mp4", ["transpose=1"]),
    ("xoay video sang trái", "phim đã xoay.mp4", ["transpose=2"]),
])
def test_more_video_commands(desk, film, say, name, parts):  # noqa: F811
    answer = work(desk, say)
    line = " ".join(desk.calls[-1])
    assert finished(desk)["ok"] and film.with_name(name).exists() and all(p in line for p in parts), (answer, line)
    undo(desk)
    assert not film.with_name(name).exists()


def test_video_limits(desk, film):  # noqa: F811
    assert "không cần giảm" in work(desk, "giảm video 4k xuống 1080p")
    assert "ngắn" in work(desk, "đảo ngược video này")
    assert "1920x1080" in work(desk, "xem thông số video này") and "aac" in work(desk, "xem thông số video này")
    assert "Không thấy tệp phụ đề" in work(desk, "chèn phụ đề vào video này")


@pytest.mark.skipif(not HAS_FFMPEG, reason="máy không có FFmpeg")
def test_real_clips(desk):
    folder = desk.home / "Downloads"
    clip = make_clip(folder / "mẫu.mp4", 5)
    Image.new("RGB", (301, 201), "blue").save(folder / "bìa.png")
    (folder / "mẫu.srt").write_text("1\n00:00:00,000 --> 00:00:03,000\nXin chào\n", encoding="utf-16")
    desk.show(folder, clip)
    for say, name, size in (("đổi video này sang dọc có nền mờ", "mẫu dọc nền mờ.mp4", (1080, 1920)), ("xoay video này", "mẫu đã xoay.mp4", (180, 320)),
                            ("đảo ngược video này", "mẫu ngược.mp4", (320, 180)), ("chèn phụ đề vào video này", "mẫu có phụ đề.mp4", (320, 180))):
        answer = work(desk, say)
        assert finished(desk)["ok"], answer
        made = video.look(folder / name)
        assert (made.width, made.height) == size and 4.8 <= made.seconds <= 5.3 and made.audio
    work(desk, "đổi video này sang gif")
    assert Image.open(folder / "mẫu.gif").n_frames > 40
    answer = work(desk, "chia video này thành các đoạn 2 giây")
    assert "3 đoạn" in answer, answer
    assert [round(video.look(p).seconds) for p in sorted((folder / "mẫu chia đoạn").iterdir())] == [2, 2, 1]
    desk.show(folder, clip, folder / "bìa.png")
    answer = work(desk, "chèn logo vào các video này")
    assert (folder / "Video có logo" / "mẫu.mp4").exists(), answer
    undo(desk)
    assert not (folder / "Video có logo").exists()


@pytest.mark.skipif(not HAS_FFMPEG, reason="máy không có FFmpeg")
def test_real_sounds(desk):
    folder = desk.home / "Downloads"
    rate, frames = 8000, b""
    for loud, seconds in ((0, 2), (1, 1), (0, 2)):
        frames += b"".join((12000 * loud * (1 if i // 10 % 2 else -1)).to_bytes(2, "little", signed=True) for i in range(rate * seconds))
    with wave.open(str(folder / "Ghi âm 1.wav"), "wb") as wav:
        wav.setparams((1, 2, rate, 0, "NONE", ""))
        wav.writeframes(frames)
    Image.new("RGB", (301, 201), "blue").save(folder / "bìa.png")
    desk.show(folder, folder / "Ghi âm 1.wav")
    answer = work(desk, "cắt khoảng lặng đầu và cuối bản ghi âm")
    assert 1 <= video.look(folder / "Ghi âm 1 gọn.wav").seconds < 2, answer
    work(desk, "đổi file ghi âm này sang mp3")
    assert video.look(folder / "Ghi âm 1.mp3").audio == "mp3"
    desk.show(folder, folder / "Ghi âm 1.wav", folder / "bìa.png")
    work(desk, "tạo video từ ảnh và nhạc")
    made = video.look(folder / "Ghi âm 1 video.mp4")
    assert (made.width, made.height) == (300, 200) and 4.8 <= made.seconds <= 5.3 and made.audio == "aac"


# ---------- 311 đến 320: ảnh ----------
def picture(path, size=(400, 300), color="white", box=None):
    image = Image.new("RGB", size, color)
    if box:
        image.paste("red", box)
    image.save(path, quality=100) if path.suffix == ".jpg" else image.save(path)
    return path


def test_picture_tools(desk):
    folder = desk.home / "Pictures"
    framed = picture(folder / "khung.png", color="black", box=(50, 40, 350, 260))
    desk.show(folder, framed)
    said(desk, "cắt viền đen quanh ảnh")
    assert Image.open(folder / "khung đã cắt viền.png").size == (300, 220)
    undo(desk)
    assert not (folder / "khung đã cắt viền.png").exists()
    said(desk, "bo góc và đổ bóng cho ảnh này")
    card = Image.open(folder / "khung bo góc.png")
    assert card.mode == "RGBA" and card.getpixel((0, 0))[3] == 0 and card.width > 400
    assert "#FF0000" in said(desk, "lấy bảng màu từ ảnh này") and desk.clip[0] == "#FF0000, #000000"
    assert "400 x 300" in said(desk, "xem kích thước ảnh vừa copy")
    second = picture(folder / "sau.png", (200, 100), "blue")
    desk.show(folder, framed, second)
    said(desk, "ghép 2 ảnh trước và sau")
    pair = Image.open(next(folder.glob("Trước và sau*.jpg")))
    assert pair.height == 100 and pair.width == 133 + 200 + 6
    said(desk, "tạo ảnh nền màu #1A73E8")
    made = Image.open(desk.home / "Documents" / "GlassAgent" / "Nền 1A73E8.png")
    assert made.size == (1920, 1080) and made.getpixel((5, 5)) == (26, 115, 232)


def test_scan_makes_the_paper_white():
    page = Image.linear_gradient("L").resize((400, 400)).point(lambda v: 120 + v // 3).convert("RGB")  # giấy tối dần về một phía
    page.paste((30, 30, 30), (100, 100, 108, 300))
    out = pictures.scanned(page).convert("L")
    assert min(out.getpixel(at) for at in ((20, 20), (380, 20), (20, 380), (380, 380))) > 240
    assert out.getpixel((104, 200)) < 60


def test_lighter_jpg_and_heic(desk, monkeypatch):
    folder = desk.home / "Pictures"
    Image.effect_noise((600, 400), 80).convert("RGB").save(folder / "to.jpg", quality=98)
    desk.show(folder, folder / "to.jpg")
    assert "Đã nén 1 ảnh" in said(desk, "nén ảnh jpg hàng loạt")
    small = folder / "Ảnh nén" / "to.jpg"
    assert small.stat().st_size < (folder / "to.jpg").stat().st_size / 2 and Image.open(small).size == (600, 400)
    desk.show(small.parent, small)
    assert "nhẹ sẵn" in said(desk, "nén ảnh jpg hàng loạt") and len(list(small.parent.iterdir())) == 1
    touch(folder / "IMG_1.HEIC")
    desk.show(folder, folder / "IMG_1.HEIC")
    monkeypatch.setattr(windows, "heic_to_jpg", lambda _a, b: b.write_bytes(b"jpg"))
    work(desk, "đổi ảnh heic sang jpg")
    assert (folder / "Ảnh JPG từ HEIC" / "IMG_1.jpg").exists()
    undo(desk)

    def missing(_a, _b):
        raise OSError("không có bộ giải mã")
    monkeypatch.setattr(windows, "heic_to_jpg", missing)
    assert "HEIF Image Extensions" in work(desk, "đổi ảnh heic sang jpg") and not (folder / "Ảnh JPG từ HEIC").exists()


# ---------- 321 đến 330: ghi chú ----------
def test_notes(clock, monkeypatch):
    assert "chưa có ghi chú" in said(clock, "mở ghi chú gần nhất")
    said(clock, "thêm vào ghi chú hôm nay gọi khách lúc 3h, hỏi giá")
    path = clock.home / "Documents" / "GlassAgent" / "Ghi chú" / "2026-12-23.md"
    assert path.read_text(encoding="utf-8") == "# Ghi chú 23/12/2026\n\n- 14:07 gọi khách lúc 3h, hỏi giá\n"
    with path.open("a", encoding="utf-8") as note:
        note.write("- [ ] gửi báo giá\n- [x] in hợp đồng\n")
    assert "gửi báo giá (2026-12-23)" in said(clock, "xem việc chưa xong trong ghi chú") and "in hợp đồng" not in said(clock, "xem việc chưa xong trong ghi chú")
    assert "Có 1 chỗ" in said(clock, "tìm báo giá trong ghi chú")
    said(clock, "gắn thẻ quan trọng cho ghi chú này")
    assert path.read_text(encoding="utf-8").endswith("\n#quan-trong\n")
    undo(clock)
    assert "quan-trong" not in path.read_text(encoding="utf-8")
    said(clock, "tạo ghi chú hôm nay")
    assert clock.done == [str(path)]
    monkeypatch.setattr(docs, "print_page", lambda page, target: target.write_text(page, encoding="utf-8"))
    said(clock, "xuất ghi chú sang pdf")
    assert "<h1>Ghi chú 23/12/2026</h1>" in path.with_suffix(".pdf").read_text(encoding="utf-8")
    said(clock, "sao lưu thư mục ghi chú")
    assert zipfile.ZipFile(next(clock.home.glob("Documents/GlassAgent/*.zip"))).namelist() == ["Ghi chú/2026-12-23.md"]


def test_pinned_note(desk):
    said(desk, "ghim ghi chú Gọi cho kho lên mini-bar")
    assert desk.store.config["settings"]["mini_note"] == "Gọi cho kho" and any(e["type"] == "config" or "config" in e for e in desk.events)
    said(desk, "bỏ ghim ghi chú")
    assert desk.store.config["settings"]["mini_note"] == ""


# ---------- 331 đến 350: thu chi, mua sắm ----------
def test_money_in_and_out(clock):
    book = clock.home / "Documents" / "GlassAgent"
    said(clock, "thu 5 triệu từ khách Lan")
    said(clock, "ghi chi tiêu 50k ăn trưa")
    said(clock, "ghi chi tiêu 200k đổ xăng")
    assert "còn dư 4.750.000đ" in said(clock, "tháng này thu bao nhiêu")
    assert "1. Đi lại: 200.000đ (80%)" in said(clock, "chi tiêu tháng này theo nhóm")
    assert "chưa đặt" in said(clock, "ngân sách tuần này còn bao nhiêu")
    said(clock, "đặt ngân sách tuần 500k")
    assert "bằng 50% ngân sách 500.000đ. Còn 250.000đ cho 5 ngày" in said(clock, "ngân sách tuần này còn bao nhiêu")
    said(clock, "xuất chi tiêu tháng này ra csv")
    lines = (book / "Thu chi 2026-12.csv").read_text(encoding="utf-8-sig").splitlines()
    assert lines[0] == "Ngày,Giờ,Loại,Nội dung,Nhóm,Số tiền" and len(lines) == 4
    before = (book / "Chi tiêu.csv").read_bytes()
    assert "đổ xăng" in said(clock, "xóa khoản chi vừa ghi").lower()
    assert "xăng" not in (book / "Chi tiêu.csv").read_text(encoding="utf-8").lower()
    undo(clock)
    assert (book / "Chi tiêu.csv").read_bytes() == before


def test_rates_are_dated_and_never_guessed(clock):
    assert "chưa lưu tỷ giá" in said(clock, "100 đô bằng bao nhiêu tiền việt") and "google" in clock.done[-1]
    said(clock, "lưu tỷ giá usd là 26.300")
    assert said(clock, "100 đô bằng bao nhiêu tiền việt") == "100 USD = 2.630.000đ, theo tỷ giá 26.300đ bạn lưu ngày 23/12/2026."
    assert "1 USD = 26.300đ" in said(clock, "xem tỷ giá")


def test_monthly_bill(clock):
    clock.now = dt.datetime.now()
    said(clock, "nhắc đóng tiền điện ngày 10 hằng tháng")
    item, = clock.timers.state()["items"]
    at = dt.datetime.fromtimestamp(item["at"] / 1000)
    assert (at.day, at.hour) == (10, 9) and at > clock.now and item["label"] == "Đóng tiền điện"
    said(clock, "bỏ nhắc đóng tiền điện")
    assert clock.timers.state()["items"] == []


@pytest.mark.parametrize("day,now,next_", [(10, "2026-12-23T10:00", "2027-01-10T09:00"), (31, "2027-02-01T10:00", "2027-02-28T09:00"), (23, "2026-12-23T08:00", "2026-12-23T09:00")])
def test_monthly_day(day, now, next_):
    now = dt.datetime.fromisoformat(now)
    at = timers.monthly(day, now.replace(hour=9, minute=0).timestamp(), now.timestamp())
    assert dt.datetime.fromtimestamp(at) == dt.datetime.fromisoformat(next_)


def test_packing_and_shopping(clock):
    assert "Đồ đi công tác" in said(clock, "xem danh sách đồ đi công tác")
    said(clock, "đã xếp quần áo vào vali")
    said(clock, "hoàn tác")
    assert "(đã xếp)" not in said(clock, "xem danh sách đồ đi công tác")
    said(clock, "thêm sạc dự phòng vào đồ đi công tác")
    said(clock, "thêm sữa vào danh sách mua")
    assert "Đã chép 1 món" in said(clock, "chép danh sách cần mua") and clock.clip[0].lower() == "cần mua:\n- sữa"
    assert "Gói 1 kg rẻ hơn 11,1%" in said(clock, "so sánh 45k 500g với 80k 1kg")
    said(clock, "nhắc kiểm tra hạn bảo hành sau 7 ngày")
    at = dt.datetime.fromtimestamp(clock.timers.state()["items"][0]["at"] / 1000)
    assert (at.date() - NOW.date()).days == 7 and at.hour == 9
    bill = picture(clock.home / "Pictures" / "hóa đơn.jpg")
    clock.show(bill.parent, bill)
    said(clock, "lưu hóa đơn bảo hành máy giặt")
    assert (clock.home / "Documents" / "GlassAgent" / "Bảo hành" / "2026-12-23 máy giặt.jpg").exists() and bill.exists()


@pytest.mark.parametrize("copied,carrier", [("Mã: SPXVN012345678901", True), ("xin chào các bạn", False)])
def test_parcel(desk, copied, carrier):
    desk.clip[0] = copied
    answer = said(desk, "tra vận đơn vừa copy")
    assert ("SPXVN012345678901" in answer and "google.com/search" in desk.done[-1]) if carrier else "không có mã vận đơn" in answer
    assert bool(purse.parcel(copied)) is carrier


# ---------- hàm dùng chung ----------
def test_saved_things(desk):
    assert "Bạn gõ một lần, ví dụ:" in said(desk, "chép chữ ký email")
    said(desk, "lưu chữ ký là Lê Quýt, Xưởng Mộc. ĐT: 0901 234 567")
    said(desk, "chép chữ ký email")
    assert desk.clip[0] == "Lê Quýt, Xưởng Mộc. ĐT: 0901 234 567"
    said(desk, "lưu playlist là https://open.spotify.com/playlist/abc")
    said(desk, "mở playlist tập trung")
    assert desk.done == ["https://open.spotify.com/playlist/abc"]


def test_steps_and_delayed_steps(desk, monkeypatch):
    monkeypatch.setattr(windows, "mute_apps", lambda exes, muted: set(exes))
    said(desk, "tự tắt nhạc sau 30 phút")
    item, = desk.timers.state()["items"]
    assert item["kind"] == "later"
    with pytest.raises(ValueError):
        common.step("làm việc không có thật")
    for entry in router.RULES["actions"]:
        for rule in entry["rules"]:
            data = router.split(entry, rule, "pc")[0]
            for phrase in [*data.get("do", "").split(";"), data.get("then", "")]:
                if phrase.strip() and "pc" in rule.get("on", entry["on"]):
                    common.step(phrase.strip().replace("{len}", "20 phút").replace("{time}", "06:30"))


def test_clean_name():
    assert folders.clean_name('a/b:c*?"<>|. ') == "a b c"


def test_later_says_when(clock):
    assert said(clock, "chụp màn hình sau 3 giây") == "3 giây nữa mình chụp màn hình."
