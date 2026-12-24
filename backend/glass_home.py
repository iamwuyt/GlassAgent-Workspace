"""Thư mục ~/.glassagent: Kỹ năng Lumi đã học và danh sách máy chủ MCP, để người dùng tự mở và chép được."""
from __future__ import annotations

import os
from pathlib import Path


def glass_home() -> Path:
    folder = Path(os.environ.get("GLASS_HOME") or Path.home() / ".glassagent")
    folder.mkdir(parents=True, exist_ok=True)
    return folder
