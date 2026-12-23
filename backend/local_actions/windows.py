"""Các lời gọi thẳng vào Windows, gom một chỗ để kiểm thử thay được."""
from __future__ import annotations

import ctypes
import json
import os
import subprocess
import sys
import threading
import time
import uuid
from pathlib import Path
from typing import Any, Callable, Collection, Dict, List, NamedTuple, Optional, Set, Tuple

NOT_WINDOWS = "Tác vụ này chỉ chạy trên Windows."

VK = {
    "play": 0xB3, "next": 0xB0, "prev": 0xB1, "ctrl": 0x11, "shift": 0x10, "win": 0x5B, "esc": 0x1B, "left": 0x25, "right": 0x27,
    "+": 0xBB, "0": 0x30, "p": 0x50, "c": 0x43, "d": 0x44, "l": 0x4C, "r": 0x52, "t": 0x54,
    "b": 0x42, "o": 0x4F, "9": 0x39, "f5": 0x74, "f11": 0x7A, "k": 0x4B, "space": 0x20, "down": 0x28,
}
EXTENDED = {"play", "next", "prev", "win", "left", "right", "down"}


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


def _create(clsid: str, iid: str) -> ctypes.c_void_p:
    made = ctypes.c_void_p()
    create = ctypes.windll.ole32.CoCreateInstance  # type: ignore[attr-defined]
    create.restype = ctypes.HRESULT
    create(ctypes.byref(_GUID(clsid)), None, 23, ctypes.byref(_GUID(iid)), ctypes.byref(made))
    return made


def _enumerator() -> ctypes.c_void_p:
    return _create("BCDE0395-E52F-467C-8E3D-C4579291692E", "A95664D2-9614-4F35-A746-DE8DB63617E6")


class Speaker:
    """Loa mặc định của máy."""
    flow = 0
    missing = "Không thấy loa hay tai nghe nào đang nối với máy."

    def __enter__(self) -> "Speaker":
        need_windows()
        ole = ctypes.windll.ole32  # type: ignore[attr-defined]
        self._started = ole.CoInitializeEx(None, 0) in (0, 1)
        self._owned: List[ctypes.c_void_p] = []
        try:
            device, self._volume = ctypes.c_void_p(), ctypes.c_void_p()
            enumerator = _enumerator()
            self._owned.append(enumerator)
            _method(enumerator, 4, ctypes.c_int, ctypes.c_int, ctypes.c_void_p)(self.flow, 1, ctypes.byref(device))
            self._owned.append(device)
            _method(device, 3, ctypes.c_void_p, ctypes.c_uint, ctypes.c_void_p, ctypes.c_void_p)(
                ctypes.byref(_GUID("5CDF2C82-841E-4546-9722-0CF74078229A")), 23, None, ctypes.byref(self._volume))
            self._owned.append(self._volume)
        except OSError as exc:
            self.__exit__()
            raise OSError(self.missing) from exc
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


class Microphone(Speaker):
    """Micro mặc định của máy."""
    flow = 1
    missing = "Không thấy micro nào đang nối với máy."


class Output(NamedTuple):
    id: str
    name: str
    current: bool


def _take_text(pointer: ctypes.c_void_p) -> str:
    """Đọc chuỗi do Windows cấp phát rồi trả lại bộ nhớ."""
    text = ctypes.wstring_at(pointer) if pointer else ""
    ctypes.windll.ole32.CoTaskMemFree(pointer)  # type: ignore[attr-defined]
    return text


def _device_id(device: ctypes.c_void_p) -> str:
    text = ctypes.c_void_p()
    _method(device, 5, ctypes.c_void_p)(ctypes.byref(text))
    return _take_text(text)


def _device_name(device: ctypes.c_void_p) -> str:
    class Key(ctypes.Structure):
        _fields_ = [("group", _GUID), ("number", ctypes.c_ulong)]

    class Variant(ctypes.Structure):
        _fields_ = [("kind", ctypes.c_ushort), ("pad", ctypes.c_ushort * 3), ("text", ctypes.c_void_p), ("more", ctypes.c_void_p)]

    shelf, value = ctypes.c_void_p(), Variant()
    _method(device, 4, ctypes.c_ulong, ctypes.c_void_p)(0, ctypes.byref(shelf))
    try:
        _method(shelf, 5, ctypes.c_void_p, ctypes.c_void_p)(ctypes.byref(Key(_GUID("A45C254E-DF1C-4EFD-8020-67D146A850E0"), 14)), ctypes.byref(value))
        return ctypes.wstring_at(value.text) if value.kind == 31 and value.text else "Thiết bị âm thanh"
    finally:
        ctypes.windll.ole32.PropVariantClear(ctypes.byref(value))  # type: ignore[attr-defined]
        _release(shelf)


def outputs(flow: int = 0) -> List[Output]:
    """Loa và tai nghe đang nối với máy; `flow` 1 là các micro."""
    with Microphone() if flow else Speaker():  # báo lỗi dễ hiểu khi không có thiết bị nào, và giữ COM mở
        enumerator, group, now, count = _enumerator(), ctypes.c_void_p(), ctypes.c_void_p(), ctypes.c_uint()
        try:
            _method(enumerator, 4, ctypes.c_int, ctypes.c_int, ctypes.c_void_p)(flow, 1, ctypes.byref(now))
            current = _device_id(now)
            _method(enumerator, 3, ctypes.c_int, ctypes.c_ulong, ctypes.c_void_p)(flow, 1, ctypes.byref(group))
            _method(group, 3, ctypes.c_void_p)(ctypes.byref(count))
            found = []
            for i in range(count.value):
                device = ctypes.c_void_p()
                _method(group, 4, ctypes.c_uint, ctypes.c_void_p)(i, ctypes.byref(device))
                try:
                    key = _device_id(device)
                    found.append(Output(key, _device_name(device), key == current))
                finally:
                    _release(device)
            return found
        finally:
            for pointer in (now, group, enumerator):
                _release(pointer)


def use_output(device_id: str) -> None:
    """Đặt loa hoặc micro mặc định. Windows không có hàm công khai cho việc này, IPolicyConfig là cách mọi phần mềm đổi loa đang dùng."""
    with Speaker():
        policy = _create("870AF99C-171D-4F9E-AF0D-E63DF40C2BC9", "F8679F50-850A-41CF-9C72-430F290290C8")
        try:
            for role in range(3):
                _method(policy, 13, ctypes.c_wchar_p, ctypes.c_int)(device_id, role)
        finally:
            _release(policy)


def mute_apps(exes: Collection[str], muted: bool) -> Set[str]:
    """Tắt hoặc bật tiếng riêng các chương trình đang phát. Trả về tên những chương trình có trong bộ trộn âm."""
    return _each_volume(exes, lambda _exe, volume: _method(volume, 5, ctypes.c_int, ctypes.c_void_p)(int(muted), None))


def _each_volume(exes: Collection[str], change: Callable[[str, ctypes.c_void_p], None]) -> Set[str]:
    """Gọi `change` với bộ chỉnh tiếng của từng chương trình đang phát."""
    import psutil

    hit: Set[str] = set()
    with Speaker():
        enumerator = _enumerator()
        device, manager, group, count = ctypes.c_void_p(), ctypes.c_void_p(), ctypes.c_void_p(), ctypes.c_int()
        try:
            _method(enumerator, 4, ctypes.c_int, ctypes.c_int, ctypes.c_void_p)(0, 1, ctypes.byref(device))
            _method(device, 3, ctypes.c_void_p, ctypes.c_ulong, ctypes.c_void_p, ctypes.c_void_p)(
                ctypes.byref(_GUID("77AA99A0-1BD6-484F-8BC7-2C654C9A9B6F")), 23, None, ctypes.byref(manager))
            _method(manager, 5, ctypes.c_void_p)(ctypes.byref(group))
            _method(group, 3, ctypes.c_void_p)(ctypes.byref(count))
            for i in range(count.value):
                session, detail, volume, owner = ctypes.c_void_p(), ctypes.c_void_p(), ctypes.c_void_p(), ctypes.c_ulong()
                try:
                    _method(group, 4, ctypes.c_int, ctypes.c_void_p)(i, ctypes.byref(session))
                    _method(session, 0, ctypes.c_void_p, ctypes.c_void_p)(ctypes.byref(_GUID("BFB7FF88-7239-4FC9-8FA2-07C950BE9C6D")), ctypes.byref(detail))
                    _method(detail, 14, ctypes.c_void_p)(ctypes.byref(owner))
                    exe = psutil.Process(owner.value).name().lower()
                    if exe in exes:
                        _method(session, 0, ctypes.c_void_p, ctypes.c_void_p)(ctypes.byref(_GUID("87CE5498-68D6-44E5-9215-6DA47EF883D8")), ctypes.byref(volume))
                        change(exe, volume)
                        hit.add(exe)
                except (OSError, psutil.Error):  # tiếng hệ thống và chương trình vừa đóng
                    continue
                finally:
                    for pointer in (volume, detail, session):
                        _release(pointer)
        finally:
            for pointer in (group, manager, device, enumerator):
                _release(pointer)
    return hit


def app_volume(exes: Collection[str], level: int) -> Dict[str, int]:
    """Đặt âm lượng riêng (0 đến 100) của các chương trình đang phát. Trả về mức cũ của từng chương trình."""
    old: Dict[str, int] = {}

    def change(exe: str, volume: ctypes.c_void_p) -> None:
        now = ctypes.c_float()
        _method(volume, 4, ctypes.c_void_p)(ctypes.byref(now))
        _method(volume, 3, ctypes.c_float, ctypes.c_void_p)(level / 100, None)
        old[exe] = round(now.value * 100)
    _each_volume(exes, change)
    return old


class Recorder(threading.Thread):
    """Ghi âm micro ra tệp .wav. Windows buộc mở, lưu và đóng trên cùng một luồng."""

    def __init__(self, path: Path) -> None:
        super().__init__(daemon=True)
        self.path, self.error, self.started_at = path, "", time.time()
        self._ready, self._done = threading.Event(), threading.Event()

    def _say(self, command: str) -> None:
        code = ctypes.windll.winmm.mciSendStringW(command, None, 0, None)  # type: ignore[attr-defined]
        if code:
            text = ctypes.create_unicode_buffer(256)
            ctypes.windll.winmm.mciGetErrorStringW(code, text, 256)  # type: ignore[attr-defined]
            raise OSError(text.value or "không rõ lý do")

    def run(self) -> None:
        opened = False
        try:
            self._say("open new type waveaudio alias lumi_memo")
            opened = True
            self._say("set lumi_memo time format ms bitspersample 16 channels 1 samplespersec 16000 bytespersec 32000 alignment 2")
            self._say("record lumi_memo")
            self._ready.set()
            self._done.wait()
            self._say("stop lumi_memo")
            self._say(f'save lumi_memo "{self.path}"')
        except OSError as exc:
            self.error = str(exc)
        finally:
            if opened:
                try:
                    self._say("close lumi_memo")
                except OSError:
                    pass
            self._ready.set()

    def begin(self) -> None:
        need_windows()
        self.start()
        self._ready.wait(5)
        if self.error:
            raise OSError(f"Không ghi âm được: {self.error}")

    def finish(self) -> float:
        """Lưu tệp, trả về số giây đã ghi."""
        length = time.time() - self.started_at
        self._done.set()
        self.join(30)
        if self.error or not self.path.exists():
            raise OSError(f"Không lưu được bản ghi âm: {self.error or 'tệp chưa được tạo'}")
        return length


# ---------- độ sáng ----------
def powershell(script: str, timeout: float = 15) -> str:
    need_windows()
    done = subprocess.run(
        ["powershell", "-NoProfile", "-NonInteractive", "-Command", "$ErrorActionPreference='Stop';[Console]::OutputEncoding=[Text.Encoding]::UTF8;" + script],
        capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout, creationflags=0x08000000,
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


def set_brightness(target: Optional[int], change: int = 0) -> Tuple[int, int]:
    """Đặt độ sáng (0 đến 100) hoặc tăng giảm `change`. Trả về mức cũ và mức mới."""
    need_windows()
    want = "$now" if target is None else str(target)
    try:  # màn hình liền của laptop
        old, new = powershell(
            "$now=(Get-CimInstance -Namespace root/WMI WmiMonitorBrightness | Select-Object -First 1).CurrentBrightness;"
            f"$to=[Math]::Max(5,[Math]::Min(100,{want}+({change})));"
            "Get-CimInstance -Namespace root/WMI WmiMonitorBrightnessMethods | Invoke-CimMethod -MethodName WmiSetBrightness "
            "-Arguments @{Timeout=[uint32]1;Brightness=[byte]$to} | Out-Null;\"$now $to\""
        ).split()
        return int(old), int(new)
    except (OSError, ValueError, subprocess.SubprocessError):
        pass
    monitors, before, level = _monitors(), 0, 0
    if not monitors:
        raise OSError("Màn hình này không cho phần mềm chỉnh độ sáng. Bạn chỉnh bằng nút trên màn hình giúp mình nhé.")
    dxva2 = ctypes.windll.dxva2  # type: ignore[attr-defined]
    for handle, low, now, high in monitors:
        before = round((now - low) * 100 / (high - low))
        level = round(max(5, min(100, (before if target is None else target) + change)))
        dxva2.SetMonitorBrightness(handle, low + round((high - low) * level / 100))
        dxva2.DestroyPhysicalMonitor(handle)
    return before, level


# ---------- việc lặt vặt ----------
def lock() -> None:
    need_windows()
    if not ctypes.windll.user32.LockWorkStation():  # type: ignore[attr-defined]
        raise OSError("Windows không cho khóa màn hình lúc này.")


def press(*keys: str) -> None:
    """Bấm một phím hoặc một tổ hợp phím, ví dụ press("win", "d")."""
    need_windows()
    user32 = ctypes.windll.user32  # type: ignore[attr-defined]
    for key in keys:
        user32.keybd_event(VK[key], 0, int(key in EXTENDED), 0)
    for key in reversed(keys):
        user32.keybd_event(VK[key], 0, int(key in EXTENDED) | 2, 0)


def open_target(target: str) -> None:
    """Mở một địa chỉ, trang cài đặt (ms-settings:) hoặc tệp bằng Windows."""
    need_windows()
    os.startfile(target)  # type: ignore[attr-defined]


def print_file(path: str) -> None:
    """In tệp bằng phần mềm mặc định của nó, ra máy in mặc định."""
    need_windows()
    os.startfile(path, "print")  # type: ignore[attr-defined]


def start(command: List[str], folder: Optional[str] = None, window: bool = False) -> None:
    """Mở một chương trình rồi để nó tự chạy. `window`: chương trình dòng lệnh cần cửa sổ riêng."""
    need_windows()
    subprocess.Popen(command, cwd=folder, creationflags=0x10 if window else 0, close_fds=True)


def run(command: List[str], timeout: float = 20) -> Tuple[int, str]:
    """Chạy một lệnh không hiện cửa sổ. Trả về mã thoát và chữ lệnh in ra."""
    done = subprocess.run(command, capture_output=True, timeout=timeout, stdin=subprocess.DEVNULL, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    raw = done.stdout + done.stderr
    try:
        return done.returncode, raw.decode("utf-8")
    except UnicodeDecodeError:  # lệnh cũ của Windows in theo bảng mã của máy
        return done.returncode, raw.decode("oem" if sys.platform == "win32" else "latin-1", "replace")


def shortcuts() -> List[Tuple[str, str]]:
    """Các app trong Start Menu: (tên, thứ để mở)."""
    need_windows()
    folders = [Path(os.environ.get(base, "")) / "Microsoft/Windows/Start Menu/Programs" for base in ("APPDATA", "PROGRAMDATA")]
    found = [(p.stem, str(p)) for folder in folders if folder.is_dir() for p in folder.rglob("*") if p.suffix.lower() in (".lnk", ".url")]
    try:  # app từ Microsoft Store không có tệp lối tắt
        for line in powershell("Get-StartApps | ForEach-Object { $_.Name + '|' + $_.AppID }").splitlines():
            name, _, app_id = line.partition("|")
            if app_id:
                found.append((name.strip(), "shell:AppsFolder\\" + app_id.strip()))
    except (OSError, subprocess.SubprocessError):
        pass
    return found


# ---------- cửa sổ ----------
class Window(NamedTuple):
    handle: int
    title: str
    exe: str


OURS = ("glassagent", "electron")
SHELL = {"Progman", "WorkerW", "Shell_TrayWnd", "Shell_SecondaryTrayWnd"}


def _user32() -> Any:
    from ctypes import wintypes

    need_windows()
    user32 = ctypes.windll.user32  # type: ignore[attr-defined]
    hwnd = wintypes.HWND
    for name, types in {
        "IsWindowVisible": [hwnd], "IsIconic": [hwnd], "IsZoomed": [hwnd], "SetForegroundWindow": [hwnd], "ShowWindow": [hwnd, ctypes.c_int],
        "GetWindowTextW": [hwnd, wintypes.LPWSTR, ctypes.c_int], "GetClassNameW": [hwnd, wintypes.LPWSTR, ctypes.c_int],
        "GetWindowThreadProcessId": [hwnd, ctypes.c_void_p], "GetWindowLongW": [hwnd, ctypes.c_int], "MonitorFromWindow": [hwnd, wintypes.DWORD],
        "SetWindowPos": [hwnd, hwnd, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.UINT],
        "GetWindowPlacement": [hwnd, ctypes.c_void_p], "SetWindowPlacement": [hwnd, ctypes.c_void_p], "GetMonitorInfoW": [wintypes.HMONITOR, ctypes.c_void_p],
    }.items():
        getattr(user32, name).argtypes = types
    user32.MonitorFromWindow.restype = wintypes.HMONITOR
    user32.GetForegroundWindow.restype = hwnd
    return user32


def app_windows() -> List[Window]:
    """Cửa sổ ứng dụng đang hiện, cửa sổ dùng gần nhất đứng đầu. Bỏ qua cửa sổ của GlassAgent."""
    from ctypes import wintypes

    import psutil

    user32 = _user32()
    handles: List[int] = []
    keep = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)(lambda h, _data: handles.append(h) or True)  # type: ignore[attr-defined]
    user32.EnumWindows(keep, 0)
    found = []
    text = ctypes.create_unicode_buffer(300)
    for handle in handles:
        if not user32.IsWindowVisible(handle) or user32.IsIconic(handle) or user32.GetWindowLongW(handle, -20) & 0x80:
            continue
        hidden = ctypes.c_int()  # cửa sổ của màn hình ảo khác và app Store đang ngủ
        ctypes.windll.dwmapi.DwmGetWindowAttribute(wintypes.HWND(handle), 14, ctypes.byref(hidden), 4)  # type: ignore[attr-defined]
        user32.GetClassNameW(handle, text, 300)
        if hidden.value or text.value in SHELL:
            continue
        user32.GetWindowTextW(handle, text, 300)
        title, owner = text.value, wintypes.DWORD()
        user32.GetWindowThreadProcessId(handle, ctypes.byref(owner))
        try:
            exe = psutil.Process(owner.value).name().lower()
        except psutil.Error:
            exe = ""
        if title and not exe.startswith(OURS):
            found.append(Window(handle, title, exe))
    return found


def show_window(window: Window, how: str) -> None:
    _user32().ShowWindow(window.handle, {"max": 3, "min": 6, "restore": 9}[how])


def focus(window: Window) -> None:
    """Đưa cửa sổ lên trước. Windows chỉ cho phép khi tiến trình vừa tạo ra thao tác phím."""
    user32 = _user32()
    user32.keybd_event(0, 0, 0, 0)
    user32.SetForegroundWindow(window.handle)
    for _ in range(10):
        if user32.GetForegroundWindow() == window.handle:
            return
        time.sleep(0.05)
    raise OSError(f"Windows không cho đưa \"{window.title[:60]}\" lên trước. Bạn bấm vào cửa sổ đó rồi thử lại nhé.")


def side_by_side(left: Window, right: Window) -> Callable[[], None]:
    """Xếp hai cửa sổ chia đôi màn hình. Trả về cách đưa chúng về chỗ cũ."""
    from ctypes import wintypes

    class Placement(ctypes.Structure):
        _fields_ = [("size", wintypes.UINT), ("flags", wintypes.UINT), ("show", wintypes.UINT), ("low", wintypes.POINT), ("high", wintypes.POINT), ("rect", wintypes.RECT)]

    class Monitor(ctypes.Structure):
        _fields_ = [("size", wintypes.DWORD), ("all", wintypes.RECT), ("work", wintypes.RECT), ("flags", wintypes.DWORD)]

    user32 = _user32()
    screen = Monitor(size=ctypes.sizeof(Monitor))
    user32.GetMonitorInfoW(user32.MonitorFromWindow(left.handle, 2), ctypes.byref(screen))
    area, before = screen.work, []
    half = (area.right - area.left) // 2
    for index, window in enumerate((left, right)):
        old = Placement(size=ctypes.sizeof(Placement))
        user32.GetWindowPlacement(window.handle, ctypes.byref(old))
        before.append((window.handle, old))
        user32.ShowWindow(window.handle, 9)
        if not user32.SetWindowPos(window.handle, None, area.left + half * index, area.top, half, area.bottom - area.top, 0x14):
            raise OSError(f"Windows không cho xếp cửa sổ \"{window.title[:60]}\", có thể nó đang chạy bằng quyền quản trị.")

    def back() -> None:
        for handle, old in before:
            user32.SetWindowPlacement(handle, ctypes.byref(old))
    return back


def keep_on_top(window: Window, on: bool) -> None:
    if not _user32().SetWindowPos(window.handle, -1 if on else -2, 0, 0, 0, 0, 0x13):
        raise OSError("Windows không cho ghim cửa sổ này, có thể nó đang chạy bằng quyền quản trị.")


def hide_taskbar(hide: bool) -> bool:
    """Bật hoặc tắt tự ẩn thanh tác vụ. Trả về trạng thái trước đó."""
    from ctypes import wintypes

    class Bar(ctypes.Structure):
        _fields_ = [("size", wintypes.DWORD), ("handle", wintypes.HWND), ("message", wintypes.UINT), ("edge", wintypes.UINT), ("rect", wintypes.RECT), ("value", wintypes.LPARAM)]

    need_windows()
    shell32, bar = ctypes.windll.shell32, Bar(size=ctypes.sizeof(Bar))  # type: ignore[attr-defined]
    state = shell32.SHAppBarMessage(4, ctypes.byref(bar))
    bar.value = state | 1 if hide else state & ~1
    shell32.SHAppBarMessage(10, ctypes.byref(bar))
    return bool(state & 1)


def screen_off() -> None:
    need_windows()
    time.sleep(0.8)  # chờ người dùng nhả phím, không thì màn hình sáng lại ngay
    ctypes.windll.user32.SendMessageTimeoutW(0xFFFF, 0x112, 0xF170, 2, 2, 1000, None)  # type: ignore[attr-defined]


def restart_explorer(between: Callable[[], None] = lambda: None) -> None:
    """`between`: việc cần làm lúc Explorer đang tắt."""
    need_windows()
    subprocess.run(["taskkill", "/f", "/im", "explorer.exe"], capture_output=True, timeout=15, creationflags=0x08000000)
    time.sleep(1)
    try:
        between()
    finally:
        subprocess.Popen(["explorer.exe"])


def owner(window: Window) -> Tuple[int, str]:
    """Số tiến trình và tệp chạy của một cửa sổ."""
    from ctypes import wintypes

    import psutil

    pid = wintypes.DWORD()
    _user32().GetWindowThreadProcessId(window.handle, ctypes.byref(pid))
    try:
        return pid.value, psutil.Process(pid.value).exe()
    except psutil.Error as exc:
        raise OSError(f"Windows không cho xem \"{window.title[:60]}\", có thể nó đang chạy bằng quyền quản trị.") from exc


def hung(window: Window) -> bool:
    """Cửa sổ đang treo, Windows gọi là "Not Responding"."""
    user32 = _user32()
    user32.IsHungAppWindow.argtypes = user32.IsWindowVisible.argtypes
    return bool(user32.IsHungAppWindow(window.handle))


def kill(pid: int) -> None:
    code, said = run(["taskkill", "/f", "/t", "/pid", str(pid)])
    if code:
        raise OSError(f"Windows không cho đóng: {said.strip()[:160]}")


def close_window(window: Window) -> None:
    """Đóng như khi bấm dấu X, nên phần mềm vẫn kịp hỏi lưu tệp."""
    user32 = _user32()
    user32.PostMessageW.argtypes = [*user32.IsWindowVisible.argtypes, ctypes.c_uint, ctypes.c_size_t, ctypes.c_ssize_t]
    if not user32.PostMessageW(window.handle, 0x10, 0, 0):
        raise OSError(f"Windows không cho đóng \"{window.title[:60]}\".")


def is_open(window: Window) -> bool:
    return bool(_user32().IsWindowVisible(window.handle))


Place = Dict[str, Any]


def _placement() -> Any:
    from ctypes import wintypes

    class Placement(ctypes.Structure):
        _fields_ = [("size", wintypes.UINT), ("flags", wintypes.UINT), ("show", wintypes.UINT), ("low", wintypes.POINT), ("high", wintypes.POINT), ("rect", wintypes.RECT)]
    return Placement(size=ctypes.sizeof(Placement))


def where(window: Window) -> Place:
    """Chỗ và cỡ của một cửa sổ."""
    now = _placement()
    _user32().GetWindowPlacement(window.handle, ctypes.byref(now))
    return {"show": now.show, "rect": [now.rect.left, now.rect.top, now.rect.right, now.rect.bottom]}


def put(window: Window, place: Place) -> None:
    now = _placement()
    now.show = int(place["show"])
    now.rect.left, now.rect.top, now.rect.right, now.rect.bottom = (int(v) for v in place["rect"])
    _user32().SetWindowPlacement(window.handle, ctypes.byref(now))


# ---------- chuột ----------
def center_mouse() -> None:
    user32 = _user32()
    user32.SetCursorPos(user32.GetSystemMetrics(0) // 2, user32.GetSystemMetrics(1) // 2)


def _mouse_setting(read: int, write: int, value: Optional[int]) -> int:
    """Đọc một cài đặt chuột, đổi nếu có `value`. Trả về giá trị cũ."""
    user32, old = _user32(), ctypes.c_int()
    user32.SystemParametersInfoW.argtypes = [ctypes.c_uint, ctypes.c_uint, ctypes.c_void_p, ctypes.c_uint]
    user32.SystemParametersInfoW(read, 0, ctypes.byref(old), 0)
    if value is not None and not user32.SystemParametersInfoW(write, 0, ctypes.c_void_p(value), 3):
        raise OSError("Windows không cho đổi cài đặt chuột lúc này.")
    return old.value


def pointer_speed(value: Optional[int] = None) -> int:
    """Tốc độ con trỏ, từ 1 đến 20, mặc định 10."""
    return _mouse_setting(0x70, 0x71, value)


def click_lock(on: Optional[bool] = None) -> bool:
    return bool(_mouse_setting(0x101E, 0x101F, None if on is None else int(on)))


class Scroller(threading.Thread):
    """Lăn chuột thật chậm ở chỗ con trỏ đang đứng, tới khi được bảo dừng."""

    def __init__(self, seconds: float) -> None:
        super().__init__(daemon=True)
        self.seconds, self.done = seconds, threading.Event()

    def begin(self) -> None:
        need_windows()
        self.start()

    def run(self) -> None:
        until = time.monotonic() + self.seconds
        while time.monotonic() < until and not self.done.wait(0.12):
            ctypes.windll.user32.mouse_event(0x800, 0, 0, ctypes.c_ulong(-12), 0)  # type: ignore[attr-defined]


# ---------- máy ----------
def sleep() -> None:
    need_windows()
    if not ctypes.windll.powrprof.SetSuspendState(0, 0, 0):  # type: ignore[attr-defined]
        raise OSError("Windows không cho máy ngủ lúc này.")


def startup_apps() -> List[str]:
    """Tên các phần mềm tự chạy khi mở máy."""
    said = powershell("Get-CimInstance Win32_StartupCommand | ForEach-Object { $_.Name }")
    return sorted({line.strip() for line in said.splitlines() if line.strip()}, key=str.lower)


def usb_drives() -> List[Path]:
    said = powershell("Get-Disk | Where-Object BusType -eq 'USB' | Get-Partition | Where-Object DriveLetter | ForEach-Object { $_.DriveLetter }")
    return [Path(f"{line.strip()}:\\") for line in said.splitlines() if line.strip()]


def play_wav(data: bytes) -> None:
    need_windows()
    import winsound

    winsound.PlaySound(data, winsound.SND_MEMORY)  # type: ignore[attr-defined]


# Phần mở đầu để PowerShell chờ được các hàm bất đồng bộ của WinRT: W <việc> <kiểu kết quả> [<chờ tối đa, ms>].
WINRT = (
    "Add-Type -AssemblyName System.Runtime.WindowsRuntime;"
    "$as=([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object { $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 "
    "-and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' })[0];"
    "function W($job,$type,$ms=4000){$t=$as.MakeGenericMethod($type).Invoke($null,@($job));$t.Wait($ms) | Out-Null;$t.Result};"
)


def _quoted(text: Any) -> str:
    """Một chuỗi đặt an toàn vào lệnh PowerShell."""
    return "'" + str(text).replace("'", "''") + "'"


def seek(seconds: int) -> str:
    """Tua bài đang phát. Trả về tên bài, OSError nếu phần mềm nhạc không cho tua."""
    return powershell(
        WINRT
        + "$k=[Windows.Media.Control.GlobalSystemMediaTransportControlsSessionManager,Windows.Media.Control,ContentType=WindowsRuntime];"
        "$s=(W ($k::RequestAsync()) $k).GetCurrentSession();if(-not $s){throw 'Không có bài nào đang phát.'};"
        f"$p=$s.GetTimelineProperties().Position.Ticks+({seconds}*10000000);if($p -lt 0){{$p=0}};"
        "if(-not (W ($s.TryChangePlaybackPositionAsync($p)) ([bool]))){throw 'Phần mềm nhạc này không cho tua.'};"
        "(W ($s.TryGetMediaPropertiesAsync()) ([Windows.Media.Control.GlobalSystemMediaTransportControlsSessionMediaProperties,Windows.Media.Control,ContentType=WindowsRuntime])).Title"
    )


def heic_to_jpg(source: Path, target: Path) -> None:
    """Đổi ảnh HEIC bằng bộ giải mã của Windows."""
    powershell(
        "Add-Type -AssemblyName PresentationCore;"
        f"$in=[IO.File]::OpenRead({_quoted(source)});try{{$f=[Windows.Media.Imaging.BitmapDecoder]::Create($in,'PreservePixelFormat','OnLoad').Frames[0]}}finally{{$in.Close()}};"
        "$e=New-Object Windows.Media.Imaging.JpegBitmapEncoder;$e.QualityLevel=92;$e.Frames.Add([Windows.Media.Imaging.BitmapFrame]::Create($f));"
        f"$out=[IO.File]::Create({_quoted(target)});try{{$e.Save($out)}}finally{{$out.Close()}}", timeout=60)


# ---------- thư mục, thùng rác, clipboard ----------
FOLDERS = {
    "downloads": ("374DE290-123F-4565-9164-39C4925E467B", "Downloads"), "desktop": ("B4BFCC3A-DB2C-424C-B029-7FE99A87C641", "Desktop"),
    "documents": ("FDD39AD0-238F-46AF-ADB4-6C85480369C7", "Documents"), "pictures": ("33E28130-4E1E-4676-835A-98395C3BC3BB", "Pictures"),
}


def folder(name: str) -> Path:
    """Thư mục quen thuộc của người dùng, kể cả khi đã chuyển sang ổ khác hay OneDrive."""
    guid, plain = FOLDERS[name]
    if sys.platform == "win32":
        text = ctypes.c_void_p()
        if ctypes.windll.shell32.SHGetKnownFolderPath(ctypes.byref(_GUID(guid)), 0, None, ctypes.byref(text)) == 0:
            return Path(_take_text(text))
    return Path.home() / plain


def explorer_folders() -> List[Dict[str, Any]]:
    """Các cửa sổ File Explorer: {handle, folder, items (tệp đang chọn)}, cửa sổ dùng gần nhất đứng đầu."""
    raw = powershell(
        "$out=@((New-Object -ComObject Shell.Application).Windows() | Where-Object { $_.Document.Folder } | ForEach-Object {"
        "@{handle=[long]$_.HWND;folder=$_.Document.Folder.Self.Path;items=@($_.Document.SelectedItems() | ForEach-Object { $_.Path })} });"
        "ConvertTo-Json -Compress -Depth 4 -InputObject $out"
    )
    found = [w for w in json.loads(raw or "[]") if w and os.path.isdir(str(w.get("folder") or ""))]
    order = {w.handle: i for i, w in enumerate(app_windows())}
    return sorted(found, key=lambda w: order.get(w["handle"], len(order)))


def recycle_bin() -> Tuple[int, int]:
    """Số mục và số byte trong Thùng rác."""
    class Info(ctypes.Structure):
        _fields_ = [("size", ctypes.c_ulong), ("bytes", ctypes.c_longlong), ("items", ctypes.c_longlong)]

    need_windows()
    info = Info(size=ctypes.sizeof(Info))
    if ctypes.windll.shell32.SHQueryRecycleBinW(None, ctypes.byref(info)):  # type: ignore[attr-defined]
        raise OSError("Không xem được Thùng rác.")
    return info.items, info.bytes


def empty_recycle_bin() -> None:
    need_windows()
    if ctypes.windll.shell32.SHEmptyRecycleBinW(None, None, 7):  # type: ignore[attr-defined]
        raise OSError("Windows không dọn được Thùng rác lúc này.")


def read_clipboard() -> str:
    import pyperclip

    try:
        return pyperclip.paste() or ""
    except pyperclip.PyperclipException as exc:
        raise OSError("Không đọc được clipboard lúc này.") from exc


def write_clipboard(text: str) -> None:
    import pyperclip

    try:
        pyperclip.copy(text)
    except pyperclip.PyperclipException as exc:
        raise OSError("Không ghi được vào clipboard lúc này.") from exc


def clipboard_serial() -> int:
    """Số tăng mỗi lần clipboard đổi."""
    need_windows()
    return ctypes.windll.user32.GetClipboardSequenceNumber()  # type: ignore[attr-defined]


def clipboard_secret() -> bool:
    """Trình quản lý mật khẩu đánh dấu nội dung không được ghi lại."""
    if sys.platform != "win32":
        return False
    user32 = ctypes.windll.user32
    return any(user32.IsClipboardFormatAvailable(user32.RegisterClipboardFormatW(name))
               for name in ("ExcludeClipboardContentFromMonitorProcessing", "Clipboard Viewer Ignore"))


SECRET_FORMATS = {"ExcludeClipboardContentFromMonitorProcessing": b"\0\0\0\0", "CanIncludeInClipboardHistory": b"\0\0\0\0", "CanUploadToCloudClipboard": b"\0\0\0\0"}


def write_secret(text: str) -> None:
    """Chép mật khẩu, kèm dấu hiệu để Windows và phần mềm khác không ghi vào lịch sử clipboard hay đẩy lên mạng."""
    from ctypes import wintypes

    need_windows()
    user32, kernel32 = ctypes.windll.user32, ctypes.windll.kernel32  # type: ignore[attr-defined]
    kernel32.GlobalAlloc.restype = kernel32.GlobalLock.restype = ctypes.c_void_p
    kernel32.GlobalAlloc.argtypes = [wintypes.UINT, ctypes.c_size_t]
    kernel32.GlobalLock.argtypes = kernel32.GlobalUnlock.argtypes = kernel32.GlobalFree.argtypes = [ctypes.c_void_p]
    user32.SetClipboardData.argtypes, user32.SetClipboardData.restype = [wintypes.UINT, ctypes.c_void_p], ctypes.c_void_p

    def put(kind: int, data: bytes) -> bool:
        block = kernel32.GlobalAlloc(2, len(data))
        ctypes.memmove(kernel32.GlobalLock(block), data, len(data))
        kernel32.GlobalUnlock(block)
        if user32.SetClipboardData(kind, block):
            return True  # từ đây Windows giữ vùng nhớ này
        kernel32.GlobalFree(block)
        return False
    for _ in range(10):  # phần mềm khác có thể đang giữ clipboard
        if user32.OpenClipboard(None):
            break
        time.sleep(0.05)
    else:
        raise OSError("Không ghi được vào clipboard lúc này.")
    try:
        user32.EmptyClipboard()
        marked = all([put(user32.RegisterClipboardFormatW(name), data) for name, data in SECRET_FORMATS.items()])
        if not marked or not put(13, text.encode("utf-16-le") + b"\0\0"):
            user32.EmptyClipboard()
            raise OSError("Không ghi được vào clipboard lúc này.")
    finally:
        user32.CloseClipboard()


def cursor_color() -> Tuple[int, int, int]:
    """Màu đỏ, lục, lam của điểm ảnh dưới con trỏ chuột."""
    from ctypes import wintypes

    need_windows()
    user32, gdi32, at = ctypes.windll.user32, ctypes.windll.gdi32, wintypes.POINT()  # type: ignore[attr-defined]
    user32.GetDC.restype = wintypes.HDC
    user32.ReleaseDC.argtypes = [wintypes.HWND, wintypes.HDC]
    gdi32.GetPixel.argtypes, gdi32.GetPixel.restype = [wintypes.HDC, ctypes.c_int, ctypes.c_int], wintypes.DWORD
    user32.GetCursorPos(ctypes.byref(at))
    screen = user32.GetDC(None)
    try:
        color = gdi32.GetPixel(screen, at.x, at.y)
    finally:
        user32.ReleaseDC(None, screen)
    if color == 0xFFFFFFFF:
        raise OSError("Không đọc được màu ở chỗ này.")
    return color & 255, color >> 8 & 255, color >> 16 & 255


class Awake(threading.Thread):
    """Giữ màn hình sáng. Windows gắn yêu cầu này với luồng đã xin, luồng kết thúc thì màn hình tắt lại như thường."""

    def __init__(self, seconds: float) -> None:
        super().__init__(daemon=True)
        self.seconds, self.done = seconds, threading.Event()

    def begin(self) -> None:
        need_windows()
        self.start()

    def run(self) -> None:
        ask = ctypes.windll.kernel32.SetThreadExecutionState  # type: ignore[attr-defined]
        ask.argtypes = [ctypes.c_uint]
        ask(0x80000003)  # ES_CONTINUOUS | ES_SYSTEM_REQUIRED | ES_DISPLAY_REQUIRED
        self.done.wait(self.seconds)
        ask(0x80000000)


def desktop_icons(show: bool) -> bool:
    """Hiện hoặc ẩn biểu tượng ngoài màn hình nền. Trả về trạng thái trước đó."""
    from ctypes import wintypes

    user32 = _user32()
    user32.FindWindowExW.argtypes, user32.FindWindowExW.restype = [wintypes.HWND, wintypes.HWND, wintypes.LPCWSTR, wintypes.LPCWSTR], wintypes.HWND
    user32.SendMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    view, parent = None, None
    for kind in ("Progman", "WorkerW"):  # hình nền động làm khung biểu tượng chuyển sang một cửa sổ WorkerW
        parent = user32.FindWindowExW(None, None, kind, None)
        while parent and not view:
            view = user32.FindWindowExW(parent, None, "SHELLDLL_DefView", None)
            parent = user32.FindWindowExW(None, parent, kind, None)
        if view:
            break
    icons = user32.FindWindowExW(view, None, "SysListView32", None) if view else None
    if not icons:
        raise OSError("Không tìm thấy lớp biểu tượng ngoài màn hình nền.")
    before = bool(user32.IsWindowVisible(icons))
    if before != show:
        user32.SendMessageW(view, 0x111, 0x7402, 0)  # đúng lệnh của mục "Hiện biểu tượng màn hình nền"
    return before


def color_filter() -> Tuple[bool, bool]:
    """Bộ lọc màu của Windows: (đang bật, phím tắt Win+Ctrl+C dùng được để bật kiểu thang xám)."""
    need_windows()
    import winreg

    def value(name: str, default: int) -> int:
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\ColorFiltering") as key:  # type: ignore[attr-defined]
                return int(winreg.QueryValueEx(key, name)[0])  # type: ignore[attr-defined]
        except OSError:
            return default
    return bool(value("Active", 0)), bool(value("HotkeyEnabled", 0)) and value("FilterType", 0) == 0


def registry_number(path: str, name: str, value: Optional[int] = None) -> Optional[int]:
    """Đọc một số trong HKEY_CURRENT_USER, có `value` thì ghi. None: chưa có mục này."""
    need_windows()
    import winreg

    if value is not None:
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, path) as key:  # type: ignore[attr-defined]
            winreg.SetValueEx(key, name, 0, winreg.REG_DWORD, value)  # type: ignore[attr-defined]
        return value
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, path) as key:  # type: ignore[attr-defined]
            return int(winreg.QueryValueEx(key, name)[0])  # type: ignore[attr-defined]
    except OSError:
        return None


# ---------- thiết bị, phần cứng ----------
def bluetooth_batteries() -> Dict[str, int]:
    """Phần trăm pin của thiết bị Bluetooth có báo pin cho Windows."""
    said = powershell(
        "Get-PnpDevice -PresentOnly | Where-Object { $_.InstanceId -like 'BTH*' } | ForEach-Object {"
        "$p=Get-PnpDeviceProperty -InstanceId $_.InstanceId -KeyName '{104EA319-6EE2-4701-BD47-8DDBF425BBE5} 2' -ErrorAction SilentlyContinue;"
        "if($p.Type -eq 'Byte'){$_.FriendlyName+'|'+$p.Data} }", timeout=60)
    pairs = (line.rpartition("|") for line in said.splitlines())
    return {name.strip(): int(level) for name, _, level in pairs if name and level.strip().isdecimal()}


def eject(drive: Path) -> None:
    letter = str(drive)[:2]
    powershell(f"(New-Object -ComObject Shell.Application).Namespace(17).ParseName({_quoted(letter)}).InvokeVerb('Eject');Start-Sleep -Milliseconds 2500")


def printers() -> List[Dict[str, Any]]:
    """[{name, offline, default}]"""
    raw = powershell("ConvertTo-Json -Compress -InputObject @(Get-CimInstance Win32_Printer | ForEach-Object {"
                     "@{name=$_.Name;offline=[bool]$_.WorkOffline;default=[bool]$_.Default} })", timeout=30)
    return json.loads(raw or "[]")


def hardware() -> Dict[str, Any]:
    return json.loads(powershell(
        "$c=Get-CimInstance Win32_Processor | Select-Object -First 1;$s=Get-CimInstance Win32_ComputerSystem;$o=Get-CimInstance Win32_OperatingSystem;"
        "ConvertTo-Json -Compress -InputObject @{cpu=$c.Name;cores=$c.NumberOfCores;threads=$c.NumberOfLogicalProcessors;ram=[double]$s.TotalPhysicalMemory;"
        "model=($s.Manufacturer+' '+$s.Model);os=$o.Caption;build=$o.BuildNumber;gpu=@(Get-CimInstance Win32_VideoController | ForEach-Object { $_.Name })}", timeout=40))


def camera_users() -> Dict[str, List[str]]:
    """Ứng dụng đang giữ camera và micro, theo sổ quyền riêng tư của Windows. Mốc dừng bằng 0 nghĩa là đang dùng."""
    need_windows()
    import winreg

    def names(root: str) -> List[str]:
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, root) as key:  # type: ignore[attr-defined]
                return [winreg.EnumKey(key, i) for i in range(winreg.QueryInfoKey(key)[0])]  # type: ignore[attr-defined]
        except OSError:
            return []

    def busy(path: str) -> bool:
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, path) as key:  # type: ignore[attr-defined]
                return bool(winreg.QueryValueEx(key, "LastUsedTimeStart")[0]) and not winreg.QueryValueEx(key, "LastUsedTimeStop")[0]  # type: ignore[attr-defined]
        except OSError:
            return False
    out = {}
    for device in ("webcam", "microphone"):
        root = rf"Software\Microsoft\Windows\CurrentVersion\CapabilityAccessManager\ConsentStore\{device}"
        desktop = root + r"\NonPackaged"
        out[device] = [name.split("_")[0] for name in names(root) if name != "NonPackaged" and busy(rf"{root}\{name}")]
        out[device] += [name.split("#")[-1] for name in names(desktop) if busy(rf"{desktop}\{name}")]
    return out


# ---------- Windows Hello, đọc chữ ----------
_HELLO = "$k=[Windows.Security.Credentials.UI.UserConsentVerifier,Windows.Security.Credentials.UI,ContentType=WindowsRuntime];"


def hello_ready() -> bool:
    """Máy đã cài Windows Hello (vân tay, khuôn mặt hoặc mã PIN)."""
    kind = "[Windows.Security.Credentials.UI.UserConsentVerifierAvailability,Windows.Security.Credentials.UI,ContentType=WindowsRuntime]"
    return powershell(f"{WINRT}{_HELLO}(W ($k::CheckAvailabilityAsync()) ({kind})).ToString()") == "Available"


def hello(reason: str) -> bool:
    """Hỏi vân tay, khuôn mặt hoặc mã PIN bằng khung của Windows."""
    kind = "[Windows.Security.Credentials.UI.UserConsentVerificationResult,Windows.Security.Credentials.UI,ContentType=WindowsRuntime]"
    return powershell(f"{WINRT}{_HELLO}(W ($k::RequestVerificationAsync({_quoted(reason)})) ({kind}) 90000).ToString()", timeout=100) == "Verified"


def read_picture(path: Path) -> List[List[Dict[str, Any]]]:
    """Chữ trong ảnh theo từng dòng, mỗi chữ có {t, x, y, w, h} tính bằng điểm ảnh. Dùng bộ OCR sẵn trong Windows."""
    raw = powershell(
        WINRT
        + "$null=[Windows.Storage.StorageFile,Windows.Storage,ContentType=WindowsRuntime];$null=[Windows.Media.Ocr.OcrEngine,Windows.Foundation,ContentType=WindowsRuntime];"
        "$null=[Windows.Graphics.Imaging.BitmapDecoder,Windows.Graphics,ContentType=WindowsRuntime];$null=[Windows.Globalization.Language,Windows.Globalization,ContentType=WindowsRuntime];"
        "$l=New-Object Windows.Globalization.Language 'vi';"
        "$e=if([Windows.Media.Ocr.OcrEngine]::IsLanguageSupported($l)){[Windows.Media.Ocr.OcrEngine]::TryCreateFromLanguage($l)}else{[Windows.Media.Ocr.OcrEngine]::TryCreateFromUserProfileLanguages()};"
        "if(-not $e){throw 'Windows chưa cài bộ đọc chữ trong ảnh cho ngôn ngữ nào.'};"
        f"$f=W ([Windows.Storage.StorageFile]::GetFileFromPathAsync({_quoted(path)})) ([Windows.Storage.StorageFile]);"
        "$s=W ($f.OpenAsync([Windows.Storage.FileAccessMode]::Read)) ([Windows.Storage.Streams.IRandomAccessStream,Windows.Storage.Streams,ContentType=WindowsRuntime]);"
        "$d=W ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($s)) ([Windows.Graphics.Imaging.BitmapDecoder]);"
        "$b=W ($d.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap,Windows.Graphics.Imaging,ContentType=WindowsRuntime]) 15000;"
        "$r=W ($e.RecognizeAsync($b)) ([Windows.Media.Ocr.OcrResult,Windows.Foundation,ContentType=WindowsRuntime]) 30000;$s.Dispose();"
        "ConvertTo-Json -Compress -Depth 4 -InputObject @($r.Lines | ForEach-Object { ,@($_.Words | ForEach-Object {"
        "@{t=$_.Text;x=$_.BoundingRect.X;y=$_.BoundingRect.Y;w=$_.BoundingRect.Width;h=$_.BoundingRect.Height} }) })", timeout=60)
    return [line for line in json.loads(raw or "[]") if line]


def bounds(window: Window) -> Tuple[int, int, int, int]:
    """Khung nhìn thấy của cửa sổ: trái, trên, rộng, cao. Không tính phần bóng đổ trong suốt."""
    from ctypes import wintypes

    need_windows()
    rect = wintypes.RECT()
    if ctypes.windll.dwmapi.DwmGetWindowAttribute(wintypes.HWND(window.handle), 9, ctypes.byref(rect), ctypes.sizeof(rect)):  # type: ignore[attr-defined]
        raise OSError("Windows không cho biết vị trí cửa sổ này.")
    return rect.left, rect.top, rect.right - rect.left, rect.bottom - rect.top
