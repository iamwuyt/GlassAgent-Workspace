"""Các lời gọi thẳng vào Windows, gom một chỗ để kiểm thử thay được."""
from __future__ import annotations

import ctypes
import os
import subprocess
import sys
import uuid
from pathlib import Path
from typing import Any, List, Optional, Tuple

NOT_WINDOWS = "Tác vụ này chỉ chạy trên Windows."

VK = {"play": 0xB3, "next": 0xB0, "prev": 0xB1}


def need_windows() -> None:
    if sys.platform != "win32":
        raise OSError(NOT_WINDOWS)


# ---------- âm lượng (Core Audio, gọi thẳng để không cần thêm thư viện) ----------
class _GUID(ctypes.Structure):
    _fields_ = [("raw", ctypes.c_ubyte * 16)]

    def __init__(self, text: str) -> None:
        super().__init__((ctypes.c_ubyte * 16)(*uuid.UUID(text).bytes_le))


def _method(pointer: ctypes.c_void_p, index: int, *types: Any) -> Any:
    """Hàm thứ `index` trong bảng hàm ảo của một đối tượng COM. HRESULT lỗi tự thành OSError."""
    table = ctypes.cast(pointer, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
    function = ctypes.WINFUNCTYPE(ctypes.HRESULT, ctypes.c_void_p, *types)(table[index])  # type: ignore[attr-defined]
    return lambda *args: function(pointer, *args)


def _release(pointer: ctypes.c_void_p) -> None:
    if pointer:
        table = ctypes.cast(pointer, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
        ctypes.WINFUNCTYPE(ctypes.c_ulong, ctypes.c_void_p)(table[2])(pointer)  # type: ignore[attr-defined]


class Speaker:
    """Loa mặc định của máy."""

    def __enter__(self) -> "Speaker":
        need_windows()
        ole = ctypes.windll.ole32  # type: ignore[attr-defined]
        self._started = ole.CoInitializeEx(None, 0) in (0, 1)
        self._owned: List[ctypes.c_void_p] = []
        try:
            enumerator, device, self._volume = (ctypes.c_void_p() for _ in range(3))
            create = ole.CoCreateInstance
            create.restype = ctypes.HRESULT
            create(ctypes.byref(_GUID("BCDE0395-E52F-467C-8E3D-C4579291692E")), None, 23,
                   ctypes.byref(_GUID("A95664D2-9614-4F35-A746-DE8DB63617E6")), ctypes.byref(enumerator))
            self._owned.append(enumerator)
            _method(enumerator, 4, ctypes.c_int, ctypes.c_int, ctypes.c_void_p)(0, 1, ctypes.byref(device))
            self._owned.append(device)
            _method(device, 3, ctypes.c_void_p, ctypes.c_uint, ctypes.c_void_p, ctypes.c_void_p)(
                ctypes.byref(_GUID("5CDF2C82-841E-4546-9722-0CF74078229A")), 23, None, ctypes.byref(self._volume))
            self._owned.append(self._volume)
        except OSError as exc:
            self.__exit__()
            raise OSError("Không thấy loa hay tai nghe nào đang nối với máy.") from exc
        return self

    def __exit__(self, *_exc: Any) -> None:
        for pointer in reversed(self._owned):
            _release(pointer)
        if self._started:
            ctypes.windll.ole32.CoUninitialize()  # type: ignore[attr-defined]

    @property
    def level(self) -> int:
        value = ctypes.c_float()
        _method(self._volume, 9, ctypes.c_void_p)(ctypes.byref(value))
        return round(value.value * 100)

    @level.setter
    def level(self, percent: int) -> None:
        _method(self._volume, 7, ctypes.c_float, ctypes.c_void_p)(percent / 100, None)

    @property
    def muted(self) -> bool:
        value = ctypes.c_int()
        _method(self._volume, 15, ctypes.c_void_p)(ctypes.byref(value))
        return bool(value.value)

    @muted.setter
    def muted(self, on: bool) -> None:
        _method(self._volume, 14, ctypes.c_int, ctypes.c_void_p)(int(on), None)


# ---------- độ sáng ----------
def powershell(script: str, timeout: float = 15) -> str:
    need_windows()
    done = subprocess.run(
        ["powershell", "-NoProfile", "-NonInteractive", "-Command", "$ErrorActionPreference='Stop';" + script],
        capture_output=True, text=True, timeout=timeout, creationflags=0x08000000,
    )
    if done.returncode:
        raise OSError(done.stderr.strip()[:200] or "PowerShell báo lỗi")
    return done.stdout.strip()


def _monitors() -> List[Tuple[Any, int, int, int]]:
    """Màn hình rời chỉnh được qua dây tín hiệu (DDC/CI): (tay cầm, thấp nhất, hiện tại, cao nhất)."""
    from ctypes import wintypes

    class Physical(ctypes.Structure):
        _fields_ = [("handle", wintypes.HANDLE), ("name", wintypes.WCHAR * 128)]

    user32, dxva2 = ctypes.windll.user32, ctypes.windll.dxva2  # type: ignore[attr-defined]
    screens: List[int] = []
    callback = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HMONITOR, wintypes.HDC, ctypes.c_void_p, wintypes.LPARAM)(  # type: ignore[attr-defined]
        lambda monitor, _dc, _rect, _data: screens.append(monitor) or True)
    user32.EnumDisplayMonitors(None, None, callback, 0)
    found = []
    for screen in screens:
        count = wintypes.DWORD()
        if not dxva2.GetNumberOfPhysicalMonitorsFromHMONITOR(wintypes.HMONITOR(screen), ctypes.byref(count)):
            continue
        items = (Physical * count.value)()
        if not dxva2.GetPhysicalMonitorsFromHMONITOR(wintypes.HMONITOR(screen), count, items):
            continue
        for item in items:
            low, now, high = wintypes.DWORD(), wintypes.DWORD(), wintypes.DWORD()
            handle = wintypes.HANDLE(item.handle)
            if dxva2.GetMonitorBrightness(handle, ctypes.byref(low), ctypes.byref(now), ctypes.byref(high)) and high.value > low.value:
                found.append((handle, low.value, now.value, high.value))
            else:
                dxva2.DestroyPhysicalMonitor(handle)
    return found


def set_brightness(target: Optional[int], change: int = 0) -> int:
    """Đặt độ sáng (0 đến 100) hoặc tăng giảm `change`. Trả về mức mới."""
    need_windows()
    want = "$now" if target is None else str(target)
    try:  # màn hình liền của laptop
        return int(powershell(
            "$now=(Get-CimInstance -Namespace root/WMI WmiMonitorBrightness | Select-Object -First 1).CurrentBrightness;"
            f"$to=[Math]::Max(5,[Math]::Min(100,{want}+({change})));"
            "Get-CimInstance -Namespace root/WMI WmiMonitorBrightnessMethods | Invoke-CimMethod -MethodName WmiSetBrightness "
            "-Arguments @{Timeout=[uint32]1;Brightness=[byte]$to} | Out-Null;$to"
        ))
    except (OSError, ValueError, subprocess.SubprocessError):
        pass
    monitors, level = _monitors(), 0
    if not monitors:
        raise OSError("Màn hình này không cho phần mềm chỉnh độ sáng. Bạn chỉnh bằng nút trên màn hình giúp mình nhé.")
    dxva2 = ctypes.windll.dxva2  # type: ignore[attr-defined]
    for handle, low, now, high in monitors:
        percent = (now - low) * 100 / (high - low) if target is None else target
        level = round(max(5, min(100, percent + change)))
        dxva2.SetMonitorBrightness(handle, low + round((high - low) * level / 100))
        dxva2.DestroyPhysicalMonitor(handle)
    return level


# ---------- việc lặt vặt ----------
def lock() -> None:
    need_windows()
    if not ctypes.windll.user32.LockWorkStation():  # type: ignore[attr-defined]
        raise OSError("Windows không cho khóa màn hình lúc này.")


def press(key: str) -> None:
    """Bấm một phím nhạc trên bàn phím."""
    need_windows()
    user32 = ctypes.windll.user32  # type: ignore[attr-defined]
    user32.keybd_event(VK[key], 0, 1, 0)
    user32.keybd_event(VK[key], 0, 3, 0)


def open_target(target: str) -> None:
    """Mở một địa chỉ, trang cài đặt (ms-settings:) hoặc tệp bằng Windows."""
    need_windows()
    os.startfile(target)  # type: ignore[attr-defined]


def shortcuts() -> List[Tuple[str, str]]:
    """Các app trong Start Menu: (tên, thứ để mở)."""
    need_windows()
    folders = [Path(os.environ.get(base, "")) / "Microsoft/Windows/Start Menu/Programs" for base in ("APPDATA", "PROGRAMDATA")]
    found = [(p.stem, str(p)) for folder in folders if folder.is_dir() for p in folder.rglob("*") if p.suffix.lower() in (".lnk", ".url")]
    try:  # app từ Microsoft Store không có tệp lối tắt
        for line in powershell("[Console]::OutputEncoding=[Text.Encoding]::UTF8;Get-StartApps | ForEach-Object { $_.Name + '|' + $_.AppID }").splitlines():
            name, _, app_id = line.partition("|")
            if app_id:
                found.append((name.strip(), "shell:AppsFolder\\" + app_id.strip()))
    except (OSError, subprocess.SubprocessError):
        pass
    return found
