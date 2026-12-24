"""Kho Kĩ Năng Lumi đã học, mỗi Kĩ Năng một tệp ~/.glassagent/skills/<id>.json, và nhận ra câu gọi Kĩ Năng.

Câu gọi là câu người dùng từng nhờ, chỗ thay đổi được viết là {{tên}}: "Tìm {{từ khóa}} trên trang ABC".
"""
from __future__ import annotations

import json
import re
import time
import unicodedata
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from config_store import _atomic_write_json
from glass_home import glass_home
from local_actions import router

SLOT = re.compile(r"\{\{\s*([^{}]+?)\s*\}\}")
DRAFT_DAYS, TRASH_DAYS = 3, 1
MIN_FIXED_WORDS = 2  # ít chữ cố định hơn thì câu nào cũng khớp
Found = Tuple[Dict[str, Any], Dict[str, str]]


def same(text: str) -> str:
    """Dạng để so hai câu: chữ thường, bỏ dấu câu và lời đưa đẩy."""
    return router.plain_ask(text).lower()


def _fixed(phrase: str) -> List[str]:
    return [same(part) for part in SLOT.split(phrase)[::2]]


def fixed_words(phrase: str) -> int:
    return sum(len(part.split()) for part in _fixed(phrase))


def skeleton(phrase: str) -> str:
    return "|".join(_fixed(phrase))


def _no_marks(text: str) -> str:
    flat = unicodedata.normalize("NFD", text.lower())
    return "".join(c for c in flat if not unicodedata.combining(c)).replace("đ", "d")


def _pattern(phrase: str, plain: bool) -> Tuple[re.Pattern[str], List[str]]:
    said = SLOT.sub(lambda m: f" \x00{m.group(1)}\x01 ", phrase)
    names: List[str] = []
    out = []
    for part in re.split(r"(\x00.*?\x01)", said):
        if part.startswith("\x00"):
            names.append(part[1:-1])
            out.append("(.+?)")
        elif words := router.clean(part).split():
            out.append(r"\s+".join(re.escape(_no_marks(w) if plain else w) for w in words))
    return re.compile(r"\s+".join(out), re.IGNORECASE), names


def _as_typed(value: str, raw: str, last: bool) -> str:
    """Lấy lại phần người dùng gõ, còn nguyên dấu câu ("Chúc ngủ ngon!")."""
    found = re.search(r"\W+".join(map(re.escape, value.split())), raw, re.IGNORECASE)
    if not found:
        return value
    tail = re.match(r"[!?…)]+", raw[found.end():]) if last else None
    return found.group() + (tail.group() if tail else "")


def read_phrase(phrase: str, prompt: str) -> Optional[Dict[str, str]]:
    """Giá trị của từng chỗ thay đổi nếu câu nhờ khớp trọn câu gọi, None nếu không khớp."""
    raw = unicodedata.normalize("NFC", prompt)
    for said in dict.fromkeys((router.clean(prompt), router.plain_ask(prompt))):
        for plain in (False, True):
            if plain and _no_marks(said) != said.lower():
                continue  # người dùng gõ có dấu thì phải khớp đúng dấu
            pattern, names = _pattern(phrase, plain)
            if found := pattern.fullmatch(_no_marks(said) if plain else said):
                values = [said[a:b] for a, b in (found.span(i + 1) for i in range(len(names)))]
                return {n: _as_typed(v, raw, i == len(names) - 1) for i, (n, v) in enumerate(zip(names, values))}
    return None


def usable(skill: Dict[str, Any]) -> bool:
    """Tệp Kĩ Năng đúng khung, và mọi chỗ thay đổi đều có giá trị mẫu."""
    try:
        names = [str(p["name"]) for p in skill["params"]]
        return (
            bool(re.fullmatch(r"[A-Za-z0-9_-]{1,40}", skill["id"])) and bool(skill["steps"]) and fixed_words(skill["phrase"]) >= MIN_FIXED_WORDS
            and all(isinstance(s["type"], str) for s in skill["steps"]) and all(isinstance(p["example"], str) for p in skill["params"])
            and isinstance(skill["name"], str) and float(skill["created_at"]) > 0
            and set(SLOT.findall(json.dumps(skill["steps"], ensure_ascii=False))) | set(SLOT.findall(skill["phrase"])) <= set(names)
        )
    except (KeyError, TypeError, ValueError):
        return False


class SkillStore:
    def __init__(self, folder: Optional[Path] = None) -> None:
        self._folder = folder

    @property
    def folder(self) -> Path:
        folder = self._folder or glass_home() / "skills"
        folder.mkdir(parents=True, exist_ok=True)
        return folder

    def _path(self, skill_id: str) -> Path:
        return self.folder / f"{re.sub(r'[^A-Za-z0-9_-]', '', skill_id) or '_'}.json"

    def _write(self, skill: Dict[str, Any]) -> Dict[str, Any]:
        _atomic_write_json(self._path(skill["id"]), skill)
        return skill

    def _all(self) -> List[Dict[str, Any]]:
        found, now = [], time.time()
        for path in self.folder.glob("*.json"):
            try:
                skill = json.loads(path.read_text(encoding="utf-8"))
                if not usable(skill) or path.stem != skill["id"]:
                    continue
                old = now - float(skill["created_at"]) > DRAFT_DAYS * 86400 if skill.get("draft") else now - float(skill.get("deleted_at") or now) > TRASH_DAYS * 86400
            except (OSError, ValueError, KeyError, TypeError):  # tệp người dùng sửa hỏng: bỏ qua, không xóa
                continue
            if old:
                path.unlink(missing_ok=True)
            else:
                found.append(skill)
        return sorted(found, key=lambda s: -float(s["created_at"]))

    def list(self) -> List[Dict[str, Any]]:
        return [s for s in self._all() if not s.get("draft") and not s.get("deleted_at")]

    def get(self, skill_id: str) -> Optional[Dict[str, Any]]:
        """Kĩ Năng hoặc bản đang chờ người dùng quyết định lưu."""
        return next((s for s in self._all() if s["id"] == skill_id and not s.get("deleted_at")), None)

    def draft(self, skill: Dict[str, Any]) -> Dict[str, Any]:
        """Giữ tạm trong lúc hỏi người dùng có muốn lưu không."""
        return self._write({"id": uuid.uuid4().hex[:8], **skill, "draft": True, "enabled": True, "runs": 0, "tokens_saved": 0, "created_at": time.time()})

    def update(self, skill_id: str, *, name: Optional[str] = None, phrase: Optional[str] = None, enabled: Optional[bool] = None, keep: bool = False) -> Dict[str, Any]:
        """`keep`: người dùng đồng ý lưu. Báo KeyError nếu không còn, ValueError nếu câu gọi không dùng được."""
        skill = self.get(skill_id)
        if not skill:
            raise KeyError(skill_id)
        if name is not None and name.strip():
            skill["name"] = name.strip()[:80]
        if phrase is not None:
            skill["phrase"] = self._checked(skill, phrase)
        if enabled is not None:
            skill["enabled"] = enabled
        if keep:
            skill.pop("draft", None)
        if not skill.get("draft"):
            for other in self.list():  # học lại đúng câu gọi cũ thì bản mới thay bản cũ
                if other["id"] != skill_id and skeleton(other["phrase"]) == skeleton(skill["phrase"]):
                    if not keep:
                        raise ValueError(f"Câu gọi này trùng với Kĩ Năng “{other['name']}”.")
                    self.delete(other["id"])
        return self._write(skill)

    @staticmethod
    def _checked(skill: Dict[str, Any], phrase: str) -> str:
        phrase = SLOT.sub(lambda m: f"{{{{{m.group(1)}}}}}", re.sub(r"\s+", " ", phrase)).strip()[:300]
        names, known = SLOT.findall(phrase), [p["name"] for p in skill["params"]]
        if any(n not in known for n in names) or len(set(names)) != len(names):
            raise ValueError("Chỗ thay đổi trong câu gọi phải giữ đúng tên: " + ", ".join(f"{{{{{n}}}}}" for n in known) if known else "Kĩ Năng này không có chỗ nào thay đổi được.")
        if re.search(r"\}\}\s*\{\{", phrase):
            raise ValueError("Hai chỗ thay đổi cần có chữ ở giữa để Lumi phân biệt.")
        if fixed_words(phrase) < MIN_FIXED_WORDS:
            raise ValueError("Câu gọi cần ít nhất hai chữ cố định.")
        if router.match(filled(phrase, {p["name"]: p["example"] for p in skill["params"]}), "pc"):
            raise ValueError("Câu này Lumi đã làm được ngay tại máy, bạn đặt câu khác nhé.")
        return phrase

    def delete(self, skill_id: str) -> bool:
        """Bản nháp thì xóa hẳn, Kĩ Năng thì còn lấy lại được trong một ngày."""
        skill = self.get(skill_id)
        if not skill:
            return False
        if skill.get("draft"):
            self._path(skill_id).unlink(missing_ok=True)
        else:
            self._write({**skill, "deleted_at": time.time()})
        return True

    def restore(self, skill_id: str) -> bool:
        skill = next((s for s in self._all() if s["id"] == skill_id and s.get("deleted_at")), None)
        if skill:
            self._write({k: v for k, v in skill.items() if k != "deleted_at"})
        return bool(skill)

    def export(self) -> List[Dict[str, Any]]:
        return self.list()

    def load(self, skills: Any) -> int:
        """Nhập từ tệp sao lưu; Kĩ Năng đã có thì giữ bản đang dùng."""
        have, added = {s["id"] for s in self._all()}, 0
        for skill in skills if isinstance(skills, list) else []:
            if isinstance(skill, dict) and usable(skill) and skill["id"] not in have:
                self._write({**skill, "enabled": bool(skill.get("enabled", True))})
                added += 1
        return added

    def ran(self, skill_id: str, healed: Dict[int, Dict[str, Any]], tokens_spent: int) -> Optional[Dict[str, Any]]:
        """Chạy trọn: đếm lượt, và nhớ chỗ mới của những nút vừa phải tìm lại."""
        skill = self.get(skill_id)
        if not skill:
            return None
        for i, fresh in healed.items():
            skill["steps"][i] = {**{k: v for k, v in skill["steps"][i].items() if k not in ("mark", "rel")}, **fresh}
        skill["runs"] = int(skill.get("runs") or 0) + 1
        skill["tokens_saved"] = int(skill.get("tokens_saved") or 0) + max(0, int(skill.get("tokens") or 0) - tokens_spent)
        skill["last_run"] = time.time()
        return self._write(skill)

    def match(self, prompt: str) -> Optional[Found]:
        """Kĩ Năng đang bật khớp trọn câu nhờ; nhiều cái cùng khớp thì lấy cái có nhiều chữ cố định nhất."""
        found = [(s, values) for s in self.list() if s.get("enabled", True) and (values := read_phrase(s["phrase"], prompt)) is not None]
        return max(found, key=lambda f: fixed_words(f[0]["phrase"]), default=None)


def filled(phrase: str, values: Dict[str, str]) -> str:
    return SLOT.sub(lambda m: values.get(m.group(1), m.group(0)), phrase)


def example_ask(skill: Dict[str, Any]) -> str:
    """Câu nhờ mẫu, dùng khi bấm Chạy thử hoặc chạy từ điện thoại."""
    return filled(skill["phrase"], {p["name"]: p["example"] for p in skill["params"]})
