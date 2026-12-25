"""Hiểu lời giao của người dùng: việc gì, làm tới khi nào thì đủ, và việc gần nhất đã làm ra sao.

Điều phối đọc lời giao trong chính lượt lập kế hoạch nên không tốn thêm lượt gọi AI. Giờ giấc và số bước thì do
máy đo, AI không được tự báo hết giờ. Android có bản tương ứng ở agent/JobBrief.kt.
"""
from __future__ import annotations

import re
import time
from collections import Counter
from dataclasses import dataclass
from typing import Any, Dict, List, Sequence, Tuple

import context_packer
import safety

MAX_SECONDS = 2 * 3600  # một lần chạy lâu nhất ngần này
MAX_COUNT = 1000
MAX_WAIT_SEC = 60  # việc hẹn giờ được chờ lâu nhất ngần này trong một bước
MAX_EARLY = 2  # việc hẹn giờ mà AI báo xong sớm thì được nhắc làm tiếp ngần này lần
TOP, FAILED, LAST = 12, 6, 6


@dataclass(frozen=True)
class StopRule:
    """Khi nào việc được coi là đủ. Không đặt gì: làm tới khi có kết quả."""
    seconds: int = 0
    count: int = 0
    unit: str = ""

    @property
    def timed(self) -> bool:
        return self.seconds > 0

    @property
    def counted(self) -> bool:
        return self.count > 0

    @property
    def active(self) -> bool:
        return self.timed or self.counted

    @property
    def thing(self) -> str:
        return self.unit or "lần"


_AMOUNT = re.compile(r"\d|\b(nua|mot|hai|ba|bon|nam|lam|sau|bay|tam|chin|muoi|chuc|tram|vai|phut|tieng|gio)\b")


def _number(value: Any) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return 0.0
    return number if 0 < number < 1e6 else 0.0


def read(plan: Dict[str, Any], said: str) -> Tuple[str, StopRule]:
    """Lấy từ câu trả lời của Điều phối: việc viết lại cho đủ ý (trống nếu lời giao đã rõ) và mức dừng."""
    goal = str(plan.get("goal") or "").strip()[:1200]
    if goal.lower() == said.strip().lower():
        goal = ""
    # Mức dừng chỉ lấy từ lời người dùng: tin nhắn không nhắc tới thì không nhận con số AI tự nghĩ ra.
    if not goal and not _AMOUNT.search(safety.normalize(said)):
        return goal, StopRule()
    count = int(_number(plan.get("count")))
    return goal, StopRule(
        seconds=int(min(_number(plan.get("minutes")) * 60, MAX_SECONDS)),
        count=min(count, MAX_COUNT) if count > 1 else 0,
        unit=str(plan.get("unit") or "").strip()[:24],
    )


def prompt(said: str, goal: str) -> str:
    """Luôn giữ nguyên văn lời người dùng, phần viết lại chỉ là chú thích."""
    return f"{said}\nHiểu theo cuộc trò chuyện: {goal}" if goal else said


def length(seconds: float) -> str:
    s = max(0, int(seconds))
    parts = [(s // 3600, "giờ"), (s // 60 % 60, "phút"), (s % 60, "giây")]
    return " ".join(f"{n} {name}" for n, name in parts if n) or "0 giây"


def pace(rule: StopRule, left: float, tally: int) -> str:
    """Đồng hồ và bộ đếm của việc đang chạy, viết cho AI đọc ở mỗi bước. Trống nếu việc không hẹn giờ, không đếm."""
    lines = []
    if rule.timed:
        lines.append(
            f"Đã chạy {length(rule.seconds - left)}, còn {length(left)}. Hệ thống tự dừng khi hết giờ, nên còn giờ thì cứ làm tiếp việc này, "
            f'chưa đặt "done": true. Cần để yên cho phát hoặc chờ lâu thì dùng action "wait" với "seconds" tới {MAX_WAIT_SEC}.'
        )
    if rule.counted:
        lines.append(
            f'Đã đếm được {tally}/{rule.count} {rule.thing}. Thao tác nào làm xong thêm một {rule.thing} thì ghi thêm "plus": 1 cạnh "action", '
            "các thao tác khác không ghi. Hệ thống tự dừng khi đếm đủ."
        )
    return "\n".join(lines)


# ---------------- Kể lại việc gần nhất từ nhật ký ----------------

_NAMES = {
    "click": "bấm chuột", "double_click": "bấm đúp", "right_click": "bấm chuột phải", "move_mouse": "di chuột", "drag": "kéo thả",
    "scroll": "cuộn", "cdp_scroll": "cuộn", "type_text": "nhập chữ", "cdp_type": "nhập chữ", "press_key": "nhấn phím", "hotkey": "nhấn tổ hợp phím",
    "open_url": "mở trang web", "cdp_goto": "mở trang web", "open_app": "mở ứng dụng", "cdp_read": "đọc trang", "cdp_click": "bấm trên trang",
    "cdp_back": "quay lại trang trước", "cdp_switch_tab": "chuyển tab", "wait": "chờ", "list_dir": "xem thư mục", "read_file": "đọc tệp",
    "write_file": "ghi tệp", "create_dir": "tạo thư mục", "move_file": "di chuyển tệp", "delete_file": "xóa tệp", "run_command": "chạy lệnh",
    "mcp_call": "gọi công cụ",
}
_ENDS = {"done": "chạy xong", "stopped": "bị dừng giữa chừng", "failed": "chưa làm xong vì lỗi"}


def last_run(entries: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Các mục của lượt chạy gần nhất trong nhật ký, xem run_log.read."""
    start = max((i for i, e in enumerate(entries) if e.get("kind") == "run"), default=None)
    return [] if start is None else list(entries[start:])


def _steps(run: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    return [e for e in run if e.get("kind") == "step"]


def _did(run: Sequence[Dict[str, Any]], top: int) -> str:
    done = Counter(_NAMES.get(str(e.get("action")), str(e.get("title") or "")) for e in _steps(run) if e.get("status") == "ok" and e.get("action"))
    return ", ".join(f"{name} {n} lần" for name, n in done.most_common(top))


def _line(e: Dict[str, Any]) -> str:
    note = str(e.get("result" if e.get("status") == "error" else "thought") or "")[:120]
    return f"bước {e.get('n')} {e.get('title')}" + {"error": " (hỏng)", "denied": " (người dùng từ chối)"}.get(str(e.get("status")), "") + (f": {note}" if note else "")


def _span(run: Sequence[Dict[str, Any]]) -> float:
    return (run[-1].get("ts", 0) - run[0].get("ts", 0)) / 1000


def report(run: Sequence[Dict[str, Any]]) -> str:
    """Bản đầy đủ để AI trả lời câu hỏi về việc vừa làm; nhật ký không có chữ Agent đã gõ hộ."""
    steps = _steps(run)
    if not steps:
        return ""
    bad = [e for e in steps if e.get("status") != "ok"]
    end = str(run[-1].get("status")) if run[-1].get("kind") == "end" else ""
    started = time.strftime("%H:%M ngày %d/%m/%Y", time.localtime(run[0].get("ts", 0) / 1000))
    return "\n".join([
        f"Việc: {run[0].get('title')}",
        f"Bắt đầu {started}, chạy {length(_span(run))}, {len(steps)} bước. Kết thúc: {_ENDS.get(end, 'không rõ')}.",
        f"Đã làm được: {_did(run, TOP) or 'chưa có gì'}",
        f"{len(bad)} bước không thành công, gần đây nhất: " + "; ".join(map(_line, bad[-FAILED:])) if bad else "Không có bước nào hỏng",
        "Các bước cuối: " + "; ".join(map(_line, steps[-LAST:])),
    ])


def spoken(run: Sequence[Dict[str, Any]]) -> str:
    """Một hai câu nói với người dùng khi việc dừng lại."""
    steps = _steps(run)
    if not steps:
        return ""
    did, bad = _did(run, 3), sum(e.get("status") == "error" for e in steps)
    return f"Lumi đã làm {len(steps)} bước" + (f", nhiều nhất là {did}" if did else "") + "." + (f" Có {bad} bước không thành công." if bad else "")


def sections(before: Sequence[Dict[str, Any]], entries: Sequence[Dict[str, Any]]) -> List[context_packer.Section]:
    """Phần trò chuyện trước đó và nhật ký việc gần nhất cho Điều phối; cuộc trò chuyện mới thì không tốn chữ nào."""
    talk = [m for m in before if not m.get("indent")]  # tin thụt vào là từng bước lẻ, đã có trong nhật ký
    return [
        context_packer.Section(
            "HỘI THOẠI TRƯỚC ĐÓ (tin mới nhất nằm ở đầu, không có ở đây):", limit=900, floor=300, rank=3,
            render=lambda size: context_packer.conversation_block(talk, size),
        ) if talk else context_packer.Section(""),
        context_packer.Section("NHẬT KÝ VIỆC GẦN NHẤT (do máy ghi):", report(last_run(entries)), limit=800, floor=300, rank=3, keep="ends"),
    ]
