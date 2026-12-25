"""Thẻ tóm tắt một lần chạy, máy tự ghi từ nhật ký, không tốn token. Cùng cấu trúc với thẻ trên Android (agent/RunCard.kt).

Thẻ có thể chứa chữ đọc được và bản nháp nên chỉ nằm trong cuộc trò chuyện, không vào tệp nhật ký.
"""
from __future__ import annotations

import time
from typing import Any, Dict, List, Sequence

import job_brief

DID, ERRORS, ITEMS = 6, 5, 20


def items_of(decision: Dict[str, Any]) -> List[Dict[str, str]]:
    """Các mục AI vừa đọc được, ghi kèm trong câu trả lời của một bước."""
    raw = decision.get("items")
    found = []
    for item in raw if isinstance(raw, list) else []:
        if isinstance(item, dict) and str(item.get("title") or "").strip():
            found.append({key: " ".join(str(item.get(key) or "").split())[:limit] for key, limit in (("title", 160), ("where", 160), ("note", 400))})
    return found


def build(
    run: Sequence[Dict[str, Any]], goal: str, rule: job_brief.StopRule, *, counted: int = 0, end: str = "", paused: float = 0,
    items: Sequence[Dict[str, str]] = (), draft: str = "",
) -> Dict[str, Any]:
    """`run`: xem job_brief.last_run. `end`: done, time_up, count_done, held, stuck, step_cap, user_stop, locked, error."""
    steps = [e for e in run if e.get("kind") == "step" and e.get("status") != "paused"]
    card: Dict[str, Any] = {"goal": goal[:500]}
    if rule.active:
        card["stop"] = {}
        if rule.timed:
            card["stop"]["minutes"] = rule.seconds // 60 if rule.seconds % 60 == 0 else rule.seconds / 60
        if rule.counted:
            card["stop"].update(count=rule.count, unit=rule.thing)
    began = run[0].get("ts", 0) / 1000 if run else time.time()
    card["started_at"] = time.strftime("%H:%M %d/%m/%Y", time.localtime(began))
    ended = run[-1].get("ts", 0) / 1000 if run and run[-1].get("kind") == "end" else time.time()
    card["ran_sec"] = max(0, int(ended - began))
    if paused >= 1:
        card["paused_sec"] = int(paused)
    ok = sum(e.get("status") == "ok" for e in steps)
    card.update(steps_ok=ok, steps_failed=len(steps) - ok)
    if rule.counted:
        card["counted"] = counted
    card["did"] = [{"action": name, "times": n} for name, n in job_brief.tally(run, DID)]
    bad: Dict[Any, Dict[str, Any]] = {}
    for e in steps:
        if e.get("status") != "ok":
            why = "người dùng từ chối" if e.get("status") == "denied" else str(e.get("result") or "")[:160]
            row = bad.setdefault((e.get("title"), why), {"step": 0, "what": e.get("title"), "why": why, "times": 0})
            row.update(step=e.get("n"), times=row["times"] + 1)
    card["errors"] = sorted(bad.values(), key=lambda row: -row["step"])[:ERRORS]
    card["end"] = end or "running"
    if items:
        card["items"] = [{"n": i, **item} for i, item in enumerate(items[:ITEMS], 1)]
    if draft:
        card["draft"] = draft
    return card


def draft(card: Dict[str, Any]) -> str:
    """Bản nháp đã soạn mà chưa gửi."""
    return str(card.get("draft") or "")


def listed(items: Sequence[Dict[str, str]]) -> str:
    """Các mục đọc được viết bằng chữ, dùng khi AI không viết được báo cáo."""
    return "\n".join(
        f"{i}. " + ". ".join(filter(None, (item["title"], item["note"]))) + (f" ({item['where']})" if item["where"] else "")
        for i, item in enumerate(items, 1)
    )
