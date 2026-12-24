"""Khóa bí mật (API key, mã truy cập MCP) khi ghi xuống ổ đĩa bằng DPAPI của Windows.

Chỉ đúng tài khoản Windows đã lưu mới mở lại được, nên tệp cấu hình bị chép sang máy khác thì không lộ key.
Hệ điều hành khác không có DPAPI: giữ nguyên chữ thường (chỉ dùng khi phát triển và kiểm thử).
"""
from __future__ import annotations

import base64
import sys

MARK = "dpapi:"


def available() -> bool:
    return sys.platform == "win32"


def _crypt(data: bytes, lock: bool) -> bytes:
    import ctypes
    from ctypes import wintypes

    class Blob(ctypes.Structure):
        _fields_ = [("size", wintypes.DWORD), ("data", ctypes.POINTER(ctypes.c_char))]

    crypt32 = ctypes.WinDLL("crypt32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.LocalFree.argtypes = [ctypes.c_void_p]
    work = crypt32.CryptProtectData if lock else crypt32.CryptUnprotectData
    source = Blob(len(data), ctypes.cast(ctypes.create_string_buffer(data, len(data)), ctypes.POINTER(ctypes.c_char)))
    out = Blob()
    silent = 0x1  # CRYPTPROTECT_UI_FORBIDDEN
    if not work(ctypes.byref(source), None, None, None, None, silent, ctypes.byref(out)):
        raise OSError(ctypes.get_last_error(), "Windows không khóa hoặc mở được dữ liệu bí mật.")
    try:
        return ctypes.string_at(out.data, out.size)
    finally:
        kernel32.LocalFree(ctypes.cast(out.data, ctypes.c_void_p))


def locked(text: str) -> bool:
    return text.startswith(MARK)


def lock(text: str) -> str:
    """Bản để ghi xuống ổ đĩa. Windows từ chối thì giữ chữ thường, còn hơn làm mất key của người dùng."""
    if not text or locked(text) or not available():
        return text
    try:
        return MARK + base64.b64encode(_crypt(text.encode("utf-8"), True)).decode("ascii")
    except OSError:
        return text


def unlock(text: str) -> str:
    """Bản dùng được. Chuỗi rỗng: khóa ở tài khoản hoặc máy khác, không mở được ở đây."""
    if not locked(text):
        return text
    try:
        return _crypt(base64.b64decode(text[len(MARK):]), False).decode("utf-8") if available() else ""
    except (OSError, ValueError):
        return ""
