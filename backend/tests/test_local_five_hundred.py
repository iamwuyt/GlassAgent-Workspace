"""Tác vụ 351 đến 500: đi lại, sức khỏe, học tập, thiết bị, riêng tư, lập trình, giải trí, chụp màn hình, nhiều máy và tùy chỉnh Lumi."""
import asyncio
import csv
import json
import re
import shutil
import subprocess
import time
import urllib.request
import zipfile
from pathlib import Path

import pytest
from PIL import Image
from test_local_actions import pc  # noqa: F401
from test_local_hundred import FakePhone, decide, desk, phones, said  # noqa: F401  dùng lại máy giả
from test_local_three_fifty import NOW, clock, touch, web  # noqa: F401
from test_local_two_hundred import finished, shell, undo, work  # noqa: F401

import lan_doctor
import mobile_bridge
import run_log
from config_store import DEFAULT_CONFIG
from local_actions import browser, capture, common, dev, gear, habits, lan, media, network, pages, peers, privacy, registry, repo, router, study, sums, timers, webdev, windows

GROUPS = range(1, 51)


def shown(desk):
    return next(e["show"] for e in desk.events[::-1] if e.get("show"))


def pages_of(name):
    return [e for e in router.RULES["actions"] if e["id"] == name][0]


# ---------- đủ 500 ----------
def test_exactly_five_hundred_actions():
    actions = router.RULES["actions"]
    ids = [a["id"] for a in actions]
    assert len(ids) == len(set(ids)) == 500
    assert sorted(ids, key=int) == [f"{i:02d}" for i in range(1, 501)]


def test_every_action_has_clean_metadata():
    for a in router.RULES["actions"]:
        name = a["name"]
        assert name == name.strip() and 3 <= len(name) <= 80 and name[0] == name[0].upper(), a["id"]
        assert not re.search(r"[&<>{}]| {2}|[\u2190-\u2bff\U0001f000-\U0001faff]|\u2014", name), name
        assert a["tier"] in ("green", "orange") and a["group"] in GROUPS, a["id"]
        assert a["on"] and set(a["on"]) <= {"pc", "android", "ios"} and len(a["on"]) == len(set(a["on"])), a["id"]
        assert a["rules"] or a["id"] == "138", a["id"]  # 138 nhận câu có địa chỉ web, xem khóa `url`
        assert all(rule["re"] and set(rule.get("on", a["on"])) <= set(a["on"]) for rule in a["rules"]), a["id"]
    assert {a["group"] for a in router.RULES["actions"]} == set(GROUPS)
    names = [a["name"] for a in router.RULES["actions"]]
    assert len(names) == len(set(names))


def test_everything_listed_for_the_pc_can_run():
    for a in registry.catalog("pc"):
        for rule in (r for r in pages_of(a["id"])["rules"] if "pc" in r.get("on", ["pc"])):
            data = router.split(pages_of(a["id"]), rule, "pc")[0]
            assert data.get("act", a["id"]) in {**registry.HANDLERS, **registry.PLANS} or set(data) & {"act", "as", "open", "say", "do", "then", "key"}, a["id"]


# ---------- 351 đến 370 ----------
def test_travel_and_set_off(clock):
    assert "45 phút" in said(clock, "đi 30 km với tốc độ 40 km/h mất bao lâu") and "14:52" in clock.store.get_session(finished(clock)["session_id"])["messages"][-1]["content"]
    assert "13:45" not in said(clock, "nhắc tôi xuất phát cho cuộc hẹn lúc 16 giờ 30")
    item, = clock.timers.state()["items"]
    assert "16:30" in item["label"] and item["at"] == NOW.replace(hour=15, minute=45).timestamp() * 1000
    assert "đã tới giờ" in said(clock, "nhắc tôi xuất phát cho cuộc hẹn lúc 14 giờ 30")


def test_stretch_and_metronome_are_shown(desk):
    said(desk, "tập giãn cổ và vai")
    assert shown(desk) == {"what": "stretch", "moves": router.RULES["stretch"], "sec": 15}
    said(desk, "bật máy đếm nhịp 90")
    assert shown(desk) == {"what": "beat", "bpm": 90}
    said(desk, "tắt máy đếm nhịp")
    assert shown(desk) == {"what": "beat"}


def test_medicine_keeps_its_hour_every_day(clock):
    said(clock, "nhắc uống thuốc hằng ngày lúc 8 giờ sáng")
    item, = clock.timers._items
    first = item["at"]
    assert time.strftime("%H:%M", time.localtime(first)) == "08:00" and item["every"] == 86400
    clock.timers._now = lambda: first + 25  # vòng quét tới trễ 25 giây
    assert [i["label"] for i in clock.timers.due()] == [item["label"]]
    assert clock.timers._items[0]["at"] == first + 86400
    clock.timers._now = lambda: first + 3 * 86400 + 7200  # máy tắt ba ngày
    clock.timers.due()
    assert clock.timers._items[0]["at"] == first + 4 * 86400
    assert "Đã tắt" in said(clock, "tắt nhắc uống thuốc") and not clock.timers.state()["items"]


def test_sleep_body_and_cycles(clock):
    assert "7 tiếng" in said(clock, "tối qua ngủ 6 tiếng")
    clock.now = NOW.replace(day=24)
    said(clock, "đêm qua tôi ngủ 8 tiếng")
    undo(clock)
    said(clock, "đêm qua tôi ngủ 8 tiếng")
    answer = said(clock, "xem nhật ký giấc ngủ")
    assert "2 đêm" in answer and "trung bình 7 giờ" in answer
    said(clock, "hoàn tác")  # lượt xem không có gì để trả lại
    undo(clock)
    assert "1 đêm" in said(clock, "xem nhật ký giấc ngủ")
    assert said(clock, "tôi cao 1m70 nặng 65kg") == said(clock, "bmi cao 170 nặng 65") == sums.bmi(1.7, 65)
    assert "lít" in said(clock, "nặng 60 kg nên uống bao nhiêu nước")
    assert "từ 10 đến 400" in said(clock, "nặng 5 kg nên uống bao nhiêu nước")
    assert sums.cycles(360, True) in said(clock, "mấy giờ nên ngủ để dậy lúc 6 giờ sáng")


def test_bedtime_chain_sets_the_alarm(clock):
    said(clock, "đi ngủ và đặt báo thức 6 giờ 30 sáng")
    alarm = next(i for i in clock.timers.state()["items"] if i["kind"] == "alarm")
    assert time.strftime("%H:%M", time.localtime(alarm["at"] / 1000)) == "06:30"
    assert clock.store.config["settings"]["lumi_look"] == "dark"
    undo(clock)
    assert clock.store.config["settings"]["lumi_look"] == "light"


def test_habits_count_days_in_a_row(clock):
    for day in (21, 22, 23):
        clock.now = NOW.replace(day=day)
        answer = said(clock, "điểm danh tập thể dục")
    assert "3 ngày liền" in answer and "rồi" in said(clock, "điểm danh tập thể dục")
    clock.now = NOW.replace(day=24)
    assert "3 ngày liền, hôm nay chưa điểm danh" in said(clock, "xem chuỗi ngày thói quen")
    said(clock, "xóa thói quen tập thể dục")
    assert "chưa có thói quen" in said(clock, "xem chuỗi ngày thói quen")


# ---------- 371 đến 380 ----------
def test_word_cards(desk):
    study._shown = None
    assert "chưa có thẻ" in said(desk, "mở thẻ từ vựng tiếp theo")
    said(desk, "thêm từ mới resilient là kiên cường")
    said(desk, "thêm từ mới brisk là nhanh nhẹn")
    first = said(desk, "mở thẻ từ vựng tiếp theo").splitlines()[0]
    assert said(desk, "lật thẻ") == f"{first}: " + {"resilient": "kiên cường", "brisk": "nhanh nhẹn"}[first]
    said(desk, "đánh dấu từ này khó")
    path = desk.home / "Documents" / "GlassAgent" / "Từ vựng.csv"
    rows = list(csv.reader(path.read_text(encoding="utf-8-sig").splitlines()))
    assert rows[0] == ["Từ", "Nghĩa", "Khó", "Lần xem"] and [r[2] for r in rows if r[0] == first] == ["x"]
    said(desk, "xuất danh sách từ khó ra tệp ôn tập")
    out, = path.parent.glob("Từ khó*.csv")
    assert first in out.read_text(encoding="utf-8-sig")
    undo(desk)
    assert not out.exists()
    said(desk, "thêm từ mới lush là tươi tốt")
    undo(desk)
    assert "lush" not in path.read_text(encoding="utf-8-sig")


def test_book_page_exam_and_marks(clock):
    said(clock, "nhớ trang 142")
    assert "trang 142" in said(clock, "tôi đọc sách đến trang mấy rồi")
    said(clock, "ngày thi là 15/6")
    assert "còn 174 ngày" in said(clock, "còn bao nhiêu ngày nữa đến kỳ thi")
    clock.clip[0] = "Toán 3 8,5\nVăn 2 7"
    assert said(clock, "tính điểm trung bình từ bảng điểm vừa copy") == sums.gpa(clock.clip[0])


def test_textbook_opens_at_the_page(desk, monkeypatch):
    opened = []
    monkeypatch.setattr(study.chrome_cdp, "_find_browser_exe", lambda: "chrome.exe")
    monkeypatch.setattr(study.subprocess, "Popen", opened.append)
    book = touch(desk.home / "Documents" / "Giáo trình.pdf")
    desk.show(book.parent, book)
    said(desk, "nhớ pdf này ở trang 42")
    said(desk, "mở giáo trình đang học")
    assert opened == [["chrome.exe", f"{book.as_uri()}#page=42"]]
    book.unlink()
    assert "Không còn thấy" in said(desk, "mở giáo trình đang học")


# ---------- 381 đến 400 ----------
def test_lamps_only_talk_to_the_saved_hub(desk, monkeypatch):
    import httpx

    sent = []

    class Web:
        def __init__(self, **kw):
            self.kw = kw

        def __enter__(self):
            return self

        def __exit__(self, *_exc):
            pass

        def post(self, link):
            sent.append((link, self.kw["trust_env"]))
            return httpx.Response(200)
    monkeypatch.setattr(httpx, "Client", Web)
    assert "webhook" in said(desk, "bật đèn bàn") and not sent
    assert "https" in said(desk, "webhook bật đèn là http://8.8.8.8/den")
    said(desk, "webhook bật đèn là http://192.168.1.20:8123/api/webhook/den")
    assert said(desk, "bật đèn bàn") == "Đã gửi lệnh bật đèn." and sent == [("http://192.168.1.20:8123/api/webhook/den", False)]


def test_devices(shell, monkeypatch, tmp_path):
    monkeypatch.setattr(windows, "bluetooth_batteries", lambda: {"Tai nghe": 70})
    assert "Tai nghe: 70%" in said(shell, "xem pin tai nghe")
    monkeypatch.setattr(windows, "printers", lambda: [{"name": "A", "offline": True, "default": False}, {"name": "B", "offline": False, "default": True}])
    assert said(shell, "xem máy in đang sẵn sàng") == "Máy in đang sẵn sàng:\nB (mặc định)\nNgoại tuyến: A."
    stick = tmp_path / "usb"
    stick.mkdir()
    monkeypatch.setattr(windows, "usb_drives", lambda: [stick])
    monkeypatch.setattr(windows, "eject", lambda _d: None)
    assert "chưa cho rút" in said(shell, "ngắt USB an toàn") and finished(shell)["ok"] is False
    monkeypatch.setattr(windows, "eject", lambda d: d.rmdir())
    assert "rút ra được" in said(shell, "ngắt USB an toàn")
    said(shell, "chiếu màn hình lên TV")
    assert shell.done[-1] == "win+k"


def test_power_plan_and_back(shell):
    shell.answers["powercfg"] = (0, f"Power Scheme GUID: {gear.POWER['balanced']}  (Balanced)")
    said(shell, "chuyển nguồn sang hiệu năng cao")
    assert shell.ran[-1] == ["powercfg", "/setactive", gear.POWER["high"]]
    undo(shell)
    assert shell.ran[-1] == ["powercfg", "/setactive", gear.POWER["balanced"]]
    assert "rồi" in said(shell, "chuyển nguồn sang cân bằng")
    shell.answers["powercfg"] = (1, "")
    assert "không có gói" in said(shell, "chuyển nguồn sang hiệu năng cao") and shell.done[-1] == "ms-settings:powersleep"


def test_battery_wear_reads_the_windows_report():
    box = "<Battery><DesignCapacity>50000</DesignCapacity><FullChargeCapacity>41000</FullChargeCapacity><CycleCount>312</CycleCount></Battery>"
    report = f'<BatteryReport xmlns="http://schemas.microsoft.com/battery/2012"><Batteries>{box}</Batteries></BatteryReport>'
    said_ = gear.battery_wear(report)
    assert "82%" in said_ and "chai khoảng 18%" in said_ and "312 vòng" in said_
    assert gear.battery_wear("<BatteryReport><Batteries/></BatteryReport>") is None


def test_thumbnails_ask_first(desk, monkeypatch, tmp_path):
    folder = Path(gear.os.environ["LOCALAPPDATA"]) / "Microsoft/Windows/Explorer"
    cache, keep = touch(folder / "thumbcache_96.db"), touch(folder / "khác.db")
    monkeypatch.setattr(windows, "restart_explorer", lambda between: between())
    decide(desk, "xóa bộ nhớ đệm ảnh thu nhỏ", "deny")
    assert cache.exists()
    decide(desk, "xóa bộ nhớ đệm ảnh thu nhỏ")
    assert not cache.exists() and keep.exists()


def test_onedrive_pauses_and_comes_back(shell, monkeypatch):
    monkeypatch.setattr(gear, "_onedrive", lambda: "OneDrive.exe")
    monkeypatch.setattr(gear, "_programs", lambda: ["onedrive.exe"])
    said(shell, "tạm dừng đồng bộ OneDrive")
    assert shell.ran[-1] == ["OneDrive.exe", "/shutdown", None]
    item, = shell.timers.state()["items"]
    assert common.run_later(item["then"], shell._local.ctx) and shell.ran[-1] == ["OneDrive.exe", "/background", None]


def test_game_mode_and_hardware(desk, monkeypatch):
    box = {}

    def number(_path, name, value=None):
        if value is not None:
            box[name] = value
        return box.get(name)
    monkeypatch.setattr(windows, "registry_number", number)
    said(desk, "tắt game mode")
    assert box == {"AutoGameModeEnabled": 0}
    undo(desk)
    assert box == {"AutoGameModeEnabled": 1}
    monkeypatch.setattr(windows, "hardware", lambda: {"model": "Dell X", "cpu": "i5 ", "cores": 4, "threads": 8, "ram": 16.9e9, "gpu": ["UHD", None], "os": "Windows 11", "build": "26100"})
    assert "Chip: i5, 4 nhân 8 luồng\nRAM: 16 GB\nCard hình: UHD" in said(desk, "xem cấu hình máy")


# ---------- 411 đến 420: riêng tư ----------
def test_private_things_are_forgotten(desk):
    desk.clip[0] = "mật khẩu cũ"
    desk._local.ctx.clips.read()
    said(desk, "xóa sạch clipboard")
    assert desk.clip == [""]
    said(desk, "bật không làm phiền")
    assert run_log.saved()
    question, _ = decide(desk, "xóa lịch sử lệnh")
    assert "không hoàn tác được" in question
    assert [p.stem for p in run_log.saved()] in ([], [finished(desk)["session_id"]])  # chỉ còn dòng của chính lệnh này
    assert "Chưa có" in said(desk, "hoàn tác") or not finished(desk)["ok"]


def test_app_lock_needs_windows_hello(desk, monkeypatch):
    answers = {"ready": False, "ok": False}
    monkeypatch.setattr(windows, "hello_ready", lambda: answers["ready"])
    monkeypatch.setattr(windows, "hello", lambda _why: answers["ok"])

    def locked():
        return desk.store.config["settings"]["app_lock"]
    assert "chưa cài Windows Hello" in said(desk, "khóa GlassAgent bằng vân tay") and not locked()
    answers["ready"] = True
    said(desk, "khóa GlassAgent bằng vân tay")
    assert not locked()
    answers["ok"] = True
    said(desk, "khóa GlassAgent bằng vân tay")
    assert locked()
    assert not said(desk, "hoàn tác").startswith("Đã hoàn tác") and locked()  # không gỡ khóa bằng một câu
    answers["ok"] = False
    said(desk, "tắt khóa ứng dụng")
    assert locked()


def test_veil_temp_and_listeners(desk, monkeypatch):
    said(desk, "che mờ GlassAgent")
    assert shown(desk) == {"what": "veil", "on": True}
    said(desk, "bật phiên tạm")
    assert shown(desk) == {"what": "temp", "on": True}
    monkeypatch.setattr(windows, "camera_users", lambda: {"webcam": [], "microphone": ["Zoom.exe", "Zoom.exe"]})
    assert said(desk, "ứng dụng nào đang dùng micro") == "Camera: không ứng dụng nào đang dùng\nMicro: Zoom.exe"


def test_redact_covers_only_private_numbers(desk, monkeypatch):
    def row(y, *texts):
        return [{"t": t, "x": 20 + 60 * i, "y": y, "w": 50, "h": 12} for i, t in enumerate(texts)]
    lines = [row(10, "Lúc", "14:30", "ngày", "23/12"), row(40, "Chuyển", "1.250.000", "đ"), row(70, "Gọi", "0912", "345", "678"), row(100, "Trang", "12")]
    assert len(privacy.secrets_in(lines)) == 2
    path = desk.home / "Pictures" / "ảnh.png"
    Image.new("RGB", (400, 130), "white").save(path)
    desk.show(path.parent, path)
    monkeypatch.setattr(windows, "read_picture", lambda _p: lines)
    assert "Đã che 2 chỗ" in work(desk, "che số điện thoại trên ảnh chụp màn hình")
    made = Image.open(path.with_name("ảnh đã che.png"))
    assert made.getpixel((100, 46)) == made.getpixel((200, 76)) == (60, 64, 72)
    assert made.getpixel((100, 16)) == made.getpixel((100, 106)) == (255, 255, 255)
    assert Image.open(path).getpixel((100, 46)) == (255, 255, 255)  # ảnh gốc giữ nguyên


# ---------- 421 đến 440 ----------
def test_local_web_server(desk):
    folder = desk.home / "Documents" / "trang"
    touch(folder / "index.html", body="Xin chào".encode())
    desk.show(folder)
    said(desk, "mở máy chủ web cho thư mục này")
    link = desk.done[-1]
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    assert link.startswith("http://localhost:") and opener.open(link, timeout=5).read().decode() == "Xin chào"
    assert webdev._server.server_address[0] == "127.0.0.1"
    assert said(desk, "tắt máy chủ web tĩnh") == "Đã tắt máy chủ web." and webdev._server is None


def test_stopping_a_server_never_hits_glassagent(desk, monkeypatch):
    import psutil

    killed = []
    monkeypatch.setattr(windows, "kill", killed.append)

    def listen(pid, port):
        return type("C", (), {"pid": pid, "status": psutil.CONN_LISTEN, "laddr": type("A", (), {"port": port})})
    monkeypatch.setattr(psutil, "net_connections", lambda _kind: [listen(webdev.os.getpid(), 3000)])
    assert "của chính GlassAgent" in said(desk, "dừng server localhost cổng 3000")
    monkeypatch.setattr(psutil, "net_connections", lambda _kind: [listen(999999, 3000), listen(5, 445)])
    question, _ = decide(desk, "dừng server localhost cổng 3000")
    assert "cổng 3000" in question and killed == [999999]


def test_emulation_holds_the_connection(web, monkeypatch):
    held = []
    monkeypatch.setattr(webdev, "page", lambda _ctx: {"webSocketDebuggerUrl": "ws://x"})

    async def hold(_address, method, params, ready):
        ready.set_result(None)
        held.append((method, params))
        try:
            await asyncio.sleep(60)
        except asyncio.CancelledError:
            held.append("bỏ")
            raise
    monkeypatch.setattr(webdev, "_hold", hold)

    async def main():
        ctx = web._local.ctx
        ctx.loop = asyncio.get_running_loop()
        run = asyncio.to_thread
        await run(webdev.screen_size, router.match("đổi trình duyệt sang khung điện thoại", "pc"), ctx)
        await run(webdev.dark_page, router.match("giả lập nền tối trên trình duyệt", "pc"), ctx)
        assert held[0][1]["width"] == 390 and held[0][1]["mobile"] and held[1][0] == "Emulation.setEmulatedMedia"
        assert "bình thường" in await run(webdev.screen_size, router.match("trả trình duyệt về bình thường", "pc"), ctx)
        await asyncio.sleep(0)
        assert held[2:] == ["bỏ"] and list(webdev._held) == ["dark"]
        webdev._release("dark")
    asyncio.run(main())


@pytest.mark.parametrize("content,answer", [
    ('{"a": 1, "b": [2]}', "JSON đúng cú pháp, 2 khóa"),
    ('{"a": 1,}', "sai cú pháp JSON ở dòng 1"),
    ("<div><p>a<p>b<br></div>", "đóng mở đủ cả"),
    ("<div>\n<b>a</div>", "dòng 2: <b> chưa đóng"),
    ("<p>a</p></section>", "</section> không có thẻ mở"),
])
def test_syntax_of_copied_code(desk, content, answer):
    desk.clip[0] = content
    assert answer in said(desk, "kiểm tra cú pháp JSON này" if content[0] == "{" else "kiểm tra cú pháp HTML này")


def test_svg_contrast_and_sample(desk):
    assert "21:1" in said(desk, "kiểm tra tương phản #000000 trên nền #FFFFFF")
    icon = touch(desk.home / "Pictures" / "a.svg", body=b'<svg xmlns="http://www.w3.org/2000/svg">\n  <path fill="#fff"/></svg>')
    desk.show(icon.parent, icon)
    said(desk, "đổi SVG này sang data uri")
    assert desk.clip[0] == "url(\"data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg'%3E %3Cpath fill='%23fff'/%3E%3C/svg%3E\")"
    said(desk, "tạo văn bản mẫu tiếng Việt")
    assert desk.clip[0].count("\n\n") == 2


@pytest.fixture
def project(desk, monkeypatch):
    """Dự án Git thật trong thư mục tạm."""
    folder = desk.home / "Documents" / "du-an"
    folder.mkdir()

    def git(*command):
        return subprocess.run(["git", "-C", str(folder), "-c", "user.name=a", "-c", "user.email=a@a.vn", *command], check=True, capture_output=True, text=True).stdout.strip()
    git("init", "-q", "-b", "main")
    for key, value in (("user.name", "a"), ("user.email", "a@a.vn"), ("commit.gpgsign", "false")):
        git("config", key, value)
    (folder / "a.py").write_text("1\n")
    git("add", ".")
    git("commit", "-qm", "Bản đầu")
    monkeypatch.setattr(dev, "recent_projects", lambda: [])
    desk.show(folder)
    desk.git, desk.project = git, folder
    return desk


def test_git_reading(project):
    assert "Bản đầu" in said(project, "xem 5 commit gần nhất")
    project.git("branch", "thu")
    assert said(project, "xem danh sách nhánh git") == "du-an đang ở nhánh main.\nNhánh khác:\nthu"
    said(project, "chép mã commit mới nhất")
    assert project.git("rev-parse", "HEAD").startswith(project.clip[0]) and project.clip[0]
    (project.project / "a.py").write_text("1\n2\n3\n")
    (project.project / "b.py").write_text("x")
    answer = said(project, "xem số dòng thêm bớt trước khi commit")
    assert "1 tệp, thêm 2 dòng, bớt 0 dòng" in answer and "Thêm 1 tệp mới" in answer
    assert "2 tệp thay đổi" in said(project, "git status")
    assert "chưa nối với kho nào" in work(project, "tải code mới từ remote")


def test_git_stash_asks_then_gives_back(project):
    path = project.project / "a.py"
    path.write_text("mới\n")
    (project.project / "b.py").write_text("x")
    decide(project, "cất tạm thay đổi chưa commit", "deny")
    assert path.read_text() == "mới\n"
    question, _ = decide(project, "cất tạm thay đổi chưa commit")
    assert "a.py" in question and path.read_text() == "1\n" and not (project.project / "b.py").exists()
    decide(project, "lấy lại thay đổi vừa cất")
    assert path.read_text() == "mới\n" and (project.project / "b.py").exists()
    assert "không có thay đổi nào đang cất" in said(project, "lấy lại thay đổi vừa cất")


@pytest.mark.parametrize("remote,link", [
    ("git@github.com:a/b.git", "https://github.com/a/b"),
    ("https://user:ghp_x@github.com/a/b.git", "https://github.com/a/b"),
    ("ssh://git@gitlab.com:22/a/b", "https://gitlab.com/a/b"),
    ("/srv/git/b", None),
])
def test_remote_link_never_carries_the_token(remote, link):
    assert repo.web_link(remote) == link


def test_clean_only_removes_what_can_be_rebuilt(project):
    kept = touch(project.project / "src" / "main.py")
    for name in ("node_modules/x/node_modules/y.js", "src/__pycache__/z.pyc"):
        touch(project.project / name)
    question, answer = decide(project, "xóa node_modules của dự án cũ")
    assert "2 thư mục" in question and "Đã xóa 2 thư mục" in answer
    assert kept.exists() and not list(project.project.rglob("node_modules")) and (project.project / ".git").is_dir()


# ---------- 441 đến 460 ----------
def test_picture_in_picture_and_reader(web, monkeypatch):
    states = iter(["on", "off", "none"])
    monkeypatch.setattr("local_actions.tuning._cdp", lambda *_a: {"result": {"value": next(states)}})
    assert "luôn nằm trên" in said(web, "bật hình trong hình") and "về lại trang" in said(web, "bật hình trong hình")
    assert "không có video" in said(web, "bật hình trong hình")
    monkeypatch.setattr("local_actions.tuning._focus", lambda: "Chrome")
    said(web, "bật chế độ đọc truyện")
    assert web.done[-1] == "f11"


def test_chance_and_lunch(desk):
    for _ in range(20):
        assert 1 <= int(said(desk, "chọn số ngẫu nhiên từ 1 đến 3").rsplit(" ", 1)[1]) <= 3
    assert any(dish in said(desk, "trưa nay ăn gì") for dish in router.RULES["lunch"])
    said(desk, "thêm bún chả vào danh sách quán ăn trưa")
    assert said(desk, "trưa nay ăn gì") == "Hay là bún chả?"
    said(desk, "xóa bún chả khỏi danh sách quán")
    assert "đang trống" in said(desk, "xem danh sách quán ăn trưa")


def test_marks_on_a_shot(desk):
    path = desk.home / "Pictures" / "GlassAgent" / "Màn hình 1.png"
    path.parent.mkdir()
    Image.new("RGB", (600, 400), "white").save(path)
    desk.show(path.parent, path)
    said(desk, "vẽ mũi tên vào góc trên bên phải ảnh vừa chụp")
    arrow = Image.open(path.with_name("Màn hình 1 đánh dấu.png"))
    red = [(x, y) for x in range(0, 600, 4) for y in range(0, 400, 4) if arrow.getpixel((x, y)) == capture.RED]
    assert red and min(x for x, _ in red) > 250 and max(y for _, y in red) < 250
    said(desk, "khoanh tròn giữa ảnh vừa chụp")
    said(desk, "đóng dấu ngày giờ lên ảnh chụp màn hình")
    assert len(list(path.parent.iterdir())) == 4
    undo(desk)
    assert len(list(path.parent.iterdir())) == 3


def test_text_from_picture(desk, monkeypatch):
    path = desk.home / "Pictures" / "a.png"
    Image.new("RGB", (40, 40)).save(path)
    desk.show(path.parent, path)
    monkeypatch.setattr(windows, "read_picture", lambda _p: [[{"t": "Xin"}, {"t": "chào"}], [{"t": "bạn"}]])
    work(desk, "lấy chữ trong ảnh chụp màn hình")
    assert desk.clip[0] == "Xin chào\nbạn"


def test_window_shot_follows_the_chosen_format(desk, monkeypatch):
    import mss

    class Screen:
        def __enter__(self):
            return self

        def __exit__(self, *_exc):
            pass

        def grab(self, box):
            size = (box["width"], box["height"])
            return type("Shot", (), {"size": size, "rgb": b"\x10\x20\x30" * (size[0] * size[1])})
    monkeypatch.setattr(mss, "mss", Screen)
    monkeypatch.setattr(windows, "bounds", lambda _w: (0, 0, 30, 20))
    monkeypatch.setattr(capture.time, "sleep", lambda _s: None)
    said(desk, "lưu ảnh chụp màn hình thành jpg")
    said(desk, "chụp riêng cửa sổ đang mở")
    made, = (desk.home / "Pictures" / "GlassAgent").iterdir()
    assert made.suffix == ".jpg" and Image.open(made).size == (30, 20) and "focus 1" in desk.done


def test_recording_is_finished_properly(desk, monkeypatch):
    ran = []

    class Job:
        stderr = None

        def __init__(self, command, **_kw):
            ran.append(command)
            Path(command[-1]).write_bytes(b"mkv")
            self.code = None

        def poll(self):
            return self.code

        def communicate(self, said_, timeout):
            assert said_ == b"q"
            self.code = 0
    monkeypatch.setattr(capture.subprocess, "Popen", Job)
    monkeypatch.setattr(capture, "find", lambda: "ffmpeg")
    monkeypatch.setattr(capture.time, "sleep", lambda _s: None)
    monkeypatch.setattr(capture, "ffmpeg", lambda command: Path(command[-1]).write_bytes(b"mp4"))
    assert "không quay" in work(desk, "dừng quay màn hình")
    assert "không có tiếng" in said(desk, "quay màn hình")
    assert "đang quay" in said(desk, "quay màn hình") and len(ran) == 1
    assert "Đã lưu bản quay" in work(desk, "dừng quay màn hình")
    made, = (desk.home / "Documents" / "GlassAgent" / "Quay màn hình").iterdir()
    assert made.read_bytes() == b"mp4" and capture._film is None
    undo(desk)
    assert not made.exists()


# ---------- 461 đến 471 ----------
@pytest.fixture
def linked(desk, phones, monkeypatch):
    desk.bridge = desk._local.ctx.bridge()
    desk.bridge.running = True
    desk.phone = phones["mới"]

    async def nobody():
        pass
    monkeypatch.setattr(desk.bridge, "status", dict)
    monkeypatch.setattr(desk.bridge.hub, "send_peers", nobody)
    monkeypatch.setattr(desk.bridge, "_emit_status", nobody)
    return desk


def test_pairing_code_stays_out_of_the_chat(linked):
    said(linked, "hiện mã QR để ghép thêm điện thoại")
    assert shown(linked) == {"what": "pair"}
    assert linked.bridge.token not in json.dumps(linked.events, ensure_ascii=False) + json.dumps(linked.store.list_sessions(), ensure_ascii=False)


def test_playbooks_reach_the_phones(linked):
    assert "chưa lưu quy trình nào" in said(linked, "đồng bộ quy trình sang điện thoại")
    linked.store.save_playbook("Gửi báo cáo", ["báo cáo"], "browser_cdp", ["Mở Word"])
    assert "1 quy trình" in said(linked, "đồng bộ quy trình sang điện thoại")
    assert linked.phone.got[0][0] == "playbook_list" and linked.phone.got[0][1]["playbooks"]


def test_phone_batteries(linked, monkeypatch):
    async def ask_(prompt, timeout=8.0):
        assert router.match(prompt, "android").id == router.match(prompt, "ios").id == "90"
        return {"Pixel": "Pin còn 70%"}
    monkeypatch.setattr(linked.bridge, "ask", ask_)
    assert said(linked, "điện thoại còn bao nhiêu pin") == "Pixel: Pin còn 70%"


def test_mirror_asks_and_can_rest(linked):
    assert "chưa bật" in said(linked, "tạm dừng gương thông báo")
    decide(linked, "đưa thông báo điện thoại lên máy tính", "deny")
    assert not linked.bridge.settings["phone_notices"] and not linked.phone.got
    decide(linked, "đưa thông báo điện thoại lên máy tính")
    assert linked.bridge.settings["phone_notices"] and router.match(linked.phone.got[-1][1]["prompt"], "android").id == "465"
    said(linked, "tạm dừng gương thông báo 30 phút")
    assert 1790 < linked.bridge.quiet_until - time.time() <= 1800
    said(linked, "bật lại gương thông báo")
    assert linked.bridge.quiet_until == 0
    said(linked, "tắt gương thông báo")
    assert not linked.bridge.settings["phone_notices"] and router.match(linked.phone.got[-1][1]["prompt"], "android").op == "off"


def test_focus_together(linked):
    said(linked, "tập trung 25 phút trên mọi máy")
    assert linked.timers.state()["items"][0]["kind"]
    for platform in ("android", "ios"):
        found = router.match(linked.phone.got[-1][1]["prompt"], platform)
        assert (found.id, found.args["what"], found.args["sec"]) == ("41", "focus", "1500")


def test_firewall_only_asks_when_it_is_closed(linked, monkeypatch):
    opened = []
    state = {"supported": True, "firewall": "open", "network": "private", "adapter": ""}
    monkeypatch.setattr(lan_doctor, "check", lambda _port, _host: state)
    monkeypatch.setattr(lan_doctor, "open_port", opened.append)
    assert "cho phép cổng 3777 rồi" in said(linked, "mở lại tường lửa cho cổng 3777") and not opened
    state["firewall"] = "blocked"
    decide(linked, "mở lại tường lửa cho cổng 3777")
    assert opened == [3777]


# ---------- 491 đến 500 ----------
def test_lumi_settings(desk):
    settings = desk.store.config["settings"]
    said(desk, "tắt mắt lumi nhìn theo chuột")
    said(desk, "đổi mắt lumi sang màu trắng")
    assert (desk.store.config["settings"]["lumi_gaze"], desk.store.config["settings"]["lumi_eyes"]) == (False, "white") and settings
    said(desk, "tắt smart stop khi pin yếu")
    assert desk.store.config["settings"]["smart_stop_battery"] is False
    undo(desk)
    assert desk.store.config["settings"]["smart_stop_battery"] is True
    assert "pin yếu: đang bật" in said(desk, "xem điều kiện tự dừng")


def test_temp_sessions_are_dropped(desk):
    keep, temp = desk.store.create_session("Giữ")["id"], desk.store.create_session("Tạm", temp=True)["id"]
    assert [s["id"] for s in desk.store.export_backup()["sessions"]] == [keep]
    assert desk.store.drop_temp_sessions() == [temp]
    assert [s["id"] for s in desk.store.list_sessions()] == [keep]


@pytest.mark.parametrize("say,what", [("xem lại intro mở app", "intro"), ("mở lại hướng dẫn sử dụng", "tour"), ("nghe thử hiệu ứng âm thanh", "sounds"), ("xuất ảnh lumi nét cao", "portrait")])
def test_lumi_screens(desk, say, what):
    said(desk, say)
    assert shown(desk) == {"what": what}


def test_optics_and_run_mode(linked):
    said(linked, "chép cấu hình kính lỏng")
    assert json.loads(linked.clip[0])["blur"] == DEFAULT_CONFIG["settings"]["glass_blur"]
    linked.phone.platform = "android"
    linked.bridge.clients["cũ"].platform = "android"
    said(linked, "chuyển agent sang thuần kịch bản")
    assert router.match(linked.phone.got[-1][1]["prompt"], "android").args == {"q": "script"}


def test_look_goes_back_to_white(desk):
    assert "đúng mặc định" in said(desk, "khôi phục giao diện về mặc định")
    desk.store.update_settings({"lumi_look": "dark", "glass_blur": 30, "user_name": "Quýt"})
    question, _ = decide(desk, "khôi phục giao diện về mặc định")
    now = desk.store.config["settings"]
    assert "#FFFFFF" in question and (now["lumi_look"], now["lumi_wallpaper"], now["glass_blur"], now["user_name"]) == ("light", "white", 14, "Quýt")
    undo(desk)
    assert desk.store.config["settings"]["lumi_look"] == "dark"


# ---------- qua API ----------
def test_unlock_picture_and_temp_sessions(desk, monkeypatch):
    from fastapi.testclient import TestClient

    import main
    monkeypatch.setattr(windows, "hello_ready", lambda: True)
    monkeypatch.setattr(windows, "hello", lambda _why: False)
    with TestClient(main.app, headers={"X-Glass-Token": main.AUTH_TOKEN}) as client:
        assert client.post("/api/unlock").json() == {"ok": False}
        monkeypatch.setattr(windows, "hello_ready", lambda: False)  # đã gỡ Windows Hello thì không nhốt chủ máy ở ngoài
        assert client.post("/api/unlock").json() == {"ok": True}
        assert client.post("/api/lumi-picture", content=b"GIF89a").status_code == 400
        png = b"\x89PNG\r\n\x1a\n" + b"0" * 20
        assert Path(client.post("/api/lumi-picture", content=png).json()["path"]).read_bytes() == png
        temp = client.post("/api/sessions", json={"title": "Phiên tạm", "temp": True}).json()["session"]["id"]
    assert temp not in [s["id"] for s in main.store.list_sessions()]
