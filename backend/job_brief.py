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


def limits(said: str) -> bool:
    """Câu có nhắc tới con số hay thời gian."""
    return bool(_AMOUNT.search(safety.normalize(said)))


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
    if not goal and not limits(said):
        return goal, StopRule()
    count = int(_number(plan.get("count")))
    return goal, StopRule(
        seconds=int(min(_number(plan.get("minutes")) * 60, MAX_SECONDS)),
        count=min(count, MAX_COUNT) if count > 1 else 0,
        unit=str(plan.get("unit") or "").strip()[:24],
    )


def length(seconds: float) -> str:
    s = max(0, int(seconds))
    parts = [(s // 3600, "giờ"), (s // 60 % 60, "phút"), (s % 60, "giây")]
    return " ".join(f"{n} {name}" for n, name in parts if n) or "0 giây"


def _clock(seconds: float) -> str:
    s = max(0, int(seconds))
    return f"{s // 60}:{s % 60:02d}"


def line(rule: StopRule, ran: float, left: float, tally: int, step: int, bad: int = 0) -> str:
    """Số đo thay đổi theo từng bước, càng ngắn càng tốt. `bad`: số bước hỏng liền nhau."""
    return (
        f"Trạng thái: giờ {_clock(ran)}" + (f"/{_clock(ran + max(0.0, left) + 0.5)}" if rule.timed else "") + f"; bước {step}; lỗi liền {bad}"
        + (f"; đếm {tally}/{rule.count} {rule.thing}" if rule.counted else "")
    )


def pace(rule: StopRule) -> str:
    """Cách đọc các số đo, không đổi suốt việc. Trống nếu việc không hẹn giờ, không đếm."""
    lines = []
    if rule.timed:
        lines.append(
            'Việc này có hẹn giờ. Hệ thống tự dừng khi hết giờ, nên còn giờ thì cứ làm tiếp, chưa đặt "done": true. '
            f'Cần để yên cho phát hoặc chờ lâu thì dùng action "wait" với "seconds" tới {MAX_WAIT_SEC}.'
        )
    if rule.counted:
        lines.append(
            f'Thao tác nào làm xong thêm một {rule.thing} thì ghi thêm "plus": 1 cạnh "action", '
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


def tally(run: Sequence[Dict[str, Any]], top: int) -> List[Tuple[str, int]]:
    """Các thao tác đã làm được, nhiều nhất trước."""
    return Counter(
        _NAMES.get(str(e.get("action")), str(e.get("title") or "")) for e in _steps(run) if e.get("status") == "ok" and e.get("action")
    ).most_common(top)


def _did(run: Sequence[Dict[str, Any]], top: int) -> str:
    return ", ".join(f"{name} {n} lần" for name, n in tally(run, top))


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


def errors(run: Sequence[Dict[str, Any]]) -> str:
    """Các bước hỏng gần đây nhất, mỗi bước một dòng."""
    return "\n".join(_line(e) for e in [e for e in _steps(run) if e.get("status") != "ok"][-TOP:])


def spoken(run: Sequence[Dict[str, Any]]) -> str:
    """Một hai câu nói với người dùng khi việc dừng lại."""
    steps = _steps(run)
    if not steps:
        return ""
    did, bad = _did(run, 3), sum(e.get("status") == "error" for e in steps)
    return f"Lumi đã làm {len(steps)} bước" + (f", nhiều nhất là {did}" if did else "") + "." + (f" Có {bad} bước không thành công." if bad else "")
