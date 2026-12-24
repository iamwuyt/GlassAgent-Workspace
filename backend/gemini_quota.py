"""Xoay giữa các model Gemini trong cùng một key miễn phí để công việc không bị ngắt quãng.

Google tính hạn mức riêng cho từng model, nên một model hết lượt thì key vẫn còn dùng được bằng model khác.
- Bảng MODELS chép từ bảng giới hạn Quýt gửi ngày 24/12/2026: lượt mỗi phút, token mỗi phút, lượt mỗi ngày.
- Việc khó dùng model mạnh trước, từng bước của Agent dùng Flash-Lite trước, việc vặt dùng Gemma trước.
- Lượt đếm tại máy chỉ để chọn model còn chỗ. Google báo hết thì tin Google: nghỉ đúng số giây được báo,
  hoặc tới 0 giờ theo giờ Thái Bình Dương nếu là hết lượt trong ngày.

Quy tắc giống hệt ai/GeminiQuota.kt (Android) và GeminiQuota.swift (iPhone); ba bên cùng thử với tests/gemini_quota.json.
Antigravity Agents có trong bảng nhưng chỉ gọi được qua Interactions API, không trả lời theo kiểu của app, nên không nằm ở đây.
"""

from __future__ import annotations

import json
import re
import time
from collections import deque
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Deque, Dict, List, Optional, Tuple

AUTO = "gemini-auto"  # để Lumi tự chọn model theo việc
WINDOW_SEC = 61.0
CHAT_RESERVE = 5  # trò chuyện chừa lại ngần này lượt mỗi ngày của từng model mạnh cho việc khó
GEMMA_MAX_TOKENS = 14_000
BUSY_SEC = 30.0
SEARCH = "+search"  # hạn mức Google Search tính riêng, hết lượt tìm kiếm thì model vẫn trò chuyện được

# Loại việc
DEEP, CHAT, STEP, QUICK = "deep", "chat", "step", "quick"


@dataclass(frozen=True)
class FreeModel:
    id: str
    tier: str  # "strong" | "lite" | "gemma"
    rpm: int
    tpm: int
    rpd: int


MODELS = (
    FreeModel("gemini-helium", "strong", 5, 250_000, 20),
    FreeModel("gemini-3.8-flash", "strong", 5, 250_000, 20),
    FreeModel("gemini-3.6-flash", "strong", 5, 250_000, 20),
    FreeModel("gemini-3.5-flash-lite", "lite", 15, 250_000, 500),
    FreeModel("gemini-3.1-flash-lite", "lite", 15, 250_000, 500),
    FreeModel("gemma-4-31b-it", "gemma", 30, 16_000, 14_400),
    FreeModel("gemma-4-26b-a4b-it", "gemma", 30, 16_000, 14_400),
)
BY_ID = {m.id: m for m in MODELS}
_ORDER = {
    DEEP: ("strong", "lite", "gemma"),
    CHAT: ("strong", "lite", "gemma"),
    STEP: ("lite", "gemma", "strong"),
    QUICK: ("gemma", "lite", "strong"),
}


def tier_of(model: str) -> str:
    found = BY_ID.get(model)
    return found.tier if found else "strong"


def ladder(kind: str, tokens: int, spent: Callable[[str], int], web: bool = False, media: bool = False) -> List[Tuple[str, int]]:
    """[(model, chặng)] theo thứ tự nên thử. Chặng 0 thử ngay trên key này, chặng 1 (loại model kém hợp nhất)
    chỉ sau khi các key khác đã thử, chặng 2 là model mà máy đếm đã đủ lượt trong ngày."""
    kind = kind if kind in _ORDER else CHAT
    first: List[Tuple[str, int]] = []
    reserve: List[Tuple[str, int]] = []
    tail: List[Tuple[str, int]] = []
    full: List[Tuple[str, int]] = []
    for tier in _ORDER[kind]:
        for m in (x for x in MODELS if x.tier == tier):
            if tier == "gemma" and (web or media or tokens > GEMMA_MAX_TOKENS):
                continue
            if web and m.id == "gemini-helium":  # gói miễn phí của Helium không có Google Search
                continue
            used = spent(m.id)
            if used >= m.rpd:
                full.append((m.id, 2))
            elif tier == _ORDER[kind][-1]:
                tail.append((m.id, 1))
            elif kind == CHAT and tier == "strong" and used >= m.rpd - CHAT_RESERVE:
                reserve.append((m.id, 0))
            else:
                first.append((m.id, 0))
    return first + reserve + tail + full


def _pacific_offset(utc: datetime) -> timedelta:
    """Giờ mùa hè của Mỹ: từ Chủ nhật thứ hai của tháng 3 tới Chủ nhật đầu tháng 11, đổi lúc 2 giờ sáng.

    Tự tính vì Windows không có sẵn dữ liệu múi giờ cho zoneinfo.
    """
    march = datetime(utc.year, 3, 8, 10, tzinfo=timezone.utc)
    november = datetime(utc.year, 11, 1, 9, tzinfo=timezone.utc)
    start = march + timedelta(days=(6 - march.weekday()) % 7)
    end = november + timedelta(days=(6 - november.weekday()) % 7)
    return timedelta(hours=-7 if start <= utc < end else -8)


def pacific_day(now: float) -> str:
    utc = datetime.fromtimestamp(now, timezone.utc)
    return (utc + _pacific_offset(utc)).strftime("%Y-%m-%d")


def next_pacific_midnight(now: float) -> float:
    utc = datetime.fromtimestamp(now, timezone.utc)
    local = utc + _pacific_offset(utc)
    midnight = (local + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
    # Đổi giờ diễn ra lúc 2 giờ sáng, nên lúc nửa đêm phải tính lại độ lệch.
    return (midnight - _pacific_offset(midnight - _pacific_offset(utc))).timestamp()


_QUOTA_ID = re.compile(r'"quotaId"\s*:\s*"([^"]+)"')
_RETRY_DELAY = re.compile(r'"retryDelay"\s*:\s*"([0-9.]+)s"')
_RETRY_TEXT = re.compile(r"(?:retry|try again) in ([0-9.]+)\s*(ms|s)", re.I)


def is_daily(body: str) -> bool:
    """Lỗi 429 này là hết lượt trong ngày (hoặc model không có gói miễn phí), chờ vài giây cũng không có lại."""
    low = (body or "").lower()
    return "perday" in low.replace("_", "").replace(" ", "") or bool(re.search(r"limit:\s*0\b", low))


def retry_sec(body: str) -> Optional[float]:
    found = _RETRY_DELAY.search(body or "")
    if found:
        return float(found.group(1))
    found = _RETRY_TEXT.search(body or "")
    return float(found.group(1)) * (0.001 if found.group(2).lower() == "ms" else 1) if found else None


def digest(body: str) -> str:
    """Phần cần giữ của lỗi 429: loại hạn mức và số giây phải chờ nằm cuối nội dung nên hay bị cắt mất."""
    ids = ", ".join(dict.fromkeys(_QUOTA_ID.findall(body or "")))
    delay = _RETRY_DELAY.search(body or "")
    return " ".join(x for x in (f"[{ids}]" if ids else "", f"retry in {delay.group(1)}s." if delay else "") if x)


class GeminiQuota:
    """Đếm lượt và ghi model nào đang nghỉ, theo từng key. Lưu ra tệp để tắt mở app không quên."""

    def __init__(self, path: Optional[Path] = None, now: Callable[[], float] = time.time) -> None:
        self.path = path
        self.now = now
        self._sent: Dict[str, Deque[Tuple[float, int]]] = {}
        self._day = ""
        self._spent: Dict[str, int] = {}
        self._blocked: Dict[str, float] = {}
        self._load()

    @staticmethod
    def _ref(key_id: Any, model: str) -> str:
        return f"{key_id}|{model}"

    def _load(self) -> None:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8")) if self.path else {}
            self._day = str(data.get("day") or "")
            self._spent = {str(k): int(v) for k, v in (data.get("spent") or {}).items()}
            self._blocked = {str(k): float(v) for k, v in (data.get("blocked") or {}).items()}
        except (OSError, ValueError, TypeError, AttributeError):
            self._day, self._spent, self._blocked = "", {}, {}

    def _save(self) -> None:
        if not self.path:
            return
        now = self.now()
        self._blocked = {k: v for k, v in self._blocked.items() if v > now}
        try:
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps({"day": self._day, "spent": self._spent, "blocked": self._blocked}), encoding="utf-8")
            tmp.replace(self.path)
        except OSError:
            pass  # không ghi được thì vẫn nhớ trong phiên này

    def _roll(self) -> None:
        today = pacific_day(self.now())
        if today != self._day:
            self._day, self._spent = today, {}

    def spent(self, key_id: Any, model: str) -> int:
        self._roll()
        return self._spent.get(self._ref(key_id, model), 0)

    def blocked_for(self, key_id: Any, model: str) -> float:
        """Số giây model này còn phải nghỉ theo lời Google."""
        return max(0.0, self._blocked.get(self._ref(key_id, model), 0.0) - self.now())

    def _recent(self, ref: str) -> Deque[Tuple[float, int]]:
        now = self.now()
        kept = deque((t, n) for t, n in self._sent.get(ref, ()) if now - WINDOW_SEC < t <= now + WINDOW_SEC)
        self._sent[ref] = kept
        return kept

    def minute_wait(self, key_id: Any, model: str, tokens: int) -> float:
        """Số giây phải chờ để không vượt lượt và token mỗi phút của bảng."""
        limits = BY_ID.get(model)
        if not limits:
            return 0.0
        sent = self._recent(self._ref(key_id, model))
        wait_until = sent[-limits.rpm][0] + WINDOW_SEC if len(sent) >= limits.rpm else 0.0
        room = limits.tpm - tokens
        total = sum(n for _t, n in sent)
        for t, n in sent:
            if total <= room:
                break
            total -= n
            wait_until = max(wait_until, t + WINDOW_SEC)
        return max(0.0, wait_until - self.now())

    def note(self, key_id: Any, model: str, tokens: int, delay: float = 0.0) -> None:
        """Ghi một lượt sẽ gửi sau `delay` giây."""
        self._recent(self._ref(key_id, model)).append((self.now() + delay, tokens))

    def succeeded(self, key_id: Any, model: str) -> None:
        self._roll()
        ref = self._ref(key_id, model)
        self._spent[ref] = self._spent.get(ref, 0) + 1
        self._blocked.pop(ref, None)
        self._save()

    def block(self, key_id: Any, model: str, sec: float) -> None:
        self._blocked[self._ref(key_id, model)] = self.now() + sec
        self._save()

    def block_until_tomorrow(self, key_id: Any, model: str) -> None:
        self._blocked[self._ref(key_id, model)] = next_pacific_midnight(self.now())
        self._save()

    def hit_limit(self, key_id: Any, model: str, body: str) -> float:
        """Google báo 429. Trả về số giây model này phải nghỉ."""
        if is_daily(body):
            self.block_until_tomorrow(key_id, model)
        else:
            self.block(key_id, model, min(max(retry_sec(body) or 60.0, 1.0) + 0.5, 86_400.0))
        return self.blocked_for(key_id, model)

    def key_out_for(self, key_id: Any) -> float:
        """Số giây tới khi key có lại ít nhất một model; 0 nếu key vẫn còn model dùng được."""
        return min(self.blocked_for(key_id, m.id) for m in MODELS)

    def forget_blocks(self) -> None:
        """Người dùng bấm thử lại: hỏi Google lại từ đầu, vẫn giữ số lượt đã đếm."""
        self._blocked.clear()
        self._sent.clear()
        self._save()
