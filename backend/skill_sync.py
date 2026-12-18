"""Chuyển đổi hai chiều giữa playbook PC và Kĩ Năng Android (schema 1.0).

Playbook PC là các bước bằng lời ("Mở Chrome", "Tìm tin..."), còn Kĩ Năng Android
là thao tác chạm/vuốt theo toạ độ tỷ lệ. Hai thứ không dịch 1-1 được, nên:

* PC -> Android: mỗi bước playbook thành một bước ``instruction`` (lời dặn cho AI
  trên điện thoại), Kĩ Năng có ``mode = "ai"``. Ghi chú dự phòng thành bộ nhớ.
* Android -> PC: mỗi thao tác được mô tả bằng lời để đọc, và Kĩ Năng gốc được giữ
  nguyên trong ``android_skill`` để gửi ngược lại không mất gì. Playbook loại này
  có ``platform = "android"`` và không được Agent PC tự chọn để chạy trên máy tính.

Module này chỉ gồm hàm thuần (không I/O) cộng hai hàm nhỏ làm việc với
``ConfigStore``, để server /mobile-bridge gọi khi nhận/gửi gói ``skill_sync``.
"""

from __future__ import annotations

import re
import time
from typing import Any, Dict, List, Optional

SCHEMA_VERSION = "1.0"
PLAYBOOK_ID_PREFIX = "pb_"  # id Kĩ Năng sinh ra từ playbook PC: "pb_<id playbook>"
ANDROID_PLATFORM = "android"
DEFAULT_DELAY = [0.8, 1.8]


# ---------------------------------------------------------------- PC -> Android
def playbook_to_skill(pb: Dict[str, Any]) -> Dict[str, Any]:
    """Trả về object Kĩ Năng (không có lớp bọc schemaVersion)."""
    original = pb.get("android_skill")
    if pb.get("platform") == ANDROID_PLATFORM and isinstance(original, dict):
        # Kĩ Năng vốn từ điện thoại: trả lại nguyên bản để không mất toạ độ.
        return dict(original)

    steps = [str(s).strip() for s in (pb.get("steps") or []) if str(s).strip()]
    keywords = [str(k).strip() for k in (pb.get("keywords") or []) if str(k).strip()]
    skill: Dict[str, Any] = {
        "id": PLAYBOOK_ID_PREFIX + str(pb.get("id") or int(time.time())),
        "name": str(pb.get("title") or "Quy trình từ PC")[:80],
        "trigger": keywords[0] if keywords else "",
        "mode": "ai",
        "humanize": True,
        "steps": [
            {
                "order": i + 1,
                "type": "instruction",
                "text": text,
                "delayRangeSec": list(DEFAULT_DELAY),
                "riskTier": "green",
            }
            for i, text in enumerate(steps)
        ],
        "memories": [],
    }
    notes = str(pb.get("fallback_notes") or "").strip()
    if notes:
        skill["memories"].append({"tag": "PC", "text": notes})
    return skill


def export_skill_json(skill: Dict[str, Any], exported_at: Optional[str] = None) -> Dict[str, Any]:
    """Lớp bọc giống tệp .json do Android xuất (để nhập tay bằng nút Nhập .json)."""
    return {
        "schemaVersion": SCHEMA_VERSION,
        "exportedAt": exported_at or time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "sourceDevice": "GlassAgent-Desktop",
        "skill": skill,
    }


# ---------------------------------------------------------------- Android -> PC
def _pct(v: Any) -> str:
    try:
        return f"{float(v) * 100:.0f}%"
    except (TypeError, ValueError):
        return "?"


def _swipe_direction(step: Dict[str, Any]) -> str:
    fr = step.get("fromRatio") or [0, 0]
    to = step.get("toRatio") or [0, 0]
    try:
        dx, dy = float(to[0]) - float(fr[0]), float(to[1]) - float(fr[1])
    except (TypeError, ValueError, IndexError):
        return ""
    if abs(dy) >= abs(dx):
        return "lên" if dy < 0 else "xuống"
    return "sang trái" if dx < 0 else "sang phải"


def describe_step(step: Dict[str, Any]) -> str:
    """Một thao tác Android -> câu tiếng Việt cho người và Agent PC đọc."""
    kind = str(step.get("type") or "tap")
    if kind == "instruction":
        return str(step.get("text") or "")
    if kind == "tap":
        label = step.get("targetText") or step.get("resourceId") or ""
        where = f"({_pct(step.get('xRatio'))}, {_pct(step.get('yRatio'))})"
        return f"Chạm \"{label}\" {where}" if label else f"Chạm vào {where}"
    if kind == "swipe":
        return f"Vuốt {_swipe_direction(step)}".strip()
    if kind == "input":
        return f"Nhập chữ: {step.get('text', '')}"
    if kind == "wait":
        try:
            sec = int(step.get("durationMs", 0)) / 1000
        except (TypeError, ValueError):
            sec = 0
        return f"Chờ {sec:g} giây"
    if kind == "back":
        return "Bấm Quay lại"
    if kind == "home":
        return "Về màn hình chính"
    return kind


def _keywords(skill: Dict[str, Any]) -> List[str]:
    out: List[str] = []
    for w in [str(skill.get("trigger") or "")] + re.split(r"[\s()\[\],.]+", str(skill.get("name") or "")):
        w = w.strip().lower()
        if len(w) >= 2 and w not in out and not w.isdigit():
            out.append(w)
    return out[:10]


def skill_to_playbook(skill: Dict[str, Any], existing_id: Optional[str] = None) -> Dict[str, Any]:
    """Kĩ Năng Android -> playbook PC.

    Nếu Kĩ Năng chỉ gồm bước ``instruction`` và có id ``pb_<x>`` thì đây là playbook
    PC đi một vòng qua điện thoại: trả về playbook PC thường với id ``x``.
    """
    steps = [s for s in (skill.get("steps") or []) if isinstance(s, dict)]
    steps.sort(key=lambda s: s.get("order", 0))
    sid = str(skill.get("id") or "")
    memories = [m for m in (skill.get("memories") or []) if isinstance(m, dict)]
    notes = " ".join(str(m.get("text", "")) for m in memories if m.get("text"))[:400]
    now = time.time()

    pure_text = bool(steps) and all(s.get("type") == "instruction" for s in steps)
    if pure_text and sid.startswith(PLAYBOOK_ID_PREFIX):
        return {
            "id": sid[len(PLAYBOOK_ID_PREFIX):],
            "title": str(skill.get("name") or "Quy trình")[:80],
            "keywords": _keywords(skill),
            "preferred_mode": "browser_cdp",
            "steps": [describe_step(s) for s in steps][:8],
            "fallback_notes": notes,
            "source": "android_edit",
            "updated_at": now,
        }

    return {
        "id": existing_id or "and_" + (re.sub(r"[^A-Za-z0-9_]", "", sid)[:24] or str(int(now))),
        "title": str(skill.get("name") or "Kĩ Năng Android")[:80],
        "keywords": _keywords(skill),
        # Không chạy được trên PC; giữ giá trị hợp lệ để UI/PlaybookBody không vỡ.
        "preferred_mode": "desktop_vision",
        "platform": ANDROID_PLATFORM,
        "steps": [describe_step(s) for s in steps],
        "fallback_notes": notes,
        "prompt_template": "",
        "source": "android",
        "android_skill_id": sid,
        "android_skill": skill,
        "updated_at": now,
    }


# ---------------------------------------------------------------- Kết nối store
def apply_incoming_skill(store: Any, payload: Dict[str, Any]) -> Dict[str, Any]:
    """Xử lý gói ``skill_sync`` từ điện thoại. Trả về playbook đã lưu."""
    skill = payload.get("skill") if isinstance(payload.get("skill"), dict) else payload
    if not isinstance(skill, dict) or not isinstance(skill.get("steps"), list):
        raise ValueError("Gói skill_sync không có Kĩ Năng hợp lệ")
    items = store.list_playbooks()
    sid = str(skill.get("id") or "")
    existing = next((p for p in items if sid and p.get("android_skill_id") == sid), None)
    pb = skill_to_playbook(skill, existing_id=existing.get("id") if existing else None)
    return store.upsert_playbook(pb)


def outgoing_skill_frames(store: Any, playbook_ids: Optional[List[str]] = None) -> List[Dict[str, Any]]:
    """Các gói ``skill_sync`` PC gửi xuống điện thoại (mặc định: mọi playbook)."""
    frames = []
    for pb in store.list_playbooks():
        if playbook_ids is not None and pb.get("id") not in playbook_ids:
            continue
        if not pb.get("steps") and not pb.get("android_skill"):
            continue
        frames.append({"type": "skill_sync", "payload": {"source": "pc", "skill": playbook_to_skill(pb)}})
    return frames
