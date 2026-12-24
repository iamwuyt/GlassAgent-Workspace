"""Đọc từng nút, ô nhập, mục danh sách của cửa sổ Windows đang mở bằng UI Automation.

Nhờ vậy Agent bấm đúng giữa nút thay vì đoán tọa độ trên ảnh, và biết chắc ô nào là ô mật khẩu.
Gọi thẳng COM bằng ctypes: không thêm thư viện, không phải sinh mã lúc chạy nên đóng gói .exe không vướng.
Ứng dụng tự vẽ giao diện (game, vài app cũ) không khai phần tử nào; khi đó Agent nhìn ảnh như trước.
"""
from __future__ import annotations

import ctypes
import os
import sys
import threading
import time
from typing import Any, Callable, Dict, List, Optional, Tuple

TIMEOUT_SEC = 2.5
REST_SEC = 60.0  # cửa sổ vừa làm treo thì bỏ qua một lúc
MAX_ELEMENTS = 400
MAX_SCANNED = 6000

ROLES = {
    50000: "nút", 50002: "ô đánh dấu", 50003: "ô chọn", 50004: "ô nhập", 50005: "liên kết", 50007: "mục", 50011: "mục menu", 50013: "nút chọn",
    50015: "thanh kéo", 50016: "ô số", 50019: "tab", 50024: "mục cây", 50029: "dòng", 50030: "vùng chữ", 50031: "nút", 50035: "tiêu đề cột",
}
TYPABLE = {"ô nhập", "ô chọn", "ô số", "vùng chữ"}

_NAME, _TYPE, _AUTO_ID, _PASSWORD, _ENABLED, _OFFSCREEN, _RECT, _FOCUS = 30005, 30003, 30011, 30019, 30010, 30022, 30001, 30008
_PROPS = (_NAME, _TYPE, _AUTO_ID, _PASSWORD, _ENABLED, _OFFSCREEN, _RECT, _FOCUS)


# ---------------- COM ----------------

class _Guid(ctypes.Structure):
    _fields_ = [("a", ctypes.c_uint32), ("b", ctypes.c_uint16), ("c", ctypes.c_uint16), ("d", ctypes.c_ubyte * 8)]


class _VariantData(ctypes.Union):
    _fields_ = [("i4", ctypes.c_int32), ("boolean", ctypes.c_int16), ("pointer", ctypes.c_void_p), ("space", ctypes.c_ubyte * (2 * ctypes.sizeof(ctypes.c_void_p)))]


class _Variant(ctypes.Structure):
    _fields_ = [("vt", ctypes.c_uint16), ("r1", ctypes.c_uint16), ("r2", ctypes.c_uint16), ("r3", ctypes.c_uint16), ("data", _VariantData)]


def _guid(text: str) -> _Guid:
    head, b, c, d, e = text.split("-")
    return _Guid(int(head, 16), int(b, 16), int(c, 16), (ctypes.c_ubyte * 8)(*bytes.fromhex(d + e)))


class _Com:
    """Một con trỏ COM; gọi hàm theo số thứ tự trong bảng hàm (UIAutomationClient.h), tự nhả khi xong."""

    def __init__(self, pointer: ctypes.c_void_p) -> None:
        self.pointer = pointer

    def __enter__(self) -> "_Com":
        return self

    def __exit__(self, *_exc: Any) -> None:
        self._method(2, ctypes.c_ulong)()

    def _method(self, index: int, result: Any, *types: Any) -> Callable[..., int]:
        table = ctypes.cast(self.pointer, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
        call = ctypes.WINFUNCTYPE(result, ctypes.c_void_p, *types)(table[index])  # type: ignore[attr-defined]
        return lambda *args: call(self.pointer, *args)

    def do(self, index: int, types: Tuple[Any, ...], *args: Any) -> None:
        code = self._method(index, ctypes.c_long, *types)(*args)
        if code < 0:
            raise OSError(f"UI Automation báo lỗi 0x{code & 0xFFFFFFFF:08X}")

    def get(self, index: int, types: Tuple[Any, ...], *args: Any) -> "_Com":
        out = ctypes.c_void_p()
        self.do(index, (*types, ctypes.POINTER(ctypes.c_void_p)), *args, ctypes.byref(out))
        if not out.value:
            raise OSError("UI Automation không trả về phần tử nào")
        return _Com(out)


_dlls: Dict[str, Any] = {}


def _dll(name: str) -> Any:
    """Bản nạp riêng, để kiểu tham số khai ở đây không lẫn với pyautogui hay chỗ khác."""
    if name not in _dlls:
        _dlls[name] = ctypes.WinDLL(name)  # type: ignore[attr-defined]
    return _dlls[name]


def _value(element: _Com, prop: int) -> Any:
    """Thuộc tính đã đọc sẵn của phần tử, đổi sang kiểu Python."""
    ole = _dll("oleaut32")
    found = _Variant()
    element.do(12, (ctypes.c_int, ctypes.POINTER(_Variant)), prop, ctypes.byref(found))  # GetCachedPropertyValue
    try:
        if found.vt == 8:
            return ctypes.wstring_at(found.data.pointer) if found.data.pointer else ""
        if found.vt == 11:
            return found.data.boolean != 0
        if found.vt == 3:
            return found.data.i4
        if found.vt == 0x2005 and found.data.pointer:  # mảng số thực: trái, trên, rộng, cao
            start = ctypes.c_void_p()
            ole.SafeArrayAccessData.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p)]
            ole.SafeArrayUnaccessData.argtypes = [ctypes.c_void_p]
            if ole.SafeArrayAccessData(found.data.pointer, ctypes.byref(start)) < 0:
                return None
            try:
                return list((ctypes.c_double * 4).from_address(start.value))
            finally:
                ole.SafeArrayUnaccessData(found.data.pointer)
        return None
    finally:
        ole.VariantClear(ctypes.byref(found))


def _scan(handles: List[int]) -> List[Dict[str, Any]]:
    """Mọi phần tử trong các cửa sổ, đọc một lượt để không phải hỏi ứng dụng nhiều lần."""
    ole32 = _dll("ole32")
    ole32.CoInitializeEx(None, 0)
    try:
        return _collect(ole32, handles)
    finally:
        ole32.CoUninitialize()


def _collect(ole32: Any, handles: List[int]) -> List[Dict[str, Any]]:
    pointer = ctypes.c_void_p()
    clsid, iid = _guid("ff48dba4-60ef-4201-aa87-54103eef594e"), _guid("30cbe57d-d9d0-452a-ab13-7ac5ac4825ee")
    code = ole32.CoCreateInstance(ctypes.byref(clsid), None, 1, ctypes.byref(iid), ctypes.byref(pointer))
    if code < 0 or not pointer.value:
        raise OSError(f"Không mở được UI Automation (0x{code & 0xFFFFFFFF:08X})")
    found: List[Dict[str, Any]] = []
    with _Com(pointer) as uia, uia.get(20, ()) as cache, uia.get(18, ()) as condition:  # CreateCacheRequest, ControlViewCondition
        for prop in _PROPS:
            cache.do(3, (ctypes.c_int,), prop)
        for handle in handles:
            try:
                with uia.get(6, (ctypes.c_void_p,), handle) as window, window.get(8, (ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p), 4, condition.pointer, cache.pointer) as items:
                    count = ctypes.c_int()
                    items.do(3, (ctypes.POINTER(ctypes.c_int),), ctypes.byref(count))
                    for i in range(min(count.value, MAX_SCANNED)):
                        with items.get(4, (ctypes.c_int,), i) as item:
                            role = ROLES.get(_value(item, _TYPE) or 0)
                            box = _value(item, _RECT) if role else None
                            if not box or _value(item, _OFFSCREEN) or not _value(item, _ENABLED):
                                continue
                            found.append({
                                "role": role, "name": " ".join(str(_value(item, _NAME) or "").split())[:120], "auto_id": str(_value(item, _AUTO_ID) or "")[:80],
                                "rect": [round(v) for v in box], "password": bool(_value(item, _PASSWORD)), "focused": bool(_value(item, _FOCUS)),
                            })
            except OSError:
                continue  # cửa sổ vừa đóng
    return found


# ---------------- cửa sổ đang mở ----------------

def _own_processes() -> set:
    """Tiến trình của chính GlassAgent: backend và cửa sổ Electron đã mở nó."""
    try:
        import psutil
        me = psutil.Process()
        return {me.pid, *(p.pid for p in me.parents()[:3] if p.name().lower() not in ("explorer.exe", "cmd.exe", "powershell.exe", "windowsterminal.exe"))}
    except Exception:
        return {os.getpid()}


def _front() -> Optional[Dict[str, Any]]:
    """Cửa sổ trên cùng không phải của GlassAgent, các bảng menu nó đang bung, và chỗ bị cửa sổ GlassAgent che."""
    from ctypes import wintypes
    user32, dwm = _dll("user32"), _dll("dwmapi")
    user32.GetWindow.restype = user32.GetForegroundWindow.restype = user32.GetTopWindow.restype = wintypes.HWND
    user32.GetWindow.argtypes = [wintypes.HWND, ctypes.c_uint]
    own = _own_processes()

    def pid_of(hwnd: int) -> int:
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(wintypes.HWND(hwnd), ctypes.byref(pid))
        return pid.value

    def rect_of(hwnd: int) -> List[int]:
        r = wintypes.RECT()
        user32.GetWindowRect(wintypes.HWND(hwnd), ctypes.byref(r))
        return [r.left, r.top, r.right - r.left, r.bottom - r.top]

    def title_of(hwnd: int) -> str:
        buf = ctypes.create_unicode_buffer(300)
        user32.GetWindowTextW(wintypes.HWND(hwnd), buf, 300)
        return buf.value

    def shown(hwnd: int) -> bool:
        if not user32.IsWindowVisible(wintypes.HWND(hwnd)) or user32.IsIconic(wintypes.HWND(hwnd)):
            return False
        cloaked = ctypes.c_int()  # app Windows đang ngủ vẫn khai là hiện nhưng bị giấu
        dwm.DwmGetWindowAttribute(wintypes.HWND(hwnd), 14, ctypes.byref(cloaked), 4)
        return not cloaked.value

    def click_through(hwnd: int) -> bool:
        return bool(user32.GetWindowLongW(wintypes.HWND(hwnd), -20) & 0x20)

    order: List[int] = []
    hwnd = user32.GetTopWindow(None)
    for _ in range(2000):
        if not hwnd:
            break
        if shown(hwnd):
            order.append(hwnd)
        hwnd = user32.GetWindow(hwnd, 2)
    front = user32.GetForegroundWindow()
    if not front or pid_of(front) in own:  # vừa bấm duyệt trên Mini-Bar: lấy cửa sổ nằm ngay dưới
        front = next((h for h in order if pid_of(h) not in own and title_of(h) and rect_of(h)[2] > 120 and rect_of(h)[3] > 80), None)
    if not front:
        return None
    pid = pid_of(front)
    above = order[: order.index(front)] if front in order else []
    popups = [h for h in above if pid_of(h) == pid and rect_of(h)[2] > 8 and rect_of(h)[3] > 8][:3]  # menu và danh sách bung ra là cửa sổ riêng
    try:
        import psutil
        program = psutil.Process(pid).name()
    except Exception:
        program = ""
    return {
        "hwnd": front, "own_ahead": pid_of(user32.GetForegroundWindow() or 0) in own, "handles": [*popups, front], "window": title_of(front), "program": program, "rect": rect_of(front),
        "covered": [rect_of(h) for h in above if pid_of(h) in own and not click_through(h)],
    }


# ---------------- đọc có giới hạn thời gian ----------------

_resting: Dict[int, float] = {}


def _limited(job: Callable[[], Any], seconds: float) -> Any:
    """Chạy ở luồng riêng; ứng dụng bị treo thì bỏ luồng đó lại chứ không treo theo."""
    box: Dict[str, Any] = {}

    def run() -> None:
        try:
            box["value"] = job()
        except Exception as exc:  # ứng dụng nào cũng có thể trả lỗi lạ, khi đó coi như không đọc được
            box["error"] = exc
    thread = threading.Thread(target=run, daemon=True, name="ui-tree")
    thread.start()
    thread.join(seconds)
    if thread.is_alive():
        raise TimeoutError
    if "error" in box:
        raise box["error"]
    return box["value"]


def _holds(rect: List[int], x: float, y: float) -> bool:
    return rect[0] <= x <= rect[0] + rect[2] and rect[1] <= y <= rect[1] + rect[3]


def _tidy(found: List[Dict[str, Any]], front: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Bỏ phần tử không tên, nằm ngoài khung hoặc bị GlassAgent che, rồi đánh số."""
    has_popup = len(front["handles"]) > 1  # bảng menu có thể nằm tràn ra ngoài cửa sổ
    kept, seen = [], set()
    for item in found:
        x, y, w, h = item["rect"]
        cx, cy = center(item)
        if w < 3 or h < 3 or not (item["name"] or item["auto_id"] or item["role"] in TYPABLE):
            continue
        if not (has_popup or _holds(front["rect"], cx, cy)) or any(_holds(r, cx, cy) for r in front["covered"]):
            continue
        key = (item["role"], item["name"], x, y, w, h)
        if key not in seen:
            seen.add(key)
            kept.append(item)
    return [{"id": i + 1, **item} for i, item in enumerate(kept[:MAX_ELEMENTS])]


def read_window() -> Optional[Dict[str, Any]]:
    """Cửa sổ đang mở và các phần tử bấm được; None nếu không đọc được (không phải Windows, ứng dụng treo)."""
    if sys.platform != "win32":
        return None
    try:
        front = _limited(_front, 1.0)
        if not front:
            return None
        found: List[Dict[str, Any]] = []
        if time.monotonic() >= _resting.get(front["hwnd"], 0):
            try:
                found = _limited(lambda: _scan(front["handles"]), TIMEOUT_SEC)
            except TimeoutError:
                _resting[front["hwnd"]] = time.monotonic() + REST_SEC
        return {"hwnd": front["hwnd"], "window": front["window"], "program": front["program"], "rect": front["rect"], "elements": _tidy(found, front)}
    except Exception:
        return None


def bring_front(program: str) -> bool:
    """Đưa cửa sổ của chương trình này lên trên, kể cả khi đang thu nhỏ. False nếu nó chưa mở."""
    if sys.platform != "win32" or not program:
        return False
    try:
        import psutil
        from ctypes import wintypes
        user32 = _dll("user32")
        user32.GetWindow.restype = user32.GetTopWindow.restype = wintypes.HWND
        user32.GetWindow.argtypes = [wintypes.HWND, ctypes.c_uint]
        pids = {p.pid for p in psutil.process_iter(["name"]) if (p.info["name"] or "").lower() == program.lower()}
        hwnd = user32.GetTopWindow(None)
        for _ in range(2000):
            if not hwnd:
                return False
            pid = wintypes.DWORD()
            user32.GetWindowThreadProcessId(wintypes.HWND(hwnd), ctypes.byref(pid))
            if pid.value in pids and user32.IsWindowVisible(wintypes.HWND(hwnd)) and user32.GetWindowTextLengthW(wintypes.HWND(hwnd)):
                if user32.IsIconic(wintypes.HWND(hwnd)):
                    user32.ShowWindow(wintypes.HWND(hwnd), 9)
                user32.SetForegroundWindow(wintypes.HWND(hwnd))
                time.sleep(0.2)
                return True
            hwnd = user32.GetWindow(hwnd, 2)
    except Exception:
        return False
    return False


def give_focus(view: Optional[Dict[str, Any]]) -> None:
    """Vừa bấm duyệt thì bàn phím đang ở GlassAgent: trả về cửa sổ đang làm trước khi gõ, kẻo gõ nhầm chỗ."""
    if sys.platform != "win32" or not view:
        return
    try:
        front = _limited(_front, 1.0)
        if front and front["own_ahead"]:
            _dll("user32").SetForegroundWindow(ctypes.c_void_p(view["hwnd"]))
            time.sleep(0.15)
    except Exception:
        return


# ---------------- dùng trong Agent ----------------

def element(view: Optional[Dict[str, Any]], element_id: Any) -> Optional[Dict[str, Any]]:
    return next((e for e in (view or {}).get("elements", []) if str(e["id"]) == str(element_id)), None)


def at_point(view: Optional[Dict[str, Any]], x: float, y: float) -> Optional[Dict[str, Any]]:
    """Phần tử nhỏ nhất chứa điểm (pixel) này."""
    hits = [e for e in (view or {}).get("elements", []) if _holds(e["rect"], x, y)]
    return min(hits, key=lambda e: e["rect"][2] * e["rect"][3], default=None)


def focused(view: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    return next((e for e in (view or {}).get("elements", []) if e.get("focused")), None)


def center(item: Dict[str, Any]) -> Tuple[int, int]:
    x, y, w, h = item["rect"]
    return round(x + w / 2), round(y + h / 2)


def name_of(item: Optional[Dict[str, Any]]) -> str:
    """Tên nút để xét an toàn. Mục danh sách tên dài thường là nội dung (thư, tệp), không phải nút bấm."""
    name = str((item or {}).get("name") or "")
    return "" if len(name) > 40 and item and item["role"] in ("mục", "dòng", "liên kết", "mục cây", "vùng chữ") else name


def anchor(view: Optional[Dict[str, Any]], item: Dict[str, Any]) -> Dict[str, Any]:
    """Cách nhận lại phần tử này ở lần sau, kể cả khi cửa sổ đã dời chỗ hoặc đổi cỡ."""
    alike = [e for e in (view or {}).get("elements", []) if _same(e, item)]
    nth = next((i for i, e in enumerate(alike) if e["rect"] == item["rect"]), 0)
    return {k: v for k, v in (("role", item["role"]), ("name", item["name"]), ("auto_id", item["auto_id"]), ("nth", nth)) if v}


def _same(e: Dict[str, Any], mark: Dict[str, Any]) -> bool:
    return e["role"] == mark["role"] and e["name"] == mark.get("name", "") and e["auto_id"] == mark.get("auto_id", "")


def find(view: Optional[Dict[str, Any]], mark: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Tìm lại phần tử theo dấu đã ghi: khớp trọn, rồi khớp mã nội bộ (tên nút có thể đổi), rồi khớp tên."""
    items = [e for e in (view or {}).get("elements", []) if e["role"] == mark.get("role")]
    exact = [e for e in items if _same(e, mark)]
    if exact:
        return exact[min(int(mark.get("nth") or 0), len(exact) - 1)]
    for key in ("name", "auto_id"):  # chỉ nhận khi không thể nhầm sang phần tử khác
        near = [e for e in items if mark.get(key) and e[key] == mark[key]]
        if len(near) == 1:
            return near[0]
    return None


def aimed(action: Dict[str, Any], item: Dict[str, Any], screen: Tuple[int, int]) -> Dict[str, Any]:
    """Thao tác nhắm vào giữa phần tử, tính bằng pixel thật."""
    px, py = center(item)
    return {**action, "x": round(px / screen[0] * 1000), "y": round(py / screen[1] * 1000), "px": [px, py]}


def aim(action: Dict[str, Any], view: Optional[Dict[str, Any]], screen: Tuple[int, int]) -> Tuple[Dict[str, Any], Optional[Dict[str, Any]]]:
    """Thao tác kèm điểm bấm chính xác, và phần tử nó nhắm tới (để xét an toàn theo tên thật của nút).

    Báo LookupError khi AI chọn một số không có trong danh sách.
    """
    atype = action.get("type")
    action = {k: v for k, v in action.items() if k != "px"}  # điểm bấm thật do mã tính, không nhận từ AI
    if atype == "press_key":
        return action, focused(view) if str(action.get("key")).lower() in ("enter", "return", "space") else None
    if atype not in ("click", "double_click", "right_click", "drag", "type_text"):
        return action, None
    if action.get("element_id") is not None:
        item = element(view, action["element_id"])
        if not item:
            raise LookupError(f"Không có phần tử số {action['element_id']} trên cửa sổ này.")
        return aimed(action, item, screen), item
    if atype == "type_text":
        return action, focused(view)
    try:
        return action, at_point(view, float(action["x"]) / 1000 * screen[0], float(action["y"]) / 1000 * screen[1])
    except (KeyError, TypeError, ValueError):
        return action, None
