"""Xếp tầng an toàn cho công cụ MCP: Xanh tự chạy, Cam luôn hỏi, Đỏ khóa hẳn.

Lời tự khai của máy chủ (`readOnlyHint`) chỉ được tin khi tên công cụ không nói ngược lại.
"""
from __future__ import annotations

import json
import re
from typing import Any, Collection, Dict

import safety

GREEN, ORANGE, RED = "green", "orange", "red"

READS = {"get", "list", "search", "read", "query", "find", "describe"}
WRITES = {
    "create", "add", "insert", "update", "edit", "write", "delete", "remove", "drop", "move", "rename", "send", "publish", "merge", "upload",
    "execute", "exec", "invite", "assign", "clear", "purge", "install",
}
# Những từ này cũng là danh từ (get_comment, list_runs), nên chỉ tính khi đứng đầu tên.
WRITES_FIRST = {"set", "put", "patch", "post", "share", "reply", "comment", "push", "run", "start", "stop", "cancel", "close", "archive", "import", "sync"}
# Tiền bạc, khóa bí mật và quyền quản trị.
LOCKED = {
    "pay", "payment", "payments", "payout", "payouts", "refund", "refunds", "charge", "charges", "withdraw", "withdrawal", "billing",
    "password", "passwords", "secret", "secrets", "credential", "credentials", "token", "tokens", "otp",
    "admin", "permission", "permissions", "role", "roles", "grant", "revoke", "sudo",
}
LOCKED_PAIRS = {
    ("transfer", "money"), ("transfer", "funds"), ("send", "money"), ("bank", "transfer"), ("api", "key"), ("api", "keys"), ("access", "key"),
    ("access", "keys"), ("private", "key"), ("private", "keys"), ("ssh", "key"), ("ssh", "keys"), ("add", "collaborator"), ("remove", "collaborator"),
}

_SQL_NOTE = re.compile(r"/\*.*?\*/|--[^\n]*", re.S)
_SQL_WRITE = re.compile(
    r"\b(?:insert\s+(?:or\s+\w+\s+)?into|replace\s+into|update\s+(?:or\s+\w+\s+)?[\w.\"'`\[\]]+\s+set|delete\s+from|merge\s+into|truncate\b|attach\s+(?:database\s+)?[\"'\w]|detach\s+\w"
    r"|vacuum\b|pragma\b|grant\s+\w+|revoke\s+\w+|drop\s+(?:table|index|view|trigger|database|schema|column|user|role)\b"
    r"|alter\s+(?:table|database|user|role|schema)\b|create\s+(?:or\s+replace\s+)?(?:temp\w*\s+|unique\s+|virtual\s+)?(?:table|index|view|trigger|database|schema|user|role|function)\b)",
    re.I,
)


def words_of(name: str) -> list[str]:
    """delete_file, sendEmail, API-post-search thành từng từ chữ thường."""
    words = re.sub(r"(?<=[a-z0-9])(?=[A-Z])|[_\W]+", " ", name).lower().split()
    if words[:1] == ["api"] and len(words) > 1 and words[1] not in ("key", "keys", "token", "tokens"):
        words = words[1:]  # Notion đặt tên theo cách gọi API: API-post-search là tìm kiếm
        words = words[1:] if words[0] == "post" and words[1:2] in (["search"], ["query"]) else words
    return words


def tier_of(tool: Dict[str, Any], ask_first: Collection[str] = ()) -> str:
    """Tầng của một công cụ. `ask_first`: các công cụ người dùng tự nâng từ Xanh lên Cam."""
    name = str(tool.get("name") or "")
    words = words_of(name)
    if LOCKED & set(words) or LOCKED_PAIRS & set(zip(words, words[1:])):
        return RED
    hints = tool.get("annotations") if isinstance(tool.get("annotations"), dict) else {}
    if name in ask_first or hints.get("destructiveHint") is True or hints.get("readOnlyHint") is False or WRITES & set(words) or WRITES_FIRST & set(words[:1]):
        return ORANGE
    return GREEN if hints.get("readOnlyHint") is True or (words and words[0] in READS) else ORANGE


def tier_of_call(tool: Dict[str, Any], arguments: Any, ask_first: Collection[str] = ()) -> str:
    """Tầng của một lượt gọi cụ thể: công cụ chỉ đọc vẫn thành Cam nếu câu SQL đưa vào có lệnh ghi."""
    tier = tier_of(tool, ask_first)
    text = arguments if isinstance(arguments, str) else json.dumps(arguments or {}, ensure_ascii=False)
    if safety.card_number(text):
        return RED
    plain = _SQL_NOTE.sub(" ", text.replace("\\n", "\n"))
    return ORANGE if tier == GREEN and _SQL_WRITE.search(plain) else tier
