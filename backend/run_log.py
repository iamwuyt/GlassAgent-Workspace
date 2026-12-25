"""Nhật ký từng bước Agent làm trên máy tính, mỗi phiên một tệp JSON Lines.

Mỗi dòng là một mục: `run` (bắt đầu một lượt chạy), `step` (một thao tác), `end` (lượt chạy kết thúc).
Chữ mà Agent gõ hộ không được ghi lại, chỉ ghi số ký tự, vì nhật ký có thể được gửi cho người khác.
"""
from __future__ import annotations

import json
import re
import time
from pathlib import Path
from typing import Any, Dict, List, Optional
from urllib.parse import urlsplit

from computer_use import describe_action
from config_store import get_data_dir

MAX_LINES = 2000
KEEP_LINES = 1000

# Tầng của một bước: xanh = tự chạy, cam = phải hỏi người dùng, đỏ = bị khóa, smart_stop = Agent tự dừng lại chờ.
TIERS = ("green", "orange", "red", "smart_stop")
TYPING = ("type_text", "cdp_type")


def _path(session_id: str) -> Path:
    folder = get_data_dir() / "run_logs"
    folder.mkdir(parents=True, exist_ok=True)
    return folder / f"{re.sub(r'[^A-Za-z0-9_-]', '_', session_id)[:80]}.jsonl"


def read(session_id: str) -> List[Dict[str, Any]]:
    try:
        lines = _path(session_id).read_text(encoding="utf-8").splitlines()
    except OSError:
        return []
    entries = []
    for line in lines:
        try:
            entries.append(json.loads(line))
        except ValueError:  # dòng ghi dở khi máy tắt đột ngột
            continue
    return entries


def saved() -> List[Path]:
    """Tệp nhật ký của mọi cuộc trò chuyện."""
    return sorted(_path("x").parent.glob("*.jsonl"))


def delete(session_id: str) -> None:
    _path(session_id).unlink(missing_ok=True)


def _clean_url(url: str) -> str:
    """Bỏ phần sau dấu ? và #, nơi hay chứa mã đăng nhập."""
    parts = urlsplit(url)
    return f"{parts.scheme}://{parts.hostname or ''}{parts.path}" if parts.scheme in ("http", "https") else url


def _detail(action: Dict[str, Any]) -> Dict[str, Any]:
    """Thông số của thao tác; tọa độ đổi từ thang 0–1000 của model sang 0.0–1.0."""
    detail: Dict[str, Any] = {}
    for key in ("x", "y", "to_x", "to_y"):
        value = action.get(key)
        if isinstance(value, (int, float)):
            detail[key] = round(value / 1000, 3)
    if action.get("url"):
        detail["url"] = _clean_url(str(action["url"]))
    for key in ("path", "src", "dst", "target", "key", "command", "element_id", "server", "tool", "seconds"):
        if action.get(key) not in (None, ""):
            detail[key] = action[key]
    return detail


def title_of(action: Dict[str, Any]) -> str:
    atype = action.get("type")
    if atype in TYPING:
        where = f" vào ô #{action.get('element_id')}" if atype == "cdp_type" else ""
        return f"Nhập văn bản{where} ({len(str(action.get('text', '')))} ký tự)"
    if action.get("url"):
        action = {**action, "url": _clean_url(str(action["url"]))}
    return describe_action(action)[:200]


class RunLog:
    """Nhật ký của một lượt chạy. Lượt không có thao tác nào thì không để lại gì."""

    def __init__(self, session_id: str, prompt: str) -> None:
        self.path = _path(session_id)
        self._head: Optional[Dict[str, Any]] = {"kind": "run", "ts": int(time.time() * 1000), "title": prompt.strip()[:160]}
        self._count = 0

    @property
    def started(self) -> bool:
        """Lượt này đã ghi được ít nhất một bước."""
        return self._head is None

    def _write(self, entry: Dict[str, Any]) -> None:
        with self.path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")

    def _trim(self) -> None:
        try:
            lines = self.path.read_text(encoding="utf-8").splitlines(keepends=True)
        except OSError:
            return
        if len(lines) > MAX_LINES:
            self.path.write_text("".join(lines[-KEEP_LINES:]), encoding="utf-8")

    def step(self, tier: str, status: str, *, action: Optional[Dict[str, Any]] = None, title: str = "",
             ms: int = 0, thought: str = "", result: str = "") -> List[Dict[str, Any]]:
        """Ghi một bước, trả về các mục vừa ghi để báo cho giao diện. `status`: ok, error, denied, paused."""
        written = []
        if self._head:
            self._trim()
            written.append(self._head)
            self._head = None
        self._count += 1
        entry: Dict[str, Any] = {
            "kind": "step", "n": self._count, "ts": int(time.time() * 1000), "tier": tier, "status": status, "ms": ms,
            "title": title or title_of(action or {}),
        }
        if action:
            entry["action"] = action.get("type", "")
            entry["detail"] = _detail(action)
        typed = bool(action and action.get("type") in TYPING)
        if thought and not typed:
            entry["thought"] = thought.strip()[:300]
        if result and (not typed or status in ("error", "paused")):
            entry["result"] = result.strip()[:300]
        written.append(entry)
        for item in written:
            self._write(item)
        return written

    def end(self, status: str) -> List[Dict[str, Any]]:
        """`status`: done, stopped, failed."""
        if self._head:
            return []
        entry = {"kind": "end", "ts": int(time.time() * 1000), "status": status, "steps": self._count}
        self._write(entry)
        return [entry]
