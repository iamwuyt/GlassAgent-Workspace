"""Nhóm 39 và 40: thiết bị cắm vào máy, đèn trong nhà, nguồn điện và phần cứng Windows."""
from __future__ import annotations

import ipaddress
import os
import socket
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, List, Optional
from urllib.parse import urlsplit

from . import calc, clock, files, windows
from .common import keep, kept
from .registry import Context, LocalError, Plan, action, careful
from .router import Match

LAMPS = {"lampon": "bật đèn", "lampoff": "tắt đèn", "lampwork": "cảnh đèn làm việc", "lamprelax": "cảnh đèn thư giãn"}
LAMP_LINK = {"lampon": "webhook bật đèn", "lampoff": "webhook tắt đèn", "lampwork": "webhook đèn làm việc", "lamprelax": "webhook đèn thư giãn"}
POWER = {"high": "8c5e7fda-e8bf-4a96-9a85-a6e23a8c635c", "balanced": "381b4222-f694-41f0-9685-ff5bb260df2e", "saver": "a1841308-3541-4fab-bc81-f71556f20b4a"}
POWER_NAMES = {"high": "Hiệu năng cao", "balanced": "Cân bằng", "saver": "Tiết kiệm điện"}
CLOUD_BACK = "Chạy lại OneDrive"


# ---------- nhóm 39 ----------
@action("383")
def battery_levels(_m: Match, _ctx: Context) -> str:
    found = windows.bluetooth_batteries()
    if not found:
        return "Không có thiết bị Bluetooth nào đang báo pin cho Windows. Nhiều tai nghe chỉ báo pin trong ứng dụng của hãng."
    return "Pin thiết bị Bluetooth:\n" + "\n".join(f"{name}: {level}%" for name, level in found.items())


def at_home(link: str) -> bool:
    """Địa chỉ nằm trong mạng nhà hoặc trên máy này."""
    try:
        found = {ipaddress.ip_address(item[4][0]) for item in socket.getaddrinfo(urlsplit(link).hostname or "", None)}
    except (OSError, ValueError):
        return False
    return bool(found) and all(ip.is_private or ip.is_loopback for ip in found)


@action("384")
def lamp(m: Match, ctx: Context) -> str:
    key = m.data["key"]
    if m.op == "save":
        link = m.args["text"].strip()
        parts = urlsplit(link)
        if parts.scheme not in ("http", "https") or not parts.hostname:
            raise LocalError("Webhook cần là một link http hoặc https, ví dụ http://192.168.1.10:8123/api/webhook/den-ban")
        if parts.scheme == "http" and not at_home(link):
            raise LocalError("Link http chỉ dùng được cho thiết bị trong mạng nhà. Ra Internet thì cần https.")
        return keep(ctx, f"Lưu {LAMP_LINK[key]}", key, link, f"Đã lưu {LAMP_LINK[key]}. Từ giờ bạn chỉ cần nói \"{LAMPS[key]}\".")
    link = kept(ctx, key)
    if not link:
        raise LocalError(f"Mình điều khiển đèn qua webhook của Home Assistant hoặc hub trong nhà. Bạn lưu một lần: \"{LAMP_LINK[key]} là http://192.168.1.10:8123/api/webhook/...\".")
    import httpx

    try:
        with httpx.Client(timeout=5, trust_env=not at_home(link)) as web:
            code = web.post(link).status_code
    except httpx.HTTPError as exc:
        raise LocalError("Đèn không trả lời. Bạn xem hub có đang bật và cùng mạng nhà không nhé.") from exc
    if code >= 400:
        raise LocalError(f"Hub từ chối lệnh (mã {code}). Bạn kiểm tra lại webhook đã lưu nhé.")
    return f"Đã gửi lệnh {LAMPS[key]}."


@action("387")
def eject(_m: Match, _ctx: Context) -> str:
    drives = windows.usb_drives()
    if not drives:
        raise LocalError("Không thấy ổ USB nào đang cắm.")
    for drive in drives:
        windows.eject(drive)
    stuck = [str(d)[:2] for d in drives if d.exists()]
    if stuck:
        raise LocalError(f"Ổ {', '.join(stuck)} đang có tệp mở nên Windows chưa cho rút. Bạn đóng tệp rồi thử lại nhé.")
    return f"Đã ngắt {'ổ' if len(drives) == 1 else f'{len(drives)} ổ'} {', '.join(str(d)[:2] for d in drives)}, bạn rút ra được rồi."


@action("388")
def printers(_m: Match, _ctx: Context) -> str:
    found = windows.printers()
    if not found:
        return "Máy này chưa cài máy in nào."
    ready = sorted((p for p in found if not p["offline"]), key=lambda p: not p["default"])
    if not ready:
        return "Tất cả máy in đang ngoại tuyến: " + ", ".join(p["name"] for p in found) + "."
    away = [p["name"] for p in found if p["offline"]]
    return "Máy in đang sẵn sàng:\n" + "\n".join(p["name"] + (" (mặc định)" if p["default"] else "") for p in ready) + (f"\nNgoại tuyến: {', '.join(away)}." if away else "")


@action("390")
def cast(_m: Match, _ctx: Context) -> str:
    windows.press("win", "k")
    return "Đã mở khung Truyền của Windows, bạn chọn TV hoặc máy chiếu nhé."


# ---------- nhóm 40 ----------
@action("392")
def drives(_m: Match, _ctx: Context) -> str:
    import psutil

    lines, low = [], []
    for part in psutil.disk_partitions():
        if "cdrom" in part.opts or not part.fstype:
            continue
        try:
            usage = psutil.disk_usage(part.mountpoint)
        except OSError:  # ổ khóa BitLocker hoặc khe thẻ trống
            continue
        name = part.device.rstrip("\\")
        lines.append(f"{name} còn {files.size(usage.free)} trên {files.size(usage.total)}")
        if usage.free < usage.total * 0.1:
            low.append(name)
    if not lines:
        raise LocalError("Không đọc được ổ đĩa nào.")
    return "\n".join(lines) + (f"\n{', '.join(low)} sắp đầy, bạn dọn bớt nhé." if low else "")


def _plan_in_use() -> str:
    code, said = windows.run(["powercfg", "/getactivescheme"])
    return next((word for word in said.split() if len(word) == 36 and word.count("-") == 4), "") if not code else ""


def _use_plan(guid: str) -> None:
    code, _ = windows.run(["powercfg", "/setactive", guid])
    if code:
        raise OSError("Windows không đổi được chế độ nguồn.")


def _power(ctx: Context, kind: str) -> str:
    windows.need_windows()
    before = _plan_in_use()
    if before.lower() == POWER[kind]:
        return f"Máy đang ở chế độ nguồn {POWER_NAMES[kind]} rồi."
    try:
        _use_plan(POWER[kind])
    except OSError as exc:  # nhiều laptop mới chỉ có gói Cân bằng
        windows.open_target("ms-settings:powersleep")
        raise LocalError(f"Máy này không có gói {POWER_NAMES[kind]}. Mình đã mở trang Nguồn điện, bạn chỉnh ở mục Chế độ nguồn nhé.") from exc
    if before:
        ctx.on_undo("Đổi chế độ nguồn", lambda: _use_plan(before))
    return f"Đã chuyển sang chế độ nguồn {POWER_NAMES[kind]}."


@action("393")
def power_high(_m: Match, ctx: Context) -> str:
    return _power(ctx, "high")


@action("394")
def power_calm(m: Match, ctx: Context) -> str:
    return _power(ctx, "saver" if m.op == "saver" else "balanced")


@careful("395")
def thumbnails(_m: Match, _ctx: Context) -> Plan:
    windows.need_windows()

    def do() -> str:
        windows.restart_explorer(_forget_thumbnails)
        return "Đã xóa bộ nhớ đệm ảnh thu nhỏ. Lần đầu mở lại thư mục ảnh sẽ hơi chậm vì Windows dựng lại ảnh xem trước."
    return Plan("Xóa bộ nhớ đệm ảnh thu nhỏ. Thanh tác vụ và các cửa sổ thư mục sẽ đóng rồi mở lại trong vài giây. Tệp của bạn không bị đụng tới.", do)


def _forget_thumbnails() -> None:
    for path in (Path(os.environ["LOCALAPPDATA"]) / "Microsoft/Windows/Explorer").glob("thumbcache_*.db"):
        try:
            path.unlink()
        except OSError:  # chương trình khác còn giữ, Windows tự dọn sau
            continue


def battery_wear(report: str) -> Optional[str]:
    """Đọc báo cáo pin của powercfg."""
    def number(box: Any, name: str) -> int:
        node = next((n for n in box.iter() if n.tag.rpartition("}")[2] == name), None)
        return int(node.text) if node is not None and (node.text or "").strip().isdecimal() else 0
    lines = []
    for box in (n for n in ET.fromstring(report).iter() if n.tag.rpartition("}")[2] == "Battery"):
        design, full, rounds = (number(box, name) for name in ("DesignCapacity", "FullChargeCapacity", "CycleCount"))
        if design and full:
            health = min(100, round(full * 100 / design))
            lines.append(f"Pin còn {health}% dung lượng so với lúc mới ({calc.pretty(full)} trên {calc.pretty(design)} mWh), chai khoảng {100 - health}%"
                         + (f", đã sạc {calc.pretty(rounds)} vòng." if rounds else "."))
    return "\n".join(lines) or None


@action("396")
def wear(_m: Match, _ctx: Context) -> str:
    windows.need_windows()
    with tempfile.TemporaryDirectory() as box:
        path = Path(box) / "pin.xml"
        code, _ = windows.run(["powercfg", "/batteryreport", "/xml", "/output", str(path)], 40)
        said = battery_wear(path.read_text(encoding="utf-8-sig")) if not code and path.is_file() else None
    if not said:
        raise LocalError("Windows không đọc được pin. Máy để bàn thì không có pin để xem.")
    return said


@action("398")
def hardware(_m: Match, _ctx: Context) -> str:
    box = windows.hardware()
    lines = [f"Máy: {box['model'].strip()}", f"Chip: {box['cpu'].strip()}, {box['cores']} nhân {box['threads']} luồng",
             f"RAM: {round(box['ram'] / 1024 ** 3)} GB", f"Card hình: {', '.join(n for n in box['gpu'] if n) or 'không rõ'}", f"Windows: {box['os']}, bản dựng {box['build']}"]
    return "\n".join(lines)


def _onedrive() -> Optional[str]:
    places = [Path(os.environ[root]) / "Microsoft OneDrive/OneDrive.exe" for root in ("ProgramFiles", "ProgramFiles(x86)") if os.environ.get(root)]
    places += [Path(os.environ["LOCALAPPDATA"]) / "Microsoft/OneDrive/OneDrive.exe"] if os.environ.get("LOCALAPPDATA") else []
    return next((str(p) for p in places if p.is_file()), None)


def _programs() -> List[str]:
    import psutil

    return [str(p.info["name"] or "").lower() for p in psutil.process_iter(["name"])]


@action("399")
def cloud(m: Match, ctx: Context) -> str:
    windows.need_windows()
    exe = _onedrive()
    if m.op == "off":
        ctx.timers.cancel(label=CLOUD_BACK)
        if not exe:
            raise LocalError("Không thấy OneDrive trên máy này.")
        windows.start([exe, "/background"])
        return "OneDrive đang đồng bộ trở lại."
    running = _programs()
    drive = " Google Drive không nhận lệnh từ ứng dụng khác, bạn bấm biểu tượng của nó ở khay hệ thống, chọn bánh răng rồi Tạm dừng đồng bộ nhé." if "googledrivefs.exe" in running else ""
    if not exe or "onedrive.exe" not in running:
        raise LocalError(drive.strip() or "OneDrive và Google Drive đều đang không chạy.")
    seconds = int(m.args["sec"])
    windows.start([exe, "/shutdown"])
    ctx.timers.cancel(label=CLOUD_BACK)
    ctx.timers.add("later", CLOUD_BACK, seconds=seconds, then="chạy lại onedrive")
    ctx.on_undo("Tạm dừng OneDrive", lambda: (ctx.timers.cancel(label=CLOUD_BACK), windows.start([exe, "/background"])))
    return f"OneDrive dừng đồng bộ {clock.spoken_length(seconds)}, hết giờ mình bật lại.{drive}"


@action("448")
def game_mode(m: Match, ctx: Context) -> str:
    path, name, on = r"Software\Microsoft\GameBar", "AutoGameModeEnabled", int(m.op == "on")
    before = windows.registry_number(path, name)
    windows.registry_number(path, name, on)
    ctx.on_undo("Bật tắt Game Mode", lambda: windows.registry_number(path, name, 1 if before is None else before))
    return "Đã bật Game Mode của Windows." if on else "Đã tắt Game Mode của Windows."
