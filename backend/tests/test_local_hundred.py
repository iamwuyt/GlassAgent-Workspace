"""Nhóm 2, 3, 4, 6, 7, 8 và 10 của bộ lệnh tại máy: làm đúng việc, hỏi trước việc Tầng Cam, hoàn tác được."""
import asyncio
import base64
import io
import json
import os
import sys
import time
import zipfile
from pathlib import Path

import pytest
from PIL import Image
from test_local_actions import FakeSpeaker, ask, pc  # noqa: F401  dùng lại máy giả

import mobile_bridge
import run_log
from local_actions import browser, files, macros, media, registry, router, text, windows

DATA = json.loads((Path(__file__).with_name("local_phrases.json")).read_text(encoding="utf-8"))
DOC, SHEET, WEB, BOX = (windows.Window(i, title, exe) for i, (title, exe) in enumerate(
    [("Báo cáo.docx - Word", "winword.exe"), ("Sổ tính - Excel", "excel.exe"), ("Trang chủ - Chrome", "chrome.exe"), ("Ảnh", "explorer.exe")], 1))


@pytest.fixture
def desk(pc, tmp_path, monkeypatch):  # noqa: F811
    """Máy giả có cửa sổ, thư mục và clipboard."""
    pc.windows, pc.clip, pc.open_folder = [DOC, SHEET, WEB], [""], None
    log = pc.done.append
    for key in ("APPDATA", "LOCALAPPDATA"):  # thư mục thử không nằm trong vùng của phần mềm
        monkeypatch.setenv(key, str(tmp_path / "AppData"))
    for name in ("Downloads", "Documents", "Pictures", "Desktop"):
        (tmp_path / name).mkdir()
    pc.home = tmp_path
    monkeypatch.setattr(windows, "folder", lambda name: tmp_path / windows.FOLDERS[name][1])
    monkeypatch.setattr(windows, "app_windows", lambda: list(pc.windows))
    monkeypatch.setattr(windows, "show_window", lambda w, how: log(f"{how} {w.handle}"))
    monkeypatch.setattr(windows, "focus", lambda w: log(f"focus {w.handle}"))
    monkeypatch.setattr(windows, "side_by_side", lambda a, b: log(f"split {a.handle} {b.handle}") or (lambda: log("unsplit")))
    monkeypatch.setattr(windows, "keep_on_top", lambda w, on: log(f"top {w.handle} {on}"))
    monkeypatch.setattr(windows, "hide_taskbar", lambda hide: log(f"hide {hide}") or False)
    monkeypatch.setattr(windows, "screen_off", lambda: log("screen off"))
    monkeypatch.setattr(windows, "need_windows", lambda: None)
    monkeypatch.setattr(windows, "restart_explorer", lambda: log("explorer"))
    monkeypatch.setattr(windows, "recycle_bin", lambda: (3, 2048))
    monkeypatch.setattr(windows, "empty_recycle_bin", lambda: log("emptied"))
    monkeypatch.setattr(windows, "read_clipboard", lambda: pc.clip[0])
    monkeypatch.setattr(windows, "write_clipboard", lambda t: pc.clip.__setitem__(0, t))
    monkeypatch.setattr(windows, "Microphone", type("FakeMic", (FakeSpeaker,), {}))
    monkeypatch.setattr(windows, "explorer_folders", lambda: [pc.open_folder] if pc.open_folder else [])

    def show(folder, *chosen):
        pc.open_folder = {"handle": 4, "folder": str(folder), "items": [str(p) for p in chosen]}
    pc.show = show
    return pc


def said(desk, text_, **kw):
    return ask(desk, text_, **kw)["messages"][-1]["content"]


def decide(desk, text_, decision="allow_once", by_stop=False):
    """Ra một lệnh Tầng Cam rồi trả lời thẻ hỏi duyệt. Trả về (câu hỏi, câu trả lời cuối)."""
    sid = desk.store.create_session()["id"]

    async def main():
        await desk.start_run(sid, text_, desk.emit)
        state = desk.get_state()
        assert state["status"] == "awaiting_approval" and state["runs"][0]["chat_mode"] == "local"
        assert len(desk.store.get_session(sid)["messages"]) == 1  # chưa làm gì, chưa trả lời
        question = desk.events[-1]
        assert question["type"] == "approval_required" and question["session_id"] == sid
        assert "đang chạy dở" in desk.busy_reason(sid)
        assert desk.busy_reason("phiên khác") == ""  # không giữ chuột nên Agent vẫn chạy được
        if by_stop:
            await desk.stop("dừng", sid)
        else:
            desk.resolve_approval(decision, sid)
        for _ in range(200):
            await asyncio.sleep(0.01)
            if desk.events[-1]["type"] == "run_finished":
                break
        assert desk.get_state()["status"] == "idle"
        return question["description"]
    question = asyncio.run(main())
    return question, desk.store.get_session(sid)["messages"][-1]["content"]


# ---------- cửa sổ ----------
@pytest.mark.parametrize("say,done,back", [
    ("chia đôi màn hình", ["split 1 2"], ["unsplit"]),
    ("về desktop", ["win+d"], ["win+d"]),
    ("ghim cửa sổ này", ["top 1 True"], ["top 1 False"]),
    ("ẩn taskbar", ["hide True"], ["hide False"]),
    ("chuyển desktop bên trái", ["win+ctrl+left"], ["win+ctrl+right"]),
    ("phóng to cửa sổ", ["max 1"], ["restore 1"]),
    ("thu nhỏ các cửa sổ khác", ["min 2", "min 3"], ["restore 3", "restore 2", "focus 1"]),
])
def test_windows_and_undo(desk, say, done, back):
    said(desk, say)
    assert desk.done == done
    desk.done.clear()
    assert said(desk, "hoàn tác").startswith("Đã hoàn tác: ")
    assert desk.done == back


def test_nothing_to_split(desk):
    desk.windows = [DOC]
    assert "ít nhất hai cửa sổ" in said(desk, "chia đôi màn hình")
    assert desk.events[-1]["ok"] is False


# ---------- hỏi duyệt Tầng Cam ----------
def test_orange_waits_for_yes(desk):
    question, answer = decide(desk, "dọn sạch thùng rác")
    assert "3 mục" in question and "không hoàn tác được" in question
    assert desk.done == ["emptied"] and answer == "Đã dọn Thùng rác, lấy lại 2 KB."
    sid = desk.events[-1]["session_id"]
    assert run_log.read(sid)[1]["tier"] == "orange"


@pytest.mark.parametrize("how", [{"decision": "deny"}, {"by_stop": True}])
def test_orange_does_nothing_without_yes(desk, how):
    _, answer = decide(desk, "dọn sạch thùng rác", **how)
    assert desk.done == [] and "chưa làm gì cả" in answer


def test_orange_runs_at_once_when_the_switch_is_off(desk):
    desk.store.update_settings({"orange_ask": False})
    said(desk, "dọn sạch thùng rác")
    assert desk.done == ["emptied"]


def test_no_question_when_there_is_nothing_to_do(desk, monkeypatch):
    monkeypatch.setattr(windows, "recycle_bin", lambda: (0, 0))
    assert said(desk, "dọn sạch thùng rác") == "Thùng rác đang trống."


def test_restart_explorer_asks_first(desk):
    question, _ = decide(desk, "khởi động lại explorer")
    assert "đóng lại" in question and desk.done == ["explorer"]


# ---------- tệp ----------
def test_tidy_downloads_and_put_everything_back(desk):
    box = desk.home / "Downloads"
    for name in ("a.JPG", "b.pdf", "c.zip", "d.crdownload", "e.lạ", ".ẩn.png"):
        (box / name).write_text(name, encoding="utf-8")
    (box / "Ảnh").mkdir()
    (box / "Ảnh" / "a.JPG").write_text("ảnh cũ", encoding="utf-8")
    before = {p.relative_to(box).as_posix(): p.read_bytes() for p in box.rglob("*") if p.is_file()}
    question, answer = decide(desk, "gom gọn downloads")
    assert "Chuyển 3 tệp" in question and "Không xóa" in question and "3 tệp" in answer
    assert (box / "Ảnh" / "a.JPG").read_text(encoding="utf-8") == "ảnh cũ"  # không ghi đè
    assert (box / "Ảnh" / "a (2).JPG").exists() and (box / "Tài liệu" / "b.pdf").exists() and (box / "d.crdownload").exists()
    said(desk, "hoàn tác")
    assert {p.relative_to(box).as_posix(): p.read_bytes() for p in box.rglob("*") if p.is_file()} == before
    assert sorted(p.name for p in box.iterdir() if p.is_dir()) == ["Ảnh"]


def test_rename_with_date(desk):
    folder = desk.home / "Pictures"
    for name in ("a.jpg", "b.jpg", "2025-01-02 c.jpg"):
        (folder / name).write_text("x")
        os.utime(folder / name, (1_766_000_000, 1_766_000_000))
    assert "File Explorer" in said(desk, "đổi tên hàng loạt")  # chưa mở thư mục nào
    desk.show(folder)
    day = time.strftime("%Y-%m-%d", time.localtime(1_766_000_000))
    question, _ = decide(desk, "đổi tên hàng loạt")
    assert "2 tệp" in question and f"{day} a.jpg" in question
    assert sorted(p.name for p in folder.iterdir()) == ["2025-01-02 c.jpg", f"{day} a.jpg", f"{day} b.jpg"]
    said(desk, "hoàn tác")
    assert sorted(p.name for p in folder.iterdir()) == ["2025-01-02 c.jpg", "a.jpg", "b.jpg"]


def test_system_folders_are_never_renamed(desk, monkeypatch):
    monkeypatch.setenv("ProgramFiles", str(desk.home / "Pictures"))
    (desk.home / "Pictures" / "App").mkdir()
    desk.show(desk.home / "Pictures" / "App")
    assert "thư mục của Windows" in said(desk, "đổi tên hàng loạt")


def test_zip_and_unzip(desk):
    folder = desk.home / "Documents" / "Dự án"
    (folder / "con").mkdir(parents=True)
    (folder / "một.txt").write_text("1")
    (folder / "con" / "hai.txt").write_text("2")
    desk.show(folder)
    assert "2 tệp" in said(desk, "nén thư mục này thành zip")
    made = folder.parent / "Dự án.zip"
    assert sorted(zipfile.ZipFile(made).namelist()) == ["Dự án/con/hai.txt", "Dự án/một.txt"]
    desk.open_folder = None
    made.rename(desk.home / "Downloads" / "Dự án.zip")
    said(desk, "giải nén tệp vừa tải")
    assert (desk.home / "Downloads" / "Dự án" / "Dự án" / "con" / "hai.txt").read_text() == "2"


def test_unzip_never_escapes_its_folder(desk):
    with zipfile.ZipFile(desk.home / "Downloads" / "xấu.zip", "w") as box:
        box.writestr("../../ra ngoài.txt", "x")
    said(desk, "giải nén tệp vừa tải")
    assert [p.relative_to(desk.home).as_posix() for p in desk.home.rglob("ra ngoài.txt")] == ["Downloads/xấu/ra ngoài.txt"]
    (desk.home / "Downloads" / "hỏng.zip").write_text("không phải zip")
    os.utime(desk.home / "Downloads" / "hỏng.zip", (time.time() + 60,) * 2)
    assert "bị hỏng" in said(desk, "giải nén tệp vừa tải")


def test_only_old_temp_files_go(desk, monkeypatch, tmp_path):
    temp = tmp_path / "Temp"
    (temp / "_MEI123").mkdir(parents=True)
    for name in ("cũ.tmp", "mới.tmp", "_MEI123/đang chạy.dll"):
        (temp / name).write_text("x" * 10)
    old = time.time() - 30 * 86400
    os.utime(temp / "cũ.tmp", (old, old))
    os.utime(temp / "_MEI123/đang chạy.dll", (old, old))
    monkeypatch.setattr(files.tempfile, "gettempdir", lambda: str(temp))
    if sys.platform != "win32":  # Linux không sửa được ctime của tệp vừa tạo
        assert "Không có tệp tạm" in said(desk, "dọn tệp tạm")
        monkeypatch.setattr(files, "OLD_DAYS", -1)
        os.utime(temp / "mới.tmp", (time.time() + 9 * 86400,) * 2)
        question, _ = decide(desk, "dọn tệp tạm")
        assert "1 tệp" in question
        assert sorted(p.name for p in temp.rglob("*.*")) == ["mới.tmp", "đang chạy.dll"]


def test_project_folder(desk):
    said(desk, 'tạo thư mục dự án tên là Quảng cáo a/b')
    made = desk.home / "Documents" / "Quảng cáo a b"
    assert sorted(p.name for p in made.iterdir()) == ["01_Input", "02_Work", "03_Out"]
    said(desk, "hoàn tác")
    assert not made.exists()


def test_copy_path_of_the_chosen_file(desk):
    path = desk.home / "Documents" / "a.txt"
    path.write_text("a")
    desk.show(path.parent, path)
    said(desk, "chép đường dẫn tệp này")
    assert desk.clip[0] == str(path)


def test_biggest_files(desk, monkeypatch):
    for name, count in (("to.bin", 50_000), ("nhỏ.bin", 10)):
        (desk.home / name).write_bytes(b"x" * count)
    monkeypatch.setattr(files.Path, "home", classmethod(lambda _c: desk.home))
    monkeypatch.setattr(files, "_drives", lambda: [])
    monkeypatch.setattr(files, "BIG", 40_000)  # lớn hơn tệp cài đặt của app nằm cùng thư mục
    answer = said(desk, "tìm tệp nặng nhất")
    assert "1. 49 KB: " in answer and "to.bin" in answer and "nhỏ.bin" not in answer


# ---------- clipboard ----------
@pytest.mark.parametrize("case", DATA["text"], ids=lambda c: c["do"])
def test_text_rules_shared_with_the_phones(case):
    do, given = case["do"], case["in"]
    out = {
        "plain": text.plain, "tidy": text.tidy, "ampersand": text.ampersand, "clean_links": text.clean_links, "links": text.links,
        "count": lambda t: list(text.count(t).values()), "suggest": lambda t: [c[0] for c in text.suggest(t)],
        "sort": text.sort_lines, "sort_down": lambda t: text.sort_lines(t, True), "unique": text.unique_lines, "unix": text.unix_seconds,
        **{name: getattr(text, name) for name in ("pretty_json", "small_json", "small_css", "to_base64", "from_base64", "to_url", "from_url",
                                                "emails", "phones", "all_links", "no_tone", "slug", "one_line", "number_lines", "no_html", "numbers")},
    }.get(do, lambda t: text.recase(t, do))
    try:
        assert out(given) == case["out"]
    except ValueError:  # đoạn chữ sai cú pháp
        assert case["out"] is None


def test_every_copied_text_chip_is_a_local_command():
    for sample in ("https://a.vn/?utm_source=x", "A & B\n\nC", "chữ"):
        chips = text.suggest(sample)
        assert 1 < len(chips) <= 4
        for platform in ("pc", "android", "ios"):
            assert all(router.match(say, platform) for _, say in chips)


def test_clipboard_changes_and_comes_back(desk):
    desk.clip[0] = "Ăn & ngủ"
    said(desk, "đổi & thành và")
    assert desk.clip[0] == "Ăn và ngủ"
    said(desk, "đổi sang chữ hoa")
    assert desk.clip[0] == "ĂN VÀ NGỦ"
    said(desk, "hoàn tác")
    said(desk, "hoàn tác")
    assert desk.clip[0] == "Ăn & ngủ"
    desk.clip[0] = "  "
    assert "chưa có chữ" in said(desk, "đếm từ")


def test_history_merge_and_pick(desk):
    clips = desk._local.ctx.clips
    for copied in ("một", "hai", "ba", "hai"):
        clips.add(copied)
    assert clips.items() == ["hai", "ba", "một"]
    said(desk, "ghép 3 mục vừa copy")
    assert desk.clip[0] == "một\nba\nhai"
    assert "2. hai" in said(desk, "xem lịch sử clipboard")
    said(desk, "chép lại mục 4")
    assert desk.clip[0] == "một"
    for i in range(30):
        clips.add(str(i))
    assert len(clips.items()) == 10


def test_history_skips_password_managers(desk, monkeypatch):
    clips, serial = desk._local.ctx.clips, [1]
    monkeypatch.setattr(windows, "clipboard_serial", lambda: serial[0])
    monkeypatch.setattr(windows, "clipboard_secret", lambda: True)
    desk.clip[0] = "mật khẩu"
    assert clips._look(0) == (1, None) and clips.items() == []
    monkeypatch.setattr(windows, "clipboard_secret", lambda: False)
    assert clips._look(1) == (1, None)  # chưa copy gì mới
    serial[0], desk.clip[0] = 2, "chữ thường"
    assert clips._look(1) == (2, "chữ thường")


def test_qr_is_shown_in_the_answer(desk):
    desk.clip[0] = "https://xedienvishiko.com/"
    message = ask(desk, "tạo mã qr")["messages"][-1]
    image = Image.open(io.BytesIO(base64.b64decode(message["screenshot"])))
    assert image.format == "JPEG" and image.width == image.height > 200
    desk.clip[0] = "a" * 5000
    assert "dài quá" in said(desk, "tạo mã qr")


def test_note_is_saved_as_text(desk):
    desk.clip[0] = "Ý tưởng mới"
    said(desk, "lưu clipboard thành ghi chú")
    note, = (desk.home / "Documents" / "GlassAgent").glob("*.txt")
    assert note.read_text(encoding="utf-8") == "Ý tưởng mới"


# ---------- trình duyệt ----------
class FakeChrome:
    def __init__(self, urls):
        self.tabs = [{"id": str(i), "url": u, "title": f"Trang [{i}]"} for i, u in enumerate(urls)]

    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        pass

    def get(self, url):
        self.tabs = [t for t in self.tabs if t["id"] != url.rsplit("/", 1)[-1]]
        return type("R", (), {"status_code": 200})

    def put(self, url):
        self.tabs.append({"id": "mới", "url": url.split("/json/new?", 1)[1]})


@pytest.fixture
def chrome(desk, monkeypatch):
    fake = FakeChrome(["https://a.vn/", "https://b.vn/", "https://a.vn/", "chrome://newtab/"])
    monkeypatch.setattr(browser, "tabs", lambda _ctx: ("http://127.0.0.1:9222", list(fake.tabs)))
    monkeypatch.setattr(browser.httpx, "Client", lambda **_kw: fake)
    return fake


def test_close_same_tabs(desk, chrome):
    assert said(desk, "đóng tab trùng") == "Đã đóng 1 tab trùng."
    assert [t["url"] for t in chrome.tabs] == ["https://a.vn/", "https://b.vn/", "chrome://newtab/"]
    said(desk, "hoàn tác")
    assert [t["url"] for t in chrome.tabs].count("https://a.vn/") == 2


def test_leave_work_saves_tabs_before_closing(desk, chrome):
    said(desk, "tan làm")
    saved, = (desk.home / "Documents" / "GlassAgent").glob("*.md")
    assert saved.read_text(encoding="utf-8").count("](https://") == 3
    assert [t["url"] for t in chrome.tabs] == ["https://a.vn/", "https://b.vn/"]


def test_at_least_one_tab_stays():
    blank = [{"id": str(i), "url": "about:blank"} for i in range(3)]
    assert len(browser.spare(blank, blank=True)) == 2


def test_browser_keys_go_to_the_browser_window(desk):
    said(desk, "mở lại tab vừa đóng")
    said(desk, "tải lại trang")
    assert desk.done == ["focus 3", "ctrl+shift+t", "focus 3", "ctrl+shift+r"]
    desk.windows, desk.done[:] = [DOC], []
    assert "Không thấy cửa sổ trình duyệt" in said(desk, "mở lại tab vừa đóng") and desk.done == []


def test_only_web_links_are_opened(desk):
    desk.clip[0] = "file:///C:/Windows/System32/calc.exe"
    assert "không có link" in said(desk, "mở link vừa copy") and desk.done == []
    desk.clip[0] = "Xem https://a.vn/x?y=1."
    said(desk, "mở link vừa copy")
    said(desk, "mở https://b.vn/?q=a%20b&c=1")
    assert desk.done == ["https://a.vn/x?y=1", "https://b.vn/?q=a%20b&c=1"]


# ---------- ảnh và âm thanh ----------
@pytest.fixture
def photos(desk):
    folder = desk.home / "Pictures"
    Image.new("RGB", (3000, 1500), "red").save(folder / "lớn.jpg")
    Image.new("RGBA", (400, 300), (0, 0, 0, 0)).save(folder / "trong suốt.png")
    (folder / "hỏng.png").write_text("không phải ảnh")
    desk.show(folder)
    return folder


def test_shrink_keeps_the_originals(desk, photos):
    assert "2 ảnh" in said(desk, "thu nhỏ ảnh")
    assert Image.open(photos / "Ảnh 1080px" / "lớn.jpg").size == (1080, 540)
    assert Image.open(photos / "Ảnh 1080px" / "trong suốt.png").size == (400, 300)  # ảnh nhỏ không bị phóng to
    assert Image.open(photos / "lớn.jpg").size == (3000, 1500)
    said(desk, "hoàn tác")
    assert not (photos / "Ảnh 1080px").exists()


def test_convert_to_jpg_fills_white(desk, photos):
    said(desk, "đổi ảnh sang jpg")
    made = photos / "Ảnh JPG"
    assert [p.name for p in made.iterdir()] == ["trong suốt.jpg"]
    assert min(Image.open(made / "trong suốt.jpg").getpixel((5, 5))) > 250


def test_photos_to_pdf(desk, photos):
    from pypdf import PdfReader
    assert "2 ảnh" in said(desk, "ghép ảnh thành pdf")
    made, = photos.glob("*.pdf")
    assert len(PdfReader(made).pages) == 2


def test_switch_output(desk, monkeypatch):
    now = ["a"]
    names = {"a": "Speakers (Realtek(R) Audio)", "b": "Headphones (AirPods Pro)"}
    monkeypatch.setattr(windows, "outputs", lambda: [windows.Output(k, v, k == now[0]) for k, v in names.items()])
    monkeypatch.setattr(windows, "use_output", lambda key: now.__setitem__(0, key))
    assert "AirPods" in said(desk, "chuyển sang tai nghe") and now == ["b"]
    said(desk, "chuyển sang loa ngoài")
    assert now == ["a"]
    said(desk, "hoàn tác")
    assert now == ["b"]
    names.pop("b"), now.__setitem__(0, "a")
    assert "Không thấy tai nghe" in said(desk, "chuyển sang tai nghe")


def test_voice_memo(desk, monkeypatch):
    class Memo:
        def __init__(self, path):
            self.path = path

        def begin(self):
            desk.done.append("ghi")

        def is_alive(self):
            return True

        def finish(self):
            return 65
    monkeypatch.setattr(windows, "Recorder", Memo)
    monkeypatch.setattr(media, "_memo", None)
    assert "không có bản ghi âm" in said(desk, "dừng ghi âm").lower()
    said(desk, "ghi âm")
    assert "đang ghi âm rồi" in said(desk, "ghi âm") and desk.done == ["ghi"]
    assert "1 phút 5 giây" in said(desk, "dừng ghi âm")


# ---------- nhiều máy ----------
class FakePhone:
    device_name, proto, secure, latency_ms, id = "Pixel", 2, True, 4, "p"

    def __init__(self, *caps):
        self.caps, self.got = caps, []

    async def send(self, kind, payload=None, _sender=None):
        self.got.append((kind, payload))
        return True


@pytest.fixture
def phones(desk, tmp_path):
    async def emit(_evt):
        pass
    bridge = mobile_bridge.MobileBridge(tmp_path / "cầu", emit)
    bridge.clients = {"mới": FakePhone("agent", "local"), "cũ": FakePhone("agent")}
    desk._local.ctx.bridge = lambda: bridge
    return bridge.clients


def test_only_new_phones_get_local_commands(desk, phones):
    assert "1 điện thoại" in said(desk, "tìm điện thoại")
    kind, payload = phones["mới"].got[0]
    assert kind == "agent_dispatch" and payload["local"] is True and router.match(payload["prompt"], "android").id == "77"
    assert phones["cũ"].got == []  # app cũ sẽ đưa câu này cho AI nên không gửi


def test_look_on_every_device_and_back(desk, phones):
    said(desk, "chuyển nền tối trên cả hai máy")
    assert desk.store.config["settings"]["lumi_look"] == "dark"
    said(desk, "hoàn tác")
    assert desk.store.config["settings"]["lumi_look"] == "light"
    assert [p["prompt"] for _, p in phones["mới"].got] == ["chuyển giao diện tối", "chuyển giao diện sáng"]
    for phrase in ("chuyển giao diện tối", "chuyển giao diện sáng", "chuyển giao diện kính lỏng", "bật không làm phiền", "tắt không làm phiền"):
        assert router.match(phrase, "android") and router.match(phrase, "ios")


def test_clipboard_and_ping(desk, phones):
    desk.clip[0] = "xin chào"
    said(desk, "gửi clipboard sang điện thoại")
    assert phones["mới"].got[0][1]["text"] == "xin chào"
    assert "Pixel: 4 ms" in said(desk, "đo độ trễ lan")


def test_no_phone_is_said_plainly(desk):
    assert "Chưa có điện thoại nào" in said(desk, "tìm điện thoại")


def test_unknown_local_command_from_a_phone_never_reaches_ai(tmp_path):
    ran, sent = [], []

    async def start(prompt, _status, sure=False):
        assert sure  # điện thoại đã hỏi lại người dùng, PC không hỏi nữa
        ran.append(prompt)
        return {"ok": True}

    async def main():
        async def emit(_evt):
            pass
        bridge = mobile_bridge.MobileBridge(tmp_path, emit, start, knows_local=lambda p: router.match(p) is not None)

        async def status(_to, payload, _runner=None):
            sent.append(payload["state"])
        bridge.hub.send_status = status
        for prompt in ("khóa màn hình", "đặt vé máy bay"):
            await bridge._run_command(FakePhone("local"), prompt, {"cmdId": prompt, "local": True})
    asyncio.run(main())
    assert ran == ["khóa màn hình"] and sent == ["rejected"]


# ---------- chuỗi việc và hoàn tác ----------
def test_deep_focus_shrinks_the_window(desk):
    said(desk, "tập trung sâu 45 phút")
    assert desk.events[-1]["pill"] is True
    item, = desk.timers.state()["items"]
    assert (item["kind"], item["total"]) == ("focus", 2700)
    said(desk, "hoàn tác")
    assert desk.timers.state()["items"] == []


def test_one_undo_takes_back_the_whole_chain(desk):
    said(desk, "chế độ đêm")
    assert desk.store.config["settings"]["lumi_look"] == "dark" and (None, -25) in desk.done
    said(desk, "hoàn tác")
    assert desk.store.config["settings"]["lumi_look"] == "light" and desk.done[-1] == (60, 0)


def test_a_failed_step_does_not_stop_the_chain(desk, monkeypatch):
    def broken(*_a, **_kw):
        raise OSError("không có loa")
    monkeypatch.setattr(windows, "Speaker", broken)
    answer = said(desk, "nghỉ trưa")
    assert "2. Chưa làm được: không có loa" in answer and desk.done == ["screen off"]
    assert desk.timers.state()["items"][0]["total"] == 1800


def test_lunch_alarm_can_be_heard(desk):
    said(desk, "nghỉ trưa")
    assert FakeSpeaker.box.muted is True

    async def ring():
        desk.timers._now = lambda: time.time() + 1801
        desk.timers.start()
        await asyncio.sleep(0.1)
        await desk.timers.stop()
    asyncio.run(ring())
    assert FakeSpeaker.box.muted is False and any(e["type"] == "timer_ring" for e in desk.events)


def test_start_day_remembers_the_work_app(desk):
    assert "app làm việc là" in said(desk, "bắt đầu ngày mới")
    said(desk, "app làm việc là zalo")
    said(desk, "bắt đầu ngày mới")
    assert desk.done[-1] == "zalo.lnk"


def test_health_card(desk, monkeypatch):
    monkeypatch.setattr(macros, "_internet", lambda: "Internet phản hồi sau 9 ms")
    answer = said(desk, "khám máy")
    assert all(word in answer for word in ("CPU", "RAM", "Ổ đĩa", "Internet"))


def test_undo_is_honest(desk):
    assert "Chưa có việc nào" in said(desk, "hoàn tác")
    said(desk, "tăng âm lượng lên 80%")
    said(desk, "mấy giờ rồi")
    answer = said(desk, "hoàn tác")
    assert "không hoàn tác được" in answer and "Chỉnh âm lượng" in answer and FakeSpeaker.box.level == 80
    said(desk, "hoàn tác")
    assert FakeSpeaker.box.level == 50


# ---------- Windows thật ----------
@pytest.mark.skipif(sys.platform != "win32", reason="gọi thẳng vào Windows")
def test_real_windows():
    """Máy CI không có loa và ít cửa sổ: mỗi lời gọi hoặc chạy được, hoặc báo lỗi hiểu được."""
    assert isinstance(windows.app_windows(), list)
    assert windows.folder("downloads").name and windows.folder("documents").is_absolute()
    assert windows.clipboard_serial() >= 0 and windows.clipboard_secret() in (True, False)
    count, total = windows.recycle_bin()
    assert count >= 0 and total >= 0
    assert isinstance(windows.explorer_folders(), list)
    before = windows.hide_taskbar(True)
    assert windows.hide_taskbar(before) is True
    for call in (windows.outputs, lambda: windows.mute_apps(browser.EXES, False), lambda: windows.use_output("không có")):
        try:
            call()
        except OSError as exc:
            assert str(exc)
    windows.need_windows()
    ole = windows.ctypes.windll.ole32
    ole.CoInitializeEx(None, 0)
    policy = windows._create("870AF99C-171D-4F9E-AF0D-E63DF40C2BC9", "F8679F50-850A-41CF-9C72-430F290290C8")  # Windows còn cho đổi loa kiểu này
    windows._release(policy)


@pytest.mark.skipif(sys.platform != "win32", reason="gọi thẳng vào Windows")
def test_real_window_moves():
    import subprocess
    pair = [subprocess.Popen(["notepad.exe"]) for _ in range(2)]
    try:
        for _ in range(40):
            time.sleep(0.25)
            found = [w for w in windows.app_windows() if "notepad" in w.exe]
            if len(found) >= 2:
                break
        assert len(found) >= 2
        back = windows.side_by_side(found[0], found[1])
        windows.keep_on_top(found[0], True)
        windows.keep_on_top(found[0], False)
        windows.show_window(found[0], "max")
        windows.show_window(found[0], "restore")
        back()
    finally:
        for process in pair:
            process.kill()
        subprocess.run(["taskkill", "/f", "/im", "notepad.exe"], capture_output=True)


def test_every_pc_action_has_a_handler_and_a_plan_when_orange():
    for item in registry.catalog("pc"):
        acts = registry.acts(item["id"], "pc")
        assert acts and acts <= set(registry.HANDLERS), item["id"]
        assert {item["tier"] == "orange"} == {act in registry.PLANS for act in acts} or acts == {"184"}, item["id"]  # 184 chỉ hỏi khi hẹn tắt máy
