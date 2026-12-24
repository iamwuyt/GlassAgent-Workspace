"""Giới hạn số lần gọi mỗi phút cho từng API key (Cài đặt, API Key, Chế độ Key API).

Đếm theo cửa sổ trượt: trong 60 giây bất kỳ, 1 key không gửi quá số lần đã đặt. Chạm mức thì nơi gọi
chờ (hoặc chuyển sang key còn lượt) thay vì để nhà cung cấp trả lỗi 429.
"""

from __future__ import annotations

import contextvars
import time
from collections import deque
from typing import Any, Awaitable, Callable, Deque, Dict, Optional

# Cộng thêm 1 giây để bù độ trễ mạng giữa máy này và máy chủ của nhà cung cấp.
WINDOW_SEC = 61.0

# Được gọi khi bắt đầu/kết thúc chờ, để Agent báo cho người dùng và ngừng đếm giờ. Mỗi lượt chạy có hook riêng.
WaitHook = Callable[[Dict[str, Any]], Awaitable[None]]
_wait_hook: contextvars.ContextVar[Optional[WaitHook]] = contextvars.ContextVar("glass_rate_wait_hook", default=None)


def set_wait_hook(hook: Optional[WaitHook]) -> contextvars.Token:
    return _wait_hook.set(hook)


async def notify_wait(event: Dict[str, Any]) -> None:
    hook = _wait_hook.get()
    if hook is not None:
        await hook(event)


class RateLimiter:
    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self.clock = clock
        self._sent: Dict[str, Deque[float]] = {}

    def _recent(self, bucket: str) -> Deque[float]:
        stamps = self._sent.setdefault(bucket, deque())
        limit = self.clock() - WINDOW_SEC
        while stamps and stamps[0] <= limit:
            stamps.popleft()
        return stamps

    def wait_time(self, bucket: str, rpm: int) -> float:
        """Số giây phải chờ trước khi được gửi thêm 1 lượt (0 = gửi ngay). rpm <= 0 nghĩa là không giới hạn."""
        if rpm <= 0:
            return 0.0
        stamps = self._recent(bucket)
        if len(stamps) < rpm:
            return 0.0
        return max(0.0, stamps[-rpm] + WINDOW_SEC - self.clock())

    def record(self, bucket: str, delay: float = 0.0) -> None:
        """Ghi 1 lượt gọi sẽ gửi sau `delay` giây. Luôn đếm, để đổi giới hạn giữa chừng vẫn tính đúng."""
        self._recent(bucket).append(self.clock() + max(0.0, delay))
