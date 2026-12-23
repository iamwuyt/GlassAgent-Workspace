"""Hẹn giờ, báo thức và lời nhắc chạy ngay trong backend, còn nguyên sau khi mở lại app."""
from __future__ import annotations

import asyncio
import calendar
import json
import threading
import time
import uuid
from pathlib import Path
from typing import Any, Awaitable, Callable, Collection, Dict, List, Optional

from . import windows

Broadcast = Callable[[Dict[str, Any]], Awaitable[None]]
MONTH = "month"  # mục lặp hằng tháng ghi ngày trong khóa này
DAY = 86400
LATE = 60  # trễ hơn một phút là do máy tắt hoặc ngủ
MAX_ITEMS = 50


def _unmute() -> None:
    try:
        with windows.Speaker() as speaker:
            speaker.muted = False
    except OSError:  # không có loa thì vẫn hiện thông báo
        pass


def monthly(day: int, at: float, now: float) -> float:
    """Lần tới sau `now` của ngày `day` hằng tháng, giữ nguyên giờ của `at`. Tháng thiếu ngày thì lấy ngày cuối tháng."""
    clock, year, month = time.localtime(at), *time.localtime(now)[:2]
    while True:
        last = calendar.monthrange(year, month)[1]
        then = time.mktime((year, month, min(day, last), clock.tm_hour, clock.tm_min, 0, 0, 0, -1))
        if then > now:
            return then
        year, month = (year + 1, 1) if month == 12 else (year, month + 1)


class TimerCenter:
    def __init__(self, path: Path, broadcast: Broadcast, now: Callable[[], float] = time.time) -> None:
        self._path, self._broadcast, self._now = path, broadcast, now
        self._lock = threading.RLock()
        self._items: List[Dict[str, Any]] = []
        self._stopwatch: Optional[float] = None
        self._ringing: List[Dict[str, Any]] = []
        self._task: Optional[asyncio.Task] = None
        self._changed = False
        self.on_then: Callable[[str], str] = lambda _phrase: ""  # làm một câu lệnh tới giờ, trả về câu báo
        self._focus: Dict[str, Any] = {}  # {"day", "seconds"}: thời gian tập trung của một ngày
        try:
            saved = json.loads(path.read_text(encoding="utf-8"))
            self._items = [i for i in saved["items"] if isinstance(i.get("at"), (int, float))]
            self._stopwatch = saved.get("stopwatch")
            self._focus = dict(saved.get("focus") or {})
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            pass

    # ---------- xem ----------
    def state(self) -> Dict[str, Any]:
        """Gói `timers` cho giao diện. Thời điểm tính bằng mili giây."""
        with self._lock:
            return {
                "type": "timers",
                "items": [{**i, "at": int(i["at"] * 1000)} for i in sorted(self._items, key=lambda i: i["at"])],
                "stopwatch": int(self._stopwatch * 1000) if self._stopwatch else None,
                "ringing": list(self._ringing),
            }

    # ---------- sửa ----------
    def _save(self) -> None:
        self._changed = True
        draft = self._path.with_suffix(".tmp")
        draft.write_text(json.dumps({"items": self._items, "stopwatch": self._stopwatch, "focus": self._focus}, ensure_ascii=False), encoding="utf-8")
        draft.replace(self._path)

    def add(self, kind: str, label: str, *, seconds: int = 0, at: float = 0, every: int = 0, wake: bool = False, then: str = "",
            month: int = 0) -> Dict[str, Any]:
        """`wake`: tới giờ thì bật tiếng loa trước khi reo. `then`: câu lệnh chạy khi tới giờ, thay cho chuông. `month`: lặp vào ngày này hằng tháng."""
        with self._lock:
            if len(self._items) >= MAX_ITEMS:
                raise RuntimeError(f"Đã có {MAX_ITEMS} lời nhắc và hẹn giờ. Bạn tắt bớt rồi đặt tiếp nhé.")
            if kind == "focus":  # mỗi lúc chỉ một phiên tập trung
                self._items = [i for i in self._items if i["kind"] != "focus"]
            item = {"id": uuid.uuid4().hex[:8], "kind": kind, "label": label[:200], "at": at or self._now() + seconds, "total": seconds, "every": every, "wake": wake,
                    **({"then": then} if then else {}), **({MONTH: month} if month else {})}
            self._items.append(item)
            self._save()
            return item

    def cancel(self, *, item_id: str = "", kinds: Collection[str] = (), label: str = "", times: Optional[Collection[str]] = None) -> int:
        """Bỏ các mục khớp; mục cùng loại đang kêu cũng im. Trả về số mục đã bỏ."""
        def hit(i: Dict[str, Any]) -> bool:
            if item_id:
                return i["id"] == item_id
            if label:
                return i["label"] == label
            return i["kind"] in kinds and (times is None or time.strftime("%H:%M", time.localtime(i["at"])) in times)
        with self._lock:
            before = {i["id"] for i in self._items + self._ringing}
            self._items = [i for i in self._items if not hit(i)]
            self._ringing = [i for i in self._ringing if not hit(i)]
            removed = len(before - {i["id"] for i in self._items + self._ringing})
            if removed:
                self._save()
            return removed

    def silence(self) -> int:
        with self._lock:
            count, self._ringing = len(self._ringing), []
            self._changed = self._changed or count > 0
            return count

    def _today(self) -> str:
        return time.strftime("%Y-%m-%d", time.localtime(self._now()))

    def focus_seconds(self) -> int:
        """Thời gian các phiên tập trung đã xong hôm nay, cộng phần đã qua của phiên đang chạy."""
        with self._lock:
            done = self._focus.get("seconds", 0) if self._focus.get("day") == self._today() else 0
            return int(done + sum(max(0, i["total"] - (i["at"] - self._now())) for i in self._items if i["kind"] == "focus"))

    def start_stopwatch(self) -> None:
        with self._lock:
            self._stopwatch = self._now()
            self._save()

    def stop_stopwatch(self) -> Optional[float]:
        with self._lock:
            if self._stopwatch is None:
                return None
            seconds, self._stopwatch = max(0.0, self._now() - self._stopwatch), None
            self._save()
            return seconds

    # ---------- chạy ----------
    async def flush(self) -> None:
        """Báo giao diện nếu danh sách vừa đổi."""
        if self._changed:
            self._changed = False
            await self._broadcast(self.state())

    def due(self) -> List[Dict[str, Any]]:
        """Lấy ra các mục tới giờ, hẹn lại mục lặp."""
        with self._lock:
            now = self._now()
            fired = [dict(i, late=now - i["at"] > LATE, at=int(i["at"] * 1000)) for i in self._items if i["at"] <= now]
            if not fired:
                return []
            keep = [i for i in self._items if i["at"] > now]
            ended = sum(f["total"] for f in fired if f["kind"] == "focus" and not f["late"])
            if ended:
                self._focus = {"day": self._today(), "seconds": self._focus.get("seconds", 0) * (self._focus.get("day") == self._today()) + ended}
            for item in self._items:
                if item["at"] <= now and item.get(MONTH):
                    keep.append({**item, "at": monthly(item[MONTH], item["at"], now)})
                elif item["at"] <= now and item["every"]:
                    # Lời nhắc hằng ngày giữ đúng giờ đã đặt, lời nhắc cách quãng đếm lại từ lúc reo.
                    rounds = int((now - item["at"]) // item["every"]) + 1
                    keep.append({**item, "at": item["at"] + rounds * item["every"] if item["every"] >= DAY else now + item["every"]})
            self._items = keep
            # Lỡ giờ lúc máy tắt thì chỉ báo bằng chữ, không reo chuông.
            self._ringing = [r for r in self._ringing if r["id"] not in {f["id"] for f in fired}] + [f for f in fired if not f["late"] and not f.get("then")]
            self._save()
            return fired

    async def _loop(self) -> None:
        while True:
            try:
                for item in self.due():
                    if item.get("wake") and not item["late"]:
                        await asyncio.to_thread(_unmute)
                    if item.get("then") and not item["late"]:
                        item["label"] = await asyncio.to_thread(self.on_then, item["then"]) or item["label"]
                    await self._broadcast({"type": "timer_ring", "item": item})
                await self.flush()
            except asyncio.CancelledError:
                raise
            except Exception:  # đĩa đầy hoặc giao diện vừa đóng: nhịp sau thử lại
                pass
            await asyncio.sleep(0.5)

    def start(self) -> None:
        self._task = asyncio.create_task(self._loop())

    async def stop(self) -> None:
        if self._task:
            self._task.cancel()
