"""Nhóm 9 và 10: tình trạng máy, điểm phát Wi-Fi, tính nhanh."""
from __future__ import annotations

import os
import shutil
from pathlib import Path

from . import calc, windows
from .registry import Context, action
from .router import Match


def _battery() -> str:
    import psutil

    battery = psutil.sensors_battery() if hasattr(psutil, "sensors_battery") else None
    if battery is None:
        return "Máy này không có pin, đang dùng điện trực tiếp"
    return f"Pin {round(battery.percent)}%, " + ("đang cắm sạc" if battery.power_plugged else "không cắm sạc")


def _disk() -> str:
    usage = shutil.disk_usage(Path(os.environ.get("SystemDrive", "") + os.sep))
    return f"Ổ đĩa hệ thống còn trống {calc.pretty(round(usage.free / 1024 ** 3, 1))} GB trên {round(usage.total / 1024 ** 3)} GB"


def _network() -> str:
    import psutil

    skip = ("lo", "loopback", "vethernet", "vmware", "virtualbox", "docker", "bluetooth", "tailscale")
    up = [name for name, stats in psutil.net_if_stats().items() if stats.isup and not name.lower().startswith(skip)]
    return "Mạng: đang nối qua " + ", ".join(up[:2]) if up else "Mạng: chưa kết nối"


@action("90")
def status(m: Match, _ctx: Context) -> str:
    import psutil

    what = m.args["what"]
    parts = {"pin": [_battery], "disk": [_disk], "net": [_network]}.get(what) or [
        _battery, _disk, lambda: f"RAM đang dùng {round(psutil.virtual_memory().percent)}%", _network]
    return "\n".join(part() + "." for part in parts)


@action("88")
def hotspot(_m: Match, _ctx: Context) -> str:
    windows.open_target("ms-settings:network-mobilehotspot")
    return "Đã mở trang Điểm phát sóng di động, bạn gạt công tắc ở đầu trang nhé."


@action("99")
def calculate(m: Match, _ctx: Context) -> str:
    return m.args["out"] if m.op == "convert" else f"{m.args['expr']} = {m.args['out']}"
