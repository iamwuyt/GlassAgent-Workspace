"""Thói quen nói của riêng người dùng: câu nào thì chạy lệnh nào, câu nào thì để AI. Chỉ nằm trong máy này.

Lumi học từ thẻ hỏi lại (xem runner.py). Thói quen chỉ giúp hiểu đúng câu nói: lệnh và tầng an toàn luôn được đọc lại từ
rules.json mỗi lần chạy, nên việc Tầng Cam vẫn hỏi như thường. Cùng cách làm với PersonalHabits.kt và PersonalHabits.swift.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import time
from dataclasses import asdict, dataclass, fields
from pathlib import Path
from typing import Any, Dict, List, Optional

from . import router

AI = "always_ai"
TIERS = ("green", "orange")
MOST = 300  # đầy thì bỏ câu lâu nhất chưa dùng


@dataclass
class Habit:
    said: str  # câu người dùng nói, để hiện trong Cài đặt
    to: str  # mã tác vụ, hoặc AI
    op: str = ""
    say: str = ""  # câu mẫu của lệnh gần nghĩa đã chọn; rỗng khi chính câu nói đã khớp lệnh đó
    count: int = 1
    last: float = 0.0

    @property
    def ai(self) -> bool:
        return self.to == AI


def key(text: str) -> str:
    return router.clean(text).lower()


def _same(a: router.Match, b: router.Match) -> bool:
    return (a.id, a.op, a.args) == (b.id, b.op, b.args)


class HabitStore:
    def __init__(self, path: Path, platform: str = "pc") -> None:
        self._path, self._platform = path, platform
        self._items: Dict[str, Habit] = {}
        try:
            for row in json.loads(path.read_text(encoding="utf-8")):
                self._keep(row)
        except (OSError, ValueError, TypeError, AttributeError):  # chưa có tệp, hoặc tệp hỏng: học lại từ đầu
            self._items = {}

    # ---------- học ----------
    def learn(self, text: str, picked: Optional[router.Match]) -> bool:
        """Nhớ lệnh người dùng đã chọn cho câu này, None là để AI. False: câu này không học được.

        Câu hẹn "6 giờ" chưa rõ sáng hay chiều thì không học, vì mỗi lần nói có thể là một giờ khác.
        """
        if picked is None:
            self._put(Habit(text.strip(), AI))
            return True
        if picked.tier not in TIERS:
            return False
        for say in ("", picked.eg):
            if any(_same(m, picked) for m in router.matches(say or text, self._platform)):
                self._put(Habit(text.strip(), picked.id, picked.op, say))
                return True
        return False

    def _put(self, habit: Habit) -> None:
        old = self._items.pop(key(habit.said), None)
        if old and (old.to, old.op, old.say) == (habit.to, habit.op, habit.say):
            habit.count = old.count + 1
        habit.last = time.time()
        self._items[key(habit.said)] = habit
        while len(self._items) > MOST:
            del self._items[min(self._items, key=lambda k: self._items[k].last)]
        self._save()

    # ---------- dùng ----------
    def find(self, text: str) -> Optional[Habit]:
        return self._items.get(key(text))

    def match(self, habit: Habit, text: str = "") -> Optional[router.Match]:
        """Lệnh của thói quen này theo luật đang có. None: câu để AI, hoặc bản mới đã bỏ lệnh đó."""
        said = habit.say or text or habit.said
        return next((m for m in router.matches(said, self._platform) if (m.id, m.op) == (habit.to, habit.op) and m.tier in TIERS), None)

    def used(self, text: str) -> None:
        habit = self.find(text)
        if habit:
            habit.count, habit.last = habit.count + 1, time.time()
            self._save()

    # ---------- xem và xóa ----------
    def rows(self) -> List[Dict[str, Any]]:
        """Mới dùng đứng trước, kèm tên việc để hiện trong Cài đặt."""
        now = dt.datetime.now()
        out = []
        for habit in sorted(self._items.values(), key=lambda h: -h.last):
            found = self.match(habit)
            name = "Hỏi AI" if habit.ai else router.label(found, now) if found else router.name(habit.to)
            out.append({**asdict(habit), "name": name[:1].upper() + name[1:]})
        return out

    def forget(self, text: str) -> None:
        if self._items.pop(key(text), None):
            self._save()

    def restore(self, row: Dict[str, Any]) -> bool:
        """Hoàn tác một lần xóa."""
        if not self._keep(row):
            return False
        self._save()
        return True

    def clear(self) -> None:
        self._items = {}
        self._save()

    def _keep(self, row: Dict[str, Any]) -> bool:
        habit = Habit(**{f.name: row[f.name] for f in fields(Habit) if f.name in row})
        if not key(habit.said) or not (habit.ai or router.name(habit.to)):
            return False
        self._items[key(habit.said)] = habit
        return True

    def _save(self) -> None:
        tmp = self._path.with_suffix(".tmp")
        try:
            tmp.write_text(json.dumps([asdict(h) for h in self._items.values()], ensure_ascii=False, indent=1), encoding="utf-8")
            os.replace(tmp, self._path)
        except OSError:  # ổ đĩa đầy: vẫn nhớ tới khi đóng app
            pass
