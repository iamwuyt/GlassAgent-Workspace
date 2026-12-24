"""Nhóm 14: mạng, Wi-Fi và bảo mật."""
from __future__ import annotations

import re
import secrets
import string
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from . import files, windows
from .lan import _phones
from .registry import Context, LocalError, Plan, action, careful, slow, stopped
from .router import Match

LENGTH = 16
SIGNS = "!@#$%&*-_=+?"
VIRTUAL = ("lo", "loopback", "vethernet", "vmware", "virtualbox", "docker", "bluetooth", "tailscale", "br-")
SECRET_NOTE = "Mật khẩu chỉ nằm trong clipboard: mình không hiện, không ghi lại và không gửi sang máy khác."


def addresses() -> List[Tuple[str, str]]:
    """(tên cổng mạng, địa chỉ IPv4) của các kết nối đang dùng."""
    import socket

    import psutil

    up = {name for name, stats in psutil.net_if_stats().items() if stats.isup and not name.lower().startswith(VIRTUAL)}
    return [(name, a.address) for name, found in psutil.net_if_addrs().items() if name in up
            for a in found if a.family == socket.AF_INET and not a.address.startswith(("127.", "169.254."))]


def wifi() -> Tuple[str, Optional[int]]:
    """Tên Wi-Fi và độ mạnh sóng theo phần trăm. Tên rỗng: không nối Wi-Fi hoặc Windows chưa cho xem."""
    try:
        _, said = windows.run(["netsh", "wlan", "show", "interfaces"])
    except (OSError, ValueError):
        return "", None
    name = re.search(r"^\s*SSID\s*:\s*(.+?)\s*$", said, re.M)
    signal = re.search(r":\s*(\d{1,3})\s?%", said)
    return name[1] if name else "", int(signal[1]) if signal else None


@action("131")
def where(_m: Match, _ctx: Context) -> str:
    found = addresses()
    if not found:
        raise LocalError("Máy tính chưa nối mạng nào.")
    name = wifi()[0]
    return "\n".join([f"Địa chỉ IP nội mạng: {', '.join(f'{ip} ({port})' for port, ip in found)}.",
                      f"Wi-Fi đang nối: {name}." if name else "Không đọc được tên Wi-Fi: máy đang dùng dây mạng, hoặc Windows đang tắt quyền Vị trí."])


@action("132")
def flush_dns(_m: Match, _ctx: Context) -> str:
    windows.need_windows()
    code, said = windows.run(["ipconfig", "/flushdns"])
    if code:
        raise LocalError(f"Windows không xóa được bộ nhớ đệm DNS: {said.strip()[:160]}")
    return "Đã xóa bộ nhớ đệm DNS. Bạn tải lại trang web nhé."


@action("133")
def lan_port(_m: Match, ctx: Context) -> str:
    import lan_doctor

    bridge = ctx.bridge()
    if not bridge or not bridge.running:
        raise LocalError("Phần nối điện thoại đang tắt nên chưa có cổng nào mở. Bạn bật ở Cài đặt, Thiết bị nhé.")
    found = lan_doctor.check(bridge.port, bridge.pairing()["host"])
    head = f"Cổng {bridge.port} đang mở trên máy này"
    if found.get("firewall") == "blocked":
        return f"{head}, nhưng Tường lửa Windows đang chặn. Bạn vào Cài đặt, Thiết bị rồi bấm Mở cổng nhé."
    if found.get("network") == "public":
        return f"{head}, nhưng Windows đang coi mạng này là mạng Công cộng nên điện thoại có thể không vào được. Bạn đổi sang mạng Riêng nhé."
    return f"{head}" + (" và Tường lửa Windows không chặn." if found.get("firewall") == "open" else ". Mình không đọc được trạng thái Tường lửa.")


def password() -> str:
    """16 ký tự có đủ chữ hoa, chữ thường, số và ký hiệu, bỏ các ký tự dễ nhìn nhầm."""
    kinds = [re.sub("[Il1O0o]", "", kind) for kind in (string.ascii_lowercase, string.ascii_uppercase, string.digits)] + [SIGNS]
    out = [secrets.choice(kind) for kind in kinds] + [secrets.choice("".join(kinds)) for _ in range(LENGTH - len(kinds))]
    secrets.SystemRandom().shuffle(out)
    return "".join(out)


@action("134")
def new_password(_m: Match, _ctx: Context) -> str:
    windows.write_secret(password())
    return f"Đã tạo mật khẩu {LENGTH} ký tự, bạn dán vào chỗ cần dùng và lưu lại ngay nhé. {SECRET_NOTE}"


@slow("135", "Đang nén và khóa bằng mật khẩu…")
def locked_zip(_m: Match, ctx: Context) -> str:
    import pyzipper

    folder, chosen = files.explorer()
    sources = chosen or [folder]
    base = sources[0].parent
    if base == sources[0]:
        raise LocalError("Mình không nén cả ổ đĩa. Bạn chọn thư mục hoặc tệp cần nén nhé.")
    name = (sources[0].stem if sources[0].is_file() else sources[0].name) if len(sources) == 1 else base.name or "Tệp"
    target, code, count = files.free_name(base / f"{name} có mật khẩu.zip"), password(), 0
    try:
        with pyzipper.AESZipFile(target, "w", compression=pyzipper.ZIP_DEFLATED, encryption=pyzipper.WZ_AES, strict_timestamps=False) as box:
            box.setpassword(code.encode())
            for source in sources:
                for path in files._inside(source):
                    if stopped():
                        raise LocalError("Đã dừng, mình đã xóa tệp đang làm dở.")
                    if path != target:
                        box.write(path, str(path.relative_to(base)))
                        count += 1
        if not count:
            raise LocalError("Thư mục này đang trống nên không có gì để nén.")
        windows.write_secret(code)
    except BaseException:
        files.discard(target)
        raise
    ctx.on_undo("Nén kèm mật khẩu", lambda: files.discard(target))
    return (f"Đã nén {count} tệp thành {target} và khóa bằng mật khẩu AES-256.\n"
            f"Bạn dán mật khẩu ra chỗ an toàn NGAY, mất là không mở lại được. {SECRET_NOTE}\n"
            "Mở tệp này bằng 7-Zip hoặc WinRAR, Windows không tự mở được. Tên các tệp bên trong vẫn nhìn thấy được. Tệp gốc vẫn còn nguyên.")


def _router() -> str:
    return windows.powershell("(Get-NetRoute -DestinationPrefix 0.0.0.0/0 | Sort-Object RouteMetric | Select-Object -First 1).NextHop")


@action("136")
def signal(_m: Match, _ctx: Context) -> str:
    name, strength = wifi()
    parts = []
    if strength is not None:
        level = "rất tốt" if strength >= 80 else "ổn" if strength >= 55 else "yếu, bạn thử lại gần cục phát hơn"
        parts.append(f"Sóng Wi-Fi{f' {name}' if name else ''}: {strength}%, {level}.")
    else:
        parts.append("Không đọc được sóng Wi-Fi, có thể máy đang dùng dây mạng.")
    try:
        router = _router()
        times = [int(t) for t in re.findall(r"[=<]\s?(\d+)\s?ms", windows.run(["ping", "-n", "4", "-w", "1000", router])[1])[:4]] if router else []
    except OSError:
        router, times = "", []
    if times:
        parts.append(f"Độ trễ tới cục phát {router}: {round(sum(times) / len(times))} ms.")
    elif router:
        parts.append(f"Cục phát {router} không trả lời ping, nhiều nhà mạng tắt sẵn tính năng này.")
    else:
        parts.append("Máy chưa nối tới cục phát nào.")
    return " ".join(parts)


@action("138")
def alive(m: Match, _ctx: Context) -> str:
    import httpx

    site, started = m.args["site"], time.monotonic()
    try:
        with httpx.Client(timeout=10, follow_redirects=True, headers={"User-Agent": "Mozilla/5.0"}) as web:
            answer = web.head(f"https://{site}")
            if answer.status_code >= 400:  # nhiều trang không nhận kiểu hỏi HEAD
                with web.stream("GET", f"https://{site}") as again:
                    answer = again
    except httpx.TimeoutException as exc:
        raise LocalError(f"{site} không trả lời sau 10 giây.") from exc
    except (httpx.HTTPError, httpx.InvalidURL, ValueError) as exc:
        reason = "chứng chỉ bảo mật của trang bị lỗi" if "CERTIFICATE" in str(exc).upper() else "sai tên miền, trang đang sập hoặc máy mất mạng"
        raise LocalError(f"Không vào được {site}: {reason}.") from exc
    took, code = round((time.monotonic() - started) * 1000), answer.status_code
    if code < 400:
        return f"{site} đang sống, trả lời sau {took} ms (mã {code})."
    if code in (401, 403, 429):
        return f"{site} đang sống nhưng từ chối câu hỏi tự động (mã {code})."
    return f"{site} có trả lời nhưng đang báo lỗi {code}" + (", máy chủ của trang gặp sự cố." if code >= 500 else ".")


@careful("139")
def cut_all(_m: Match, ctx: Context) -> Plan:
    bridge = ctx.bridge()
    if not bridge or not bridge.running:
        return Plan("", lambda: "Phần nối điện thoại đang tắt nên không có kết nối nào.")
    count = len(_phones(ctx))

    def do() -> str:
        ctx.wait(bridge.regenerate_token())
        return f"Đã ngắt {count} máy và đổi mã ghép đôi. Muốn nối lại, bạn quét mã QR mới ở Cài đặt, Thiết bị."
    return Plan(f"Ngắt {count} máy đang nối và đổi mã ghép đôi. Mọi điện thoại đã ghép sẽ phải quét mã QR mới. Việc này không hoàn tác được.", do)


@action("140")
def who(_m: Match, ctx: Context) -> str:
    found = _phones(ctx)
    if not found:
        return "Chưa có điện thoại nào đang nối với máy tính này."
    lines: List[Dict[str, Any]] = [{"name": c.device_name, "safe": "đã mã hóa" if c.secure else "chưa mã hóa",
                                    "late": f", độ trễ {c.latency_ms} ms" if c.latency_ms is not None else ""} for c in found]
    return f"Đang có {len(found)} máy nối vào:\n" + "\n".join(f"{i}. {x['name']}, {x['safe']}{x['late']}" for i, x in enumerate(lines, 1))
