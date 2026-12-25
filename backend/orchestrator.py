"""Bộ não điều phối của khung Agent: đọc câu trả lời của Điều phối thành lệnh gọi công cụ, và giữ những điều AI không được tự quyết.

Không dán nhãn tin nhắn là câu hỏi hay việc: Điều phối tự chọn reply_chat, run_ui_task, read_run_log, ask_user hoặc search_web.
Android có bản tương ứng ở agent/Orchestrator.kt.
"""
from __future__ import annotations

import json
import re
import unicodedata
from dataclasses import dataclass, replace
from typing import Any, Dict, List, Sequence, Tuple

import job_brief
import run_card

MAX_ROUNDS = 3  # mỗi tin nhắn được gọi công cụ tối đa ngần này vòng
KEEP = 6  # số tin gần nhất gửi nguyên văn
MEMO_AT = 4  # tin cũ chưa tóm tắt đủ ngần này thì nhờ AI tóm tắt luôn trong câu trả lời đang có
LOOKS = ("read_run_log", "search_web")  # công cụ chỉ lấy dữ liệu, xong thì hỏi lại Điều phối

NOTES = (
    "Người dùng cần nội dung đọc được. Đọc được mục nào thì ghi ngay vào JSON của bước đó: "
    '"items": [{"title": "tên mục", "where": "trang, ứng dụng và chỗ tìm lại mục này", "note": "ý chính trong 1 đến 2 câu"}], mỗi mục chỉ ghi một lần.'
)


@dataclass(frozen=True)
class UiTask:
    """Một việc cần thao tác trên máy."""
    goal: str = ""  # việc viết lại cho đủ ý; trống nếu tin nhắn tự nó đã rõ
    limits: Tuple[str, ...] = ()  # những điều không được làm
    rule: job_brief.StopRule = job_brief.StopRule()
    until: str = ""  # kết quả nào thì coi là xong, ngoài `rule`
    report: bool = False  # xong thì phải kể lại nội dung đọc được
    hold: bool = False  # chỉ soạn, máy chặn ngay trước nút Gửi hoặc Đăng
    text: str = ""  # chữ phải nhập đúng nguyên văn
    to: str = ""  # người hoặc nhóm nhận `text`
    send: bool = False  # người dùng vừa ra lệnh gửi đúng `text`; chỉ settle() được bật

    def prompt(self, said: str) -> str:
        """Lời giao cho Agent: luôn giữ nguyên văn lời người dùng, các phần còn lại là chú thích."""
        return "\n".join(filter(None, (
            said,
            self.goal and f"Hiểu theo cuộc trò chuyện: {self.goal}",
            self.until and f"Xong khi: {self.until}",
            self.limits and "Không được làm: " + "; ".join(self.limits),
            self.text and "Nội dung phải nhập đúng nguyên văn" + (f", gửi tới {self.to}" if self.to else "") + f":\n{self.text}",
            self.hold and "Chỉ soạn, chưa gửi: nhập xong nội dung vào ô soạn thì báo xong, không bấm Gửi hay Đăng, không nhấn Enter.",
        )))


def _word(value: Any, limit: int = 4000) -> str:
    return "" if value is None else str(value).strip()[:limit]


# ---------------- Đọc câu trả lời ----------------

_NEEDS = {"reply_chat": "message", "ask_user": "question", "search_web": "query"}


def _legacy(data: Dict[str, Any]) -> Dict[str, Any]:
    """Có model trả thẳng một cách làm, không bọc trong "calls"."""
    talk = str(data.get("mode") or "").strip().lower() == "direct" or not data.get("mode") and data.get("needs_computer_use") is False
    if talk:
        return {"tool": "reply_chat", "message": data.get("direct_reply") or data.get("final_answer") or "Lumi chưa soạn được câu trả lời, bạn nhắn lại giúp nhé."}
    return {**data, "tool": "run_ui_task"}


def parse(data: Any) -> Tuple[List[Dict[str, Any]], str]:
    """Các lệnh hợp lệ theo thứ tự và phần tóm tắt trò chuyện cũ (nếu có). Danh sách trống: câu trả lời không dùng được."""
    if not isinstance(data, dict):
        return [], ""
    raw = data.get("calls")
    listed = raw if isinstance(raw, list) else [data if data.get("tool") else _legacy(data)]
    calls = []
    for call in listed:
        if not isinstance(call, dict):
            continue
        tool = str(call.get("tool") or "")
        if tool in ("run_ui_task", "read_run_log") or tool in _NEEDS and _word(call.get(_NEEDS[tool])):
            calls.append(call)
    if any(c["tool"] == "ask_user" for c in calls):  # đã phải hỏi lại thì chưa làm gì cả
        calls = [c for c in calls if c["tool"] != "run_ui_task"]
    memo = [line.strip() for line in _word(data.get("memo")).splitlines() if line.strip()]
    return calls, "\n".join(memo[:3])[:600]


# ---------------- Điều AI không được tự quyết ----------------

# Giữ dấu để không nhầm "đang" với "đăng"; người gõ không dấu thì chỉ nhận "gui".
_SEND = r"(?:gửi|gởi|đăng|gui|post|send)(?!\w)"
_NO_SEND = re.compile(rf"(?<!\w)(?:chưa|không|đừng|khoan|khỏi|chua|khong|dung|khoi|don't|not)\s+(?:[^\W\d_]+\s+){{0,2}}{_SEND}")
_DO_SEND = re.compile(rf"(?<!\w){_SEND}")


def _plain(text: str) -> str:
    return unicodedata.normalize("NFC", text.lower())


def forbids_sending(said: str) -> bool:
    """Lời dặn chưa được gửi hoặc đăng."""
    return bool(_NO_SEND.search(_plain(said)))


def orders_sending(said: str) -> bool:
    """Lệnh gửi hoặc đăng, không phải câu hỏi đã gửi chưa."""
    low = _plain(said).strip()
    return bool(_DO_SEND.search(low)) and not forbids_sending(said) and not low.endswith("?") and not re.search(r"chưa$", low)


def settle(call: Dict[str, Any], said: str, before: Sequence[Dict[str, Any]] = (), card: Dict[str, Any] | None = None) -> UiTask:
    """Đối chiếu lệnh của AI với lời người dùng: AI không được tự nghĩ ra mức dừng, cũng không được tự nhận là đã được lệnh gửi."""
    card = card or {}
    stop = call.get("stop_condition") if isinstance(call.get("stop_condition"), dict) else call
    goal, rule = job_brief.read({**stop, "goal": call.get("goal")}, said)
    # Làm tiếp việc cũ thì được lấy phần còn lại của mức cũ, còn không ai từng nêu mức nào thì bỏ.
    if goal and not job_brief.limits(said) and not card.get("stop") and not any(m.get("role") == "user" and job_brief.limits(str(m.get("content") or "")) for m in before):
        rule = job_brief.StopRule()
    raw = call.get("constraints")
    limits = tuple(filter(None, (_word(x, 200) for x in (raw if isinstance(raw, list) else [])[:5])))
    text = _word(call.get("text"))
    hold = call.get("draft_only") is True or forbids_sending(said) or any(map(forbids_sending, limits))
    return UiTask(
        goal=goal, limits=limits, rule=rule, until=_word(stop.get("until"), 300), report=call.get("report") is True, hold=hold,
        text=text, to=_word(call.get("to"), 80),
        # Chỉ gửi luôn khi trong cuộc trò chuyện đã có bản nháp và chính tin nhắn này ra lệnh gửi.
        send=call.get("send") is True and not hold and bool(text) and orders_sending(said) and bool(run_card.draft(card)),
    )


def unattended(task: UiTask) -> UiTask:
    """Lượt chạy theo lịch không có ai vừa ra lệnh, nên không bao giờ được gửi mà không hỏi."""
    return replace(task, send=False)


# ---------------- Bộ nhớ của cuộc trò chuyện ----------------

def talk_of(messages: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Tin của người dùng và lời Lumi nói với họ; tin thụt vào là từng bước lẻ, đã có trong thẻ và nhật ký."""
    return [m for m in messages if not m.get("indent") and m.get("target", "Bạn") == "Bạn" and str(m.get("content") or "").strip()]


def older(talk: Sequence[Dict[str, Any]], since: float) -> List[Dict[str, Any]]:
    """Các tin cũ chưa nằm trong bản tóm tắt; `since`: giờ của tin cuối đã tóm tắt."""
    return [m for m in talk[:-KEEP] if float(m.get("ts") or 0) > since]


MEMO_ASK = (
    'Lần này thêm trường "memo" cạnh "calls": tối đa 3 dòng, gộp phần tóm tắt cũ với các tin cũ hơn, '
    "giữ tên riêng, con số và điều người dùng đã chốt."
)


def latest_card(messages: Sequence[Dict[str, Any]], run: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    """Thẻ của việc gần nhất; trống nếu sau thẻ đó còn một lượt chạy khác không kịp ghi thẻ (ví dụ bị bấm Dừng)."""
    found = next((m for m in reversed(messages) if isinstance(m.get("card"), dict)), None)
    if not found or run and float(run[0].get("ts") or 0) / 1000 > float(found.get("ts") or 0):
        return {}
    return found["card"]


def card_text(card: Dict[str, Any]) -> str:
    return json.dumps(card, ensure_ascii=False) if card else ""
