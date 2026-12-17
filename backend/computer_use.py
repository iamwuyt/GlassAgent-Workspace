from __future__ import annotations

import base64
import ctypes
import io
import os
import shutil
import subprocess
import time
import webbrowser
from pathlib import Path
from typing import Any, Dict, Tuple

from PIL import Image

# Ensure Per-Monitor DPI awareness on Windows 10/11 so mss screenshot & pyautogui coordinates align 1:1
if os.name == "nt":
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)  # PROCESS_PER_MONITOR_DPI_AWARE
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass

try:
    import mss
except Exception:
    mss = None  # type: ignore

try:
    import pyautogui

    pyautogui.FAILSAFE = True
    pyautogui.PAUSE = 0.08
except Exception:
    pyautogui = None  # type: ignore

try:
    import pyperclip
except Exception:
    pyperclip = None  # type: ignore


def get_screen_size() -> Tuple[int, int]:
    if mss is not None:
        with mss.mss() as sct:
            mon = sct.monitors[1]
            return int(mon["width"]), int(mon["height"])
    if pyautogui is not None:
        size = pyautogui.size()
        return int(size.width), int(size.height)
    return 1920, 1080


def capture_screen_base64(max_width: int = 1024, quality: int = 65) -> Tuple[str, int, int]:
    """Capture primary monitor and return (jpeg_base64, screen_w, screen_h)."""
    if mss is None:
        raise RuntimeError("Thư viện mss chưa được cài đặt để chụp màn hình.")
    with mss.mss() as sct:
        monitor = sct.monitors[1]
        raw = sct.grab(monitor)
        img = Image.frombytes("RGB", raw.size, raw.bgra, "raw", "BGRX")
        orig_w, orig_h = img.size
        if orig_w > max_width:
            ratio = max_width / float(orig_w)
            img = img.resize((max_width, int(orig_h * ratio)), Image.Resampling.LANCZOS)
        buf = io.BytesIO()
        img.save(buf, format="JPEG", quality=quality, optimize=True)
        b64 = base64.b64encode(buf.getvalue()).decode("ascii")
        return b64, orig_w, orig_h


def _norm_to_px(x_norm: float, y_norm: float) -> Tuple[int, int]:
    """Convert normalized 0..1000 coordinates to actual Windows physical pixels."""
    screen_w, screen_h = get_screen_size()
    x = max(2, min(screen_w - 3, int((float(x_norm) / 1000.0) * screen_w)))
    y = max(2, min(screen_h - 3, int((float(y_norm) / 1000.0) * screen_h)))
    return x, y


def describe_action(action: Dict[str, Any]) -> str:
    atype = action.get("type", "unknown")
    if atype == "click":
        return f"Click chuột trái ({action.get('x')}, {action.get('y')})"
    if atype == "double_click":
        return f"Double-click ({action.get('x')}, {action.get('y')})"
    if atype == "right_click":
        return f"Click chuột phải ({action.get('x')}, {action.get('y')})"
    if atype == "move_mouse":
        return f"Di chuyển chuột ({action.get('x')}, {action.get('y')})"
    if atype == "drag":
        return f"Kéo chuột ({action.get('x')},{action.get('y')}) → ({action.get('to_x')},{action.get('to_y')})"
    if atype == "scroll":
        return f"Cuộn màn hình {action.get('amount', -400)}"
    if atype == "type_text":
        preview = str(action.get("text", ""))[:46]
        return f"Nhập văn bản: \"{preview}\""
    if atype == "press_key":
        return f"Nhấn phím: {action.get('key')}"
    if atype == "hotkey":
        keys = "+".join(action.get("keys", []))
        return f"Tổ hợp phím: {keys}"
    if atype == "open_url":
        return f"Mở URL: {action.get('url')}"
    if atype == "open_app":
        return f"Mở ứng dụng: {action.get('target')}"
    if atype == "list_dir":
        return f"Quét thư mục: {action.get('path')}"
    if atype == "read_file":
        return f"Đọc tệp: {action.get('path')}"
    if atype == "write_file":
        return f"Ghi tệp: {action.get('path')}"
    if atype == "create_dir":
        return f"Tạo thư mục: {action.get('path')}"
    if atype == "move_file":
        return f"Di chuyển: {action.get('src')} → {action.get('dst')}"
    if atype == "delete_file":
        return f"Xóa tệp/thư mục: {action.get('path')}"
    if atype == "run_command":
        return f"Chạy lệnh: {action.get('command')}"
    if atype == "mcp_call":
        return f"Gọi MCP {action.get('server')}/{action.get('tool')}"
    if atype == "cdp_goto":
        return f"Chrome CDP mở trang: {action.get('url')}"
    if atype == "cdp_read":
        return "Chrome CDP đọc nội dung DOM trang hiện tại"
    if atype == "cdp_click":
        return f"Chrome CDP click phần tử #{action.get('element_id')}"
    if atype == "cdp_type":
        preview = str(action.get("text", ""))[:46]
        return f"Chrome CDP nhập vào #{action.get('element_id')}: \"{preview}\""
    if atype == "cdp_scroll":
        return f"Chrome CDP cuộn {action.get('direction', 'down')} {action.get('pixels', 750)}px"
    if atype == "cdp_back":
        return "Chrome CDP quay lại trang trước"
    if atype == "cdp_switch_tab":
        return f"Chrome CDP chuyển sang tab #{action.get('index', 0)}"
    if atype == "wait":
        return f"Chờ {action.get('seconds', 1)} giây"
    return f"Hành động: {atype}"


def _open_in_chrome(url: str) -> str:
    chrome_candidates = [
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
        os.path.expandvars(r"%LOCALAPPDATA%\Google\Chrome\Application\chrome.exe"),
    ]
    for path in chrome_candidates:
        if os.path.exists(path):
            subprocess.Popen([path, url])
            return f"Đã mở {url} bằng Google Chrome."
    webbrowser.open(url)
    return f"Đã mở {url} bằng trình duyệt mặc định."


def execute_action(action: Dict[str, Any]) -> str:
    atype = action.get("type", "")

    if atype in ("click", "double_click", "right_click", "move_mouse", "drag", "scroll", "type_text", "press_key", "hotkey"):
        if pyautogui is None:
            raise RuntimeError("PyAutoGUI không khả dụng trong môi trường hiện tại.")

    if atype == "click":
        x, y = _norm_to_px(action["x"], action["y"])
        pyautogui.click(x, y)
        return f"Đã click tại ({x}, {y})."

    if atype == "double_click":
        x, y = _norm_to_px(action["x"], action["y"])
        pyautogui.doubleClick(x, y)
        return f"Đã double-click tại ({x}, {y})."

    if atype == "right_click":
        x, y = _norm_to_px(action["x"], action["y"])
        pyautogui.rightClick(x, y)
        return f"Đã right-click tại ({x}, {y})."

    if atype == "move_mouse":
        x, y = _norm_to_px(action["x"], action["y"])
        pyautogui.moveTo(x, y, duration=0.2)
        return f"Đã di chuyển chuột tới ({x}, {y})."

    if atype == "drag":
        x1, y1 = _norm_to_px(action["x"], action["y"])
        x2, y2 = _norm_to_px(action["to_x"], action["to_y"])
        pyautogui.moveTo(x1, y1, duration=0.15)
        pyautogui.dragTo(x2, y2, duration=0.35, button="left")
        return f"Đã kéo chuột ({x1},{y1}) → ({x2},{y2})."

    if atype == "scroll":
        amount = int(action.get("amount", -400))
        if "x" in action and "y" in action:
            x, y = _norm_to_px(action["x"], action["y"])
            pyautogui.moveTo(x, y)
        pyautogui.scroll(amount)
        return f"Đã cuộn {amount}."

    if atype == "type_text":
        text = str(action.get("text", ""))
        press_enter = bool(action.get("press_enter", False))
        if pyperclip is not None:
            prev_clip = None
            try:
                prev_clip = pyperclip.paste()
            except Exception:
                pass
            pyperclip.copy(text)
            time.sleep(0.06)
            pyautogui.hotkey("ctrl", "v")
            time.sleep(0.08)
            if prev_clip is not None:
                try:
                    pyperclip.copy(prev_clip)
                except Exception:
                    pass
        else:
            pyautogui.write(text, interval=0.02)
        if press_enter:
            time.sleep(0.06)
            pyautogui.press("enter")
        return f"Đã nhập văn bản ({len(text)} ký tự)."

    if atype == "press_key":
        key = str(action.get("key", "enter"))
        pyautogui.press(key)
        return f"Đã nhấn phím {key}."

    if atype == "hotkey":
        keys = [str(k).lower() for k in action.get("keys", [])]
        if not keys:
            return "Không có phím nào được chỉ định."
        pyautogui.hotkey(*keys)
        return f"Đã nhấn {'+'.join(keys)}."

    if atype == "open_url":
        url = str(action.get("url", "")).strip()
        if not url.startswith(("http://", "https://")):
            url = "https://" + url
        return _open_in_chrome(url)

    if atype == "open_app":
        target = str(action.get("target", "")).strip()
        if os.name == "nt":
            os.startfile(target)  # type: ignore[attr-defined]
        else:
            subprocess.Popen([target])
        return f"Đã mở {target}."

    if atype == "list_dir":
        p = Path(os.path.expandvars(str(action.get("path", ".")))).expanduser()
        if not p.exists():
            return f"Thư mục không tồn tại: {p}"
        entries = []
        for child in sorted(p.iterdir())[:80]:
            kind = "[DIR]" if child.is_dir() else "[FILE]"
            entries.append(f"{kind} {child.name}")
        return "\n".join(entries) if entries else "(Thư mục trống)"

    if atype == "read_file":
        p = Path(os.path.expandvars(str(action.get("path", "")))).expanduser()
        if not p.exists():
            return f"Tệp không tồn tại: {p}"
        return p.read_text(encoding="utf-8", errors="replace")[:6000]

    if atype == "write_file":
        p = Path(os.path.expandvars(str(action.get("path", "")))).expanduser()
        p.parent.mkdir(parents=True, exist_ok=True)
        content = str(action.get("content", ""))
        p.write_text(content, encoding="utf-8")
        return f"Đã ghi {len(content)} ký tự vào {p}."

    if atype == "create_dir":
        p = Path(os.path.expandvars(str(action.get("path", "")))).expanduser()
        p.mkdir(parents=True, exist_ok=True)
        return f"Đã tạo thư mục {p}."

    if atype == "move_file":
        src = Path(os.path.expandvars(str(action.get("src", "")))).expanduser()
        dst = Path(os.path.expandvars(str(action.get("dst", "")))).expanduser()
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(src), str(dst))
        return f"Đã di chuyển {src} → {dst}."

    if atype == "delete_file":
        p = Path(os.path.expandvars(str(action.get("path", "")))).expanduser()
        if not p.exists():
            return f"Không tìm thấy: {p}"
        if p.is_dir():
            shutil.rmtree(p)
        else:
            p.unlink()
        return f"Đã xóa {p}."

    if atype == "run_command":
        cmd = str(action.get("command", ""))
        run_cmd = f"chcp 65001 >nul & {cmd}" if os.name == "nt" else cmd
        env = dict(os.environ)
        env["PYTHONIOENCODING"] = "utf-8"
        proc = subprocess.run(
            run_cmd,
            shell=True,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=env,
            timeout=25,
            **({"creationflags": 0x08000000} if os.name == "nt" else {}),
        )
        out = (proc.stdout or "").strip()
        err = (proc.stderr or "").strip()
        return f"exit={proc.returncode}\n{out}\n{err}".strip()[:4000]

    if atype == "wait":
        secs = max(0.2, min(15.0, float(action.get("seconds", 1.0))))
        time.sleep(secs)
        return f"Đã chờ {secs} giây."

    raise ValueError(f"Hành động không được hỗ trợ: {atype}")
