"""Đồng bộ Kĩ Năng Android với PC qua /mobile-bridge.

Kĩ Năng điện thoại (auto click + AI qua Trợ năng) và playbook PC (computer use,
Chrome) chạy bằng hai cách điều khiển khác nhau, nên không chạy chéo:

* Điện thoại -> PC: Kĩ Năng được lưu thành playbook ``platform = "android"`` để
  xem trên PC. Các bước được mô tả bằng lời, Kĩ Năng gốc giữ nguyên trong
  ``android_skill``. Agent PC không bao giờ tự chọn hay chạy playbook loại này.
* PC -> điện thoại: PC chỉ gửi lệnh ``agent_dispatch`` với ``skillId`` để điện
  thoại tự chạy Kĩ Năng của nó, hoặc gửi trả bản sao Kĩ Năng (khôi phục).
  Playbook PC thường không bao giờ được gửi xuống điện thoại.

Module chỉ gồm hàm thuần cộng hai hàm nhỏ làm việc với ``ConfigStore``, để
server /mobile-bridge gọi khi nhận/gửi gói tin.
"""

from __future__ import annotations

import re
import time
from typing import Any, Dict, List, Optional

from computer_use import describe_action
from skills.skill_store import SkillStore, example_ask

SKILL_ID = "skill:"  # Kĩ Năng Lumi đã học, nằm chung danh sách quy trình PC gửi xuống điện thoại
SCHEMA_VERSION = "1.0"
ANDROID_PLATFORM = "android"


def is_android_playbook(pb: Dict[str, Any]) -> bool:
    return pb.get("platform") == ANDROID_PLATFORM and isinstance(pb.get("android_skill"), dict)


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
    """Một thao tác Android -> câu tiếng Việt để người xem trên PC đọc."""
    kind = str(step.get("type") or "tap")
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
    """Kĩ Năng Android -> playbook PC chỉ để xem (``platform = "android"``)."""
    steps = [s for s in (skill.get("steps") or []) if isinstance(s, dict)]
    steps.sort(key=lambda s: s.get("order", 0))
    sid = str(skill.get("id") or "")
    memories = [m for m in (skill.get("memories") or []) if isinstance(m, dict)]
    notes = " ".join(str(m.get("text", "")) for m in memories if m.get("text"))[:400]
    now = time.time()
    return {
        "id": existing_id or "and_" + (re.sub(r"[^A-Za-z0-9_]", "", sid)[:24] or str(int(now))),
        "title": str(skill.get("name") or "Kĩ Năng Android")[:80],
        "keywords": _keywords(skill),
        # Không chạy trên PC; giữ giá trị hợp lệ để UI/PlaybookBody không vỡ.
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


# ---------------------------------------------------------------- PC -> Android
def run_on_phone_frame(pb: Dict[str, Any]) -> Dict[str, Any]:
    """Gói ``agent_dispatch`` bảo điện thoại chạy Kĩ Năng gốc của playbook này."""
    if not is_android_playbook(pb):
        raise ValueError("Chỉ chạy được trên điện thoại các Kĩ Năng đến từ điện thoại")
    skill_id = str(pb.get("android_skill_id") or pb["android_skill"].get("id", ""))
    return {"type": "agent_dispatch", "payload": {"skillId": skill_id, "prompt": ""}}


def export_skill_json(pb: Dict[str, Any], exported_at: Optional[str] = None) -> Dict[str, Any]:
    """Tệp .json giống tệp Android xuất, để nhập lại trên điện thoại (khôi phục)."""
    if not is_android_playbook(pb):
        raise ValueError("Playbook PC không chuyển được thành Kĩ Năng điện thoại")
    return {
        "schemaVersion": SCHEMA_VERSION,
        "exportedAt": exported_at or time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "sourceDevice": "GlassAgent-Desktop",
        "skill": dict(pb["android_skill"]),
    }


# ---------------------------------------------------------------- Kết nối store
def apply_incoming_skill(store: Any, payload: Dict[str, Any]) -> Dict[str, Any]:
    """Xử lý gói ``skill_sync`` từ điện thoại. Trả về playbook đã lưu."""
    skill = payload.get("skill") if isinstance(payload.get("skill"), dict) else payload
    if not isinstance(skill, dict) or not isinstance(skill.get("steps"), list):
        raise ValueError("Gói skill_sync không có Kĩ Năng hợp lệ")
    sid = str(skill.get("id") or "")
    existing = next((p for p in store.list_playbooks() if sid and p.get("android_skill_id") == sid), None)
    pb = skill_to_playbook(skill, existing_id=existing.get("id") if existing else None)
    return store.upsert_playbook(pb)


def outgoing_skill_frames(store: Any, playbook_ids: Optional[List[str]] = None) -> List[Dict[str, Any]]:
    """Gói ``skill_sync`` gửi trả Kĩ Năng điện thoại đã lưu trên PC (khôi phục).

    Playbook PC thường bị bỏ qua: chúng không chạy được trên điện thoại.
    """
    frames = []
    for pb in store.list_playbooks():
        if playbook_ids is not None and pb.get("id") not in playbook_ids:
            continue
        if not is_android_playbook(pb):
            continue
        frames.append({"type": "skill_sync", "payload": {"source": "pc", "skill": dict(pb["android_skill"])}})
    return frames


# ---------------------------------------------------------------- Điện thoại ra lệnh PC
RUN_PREFIX = "[Chạy quy trình đã lưu: "


def playbook_list_frame(store: Any) -> Dict[str, Any]:
    """Gói ``playbook_list`` gửi danh sách playbook PC xuống điện thoại.

    Điện thoại chỉ hiển thị và bấm "Chạy trên PC"; không bao giờ tự chạy chúng.
    """
    items = []
    for pb in store.list_playbooks():
        if is_android_playbook(pb) or not pb.get("title"):
            continue
        items.append({
            "id": str(pb.get("id") or ""),
            "title": str(pb["title"])[:80],
            "steps": [str(s) for s in (pb.get("steps") or [])][:8],
            "mode": str(pb.get("preferred_mode") or "browser_cdp"),
        })
    learned = [
        {"id": f"{SKILL_ID}{s['id']}", "title": s["name"], "steps": [describe_action(step) for step in s["steps"]][:8], "mode": "skill", "say": example_ask(s)}
        for s in SkillStore().list() if s.get("enabled", True)
    ]
    return {"type": "playbook_list", "payload": {"source": "pc", "playbooks": [*learned, *items]}}


def run_prompt_for(store: Any, playbook_id: str = "", title: str = "") -> Optional[str]:
    """Câu lệnh để Agent PC chạy thẳng playbook (cùng cú pháp nút Chạy trên PC), hoặc câu gọi của Kĩ Năng đã học."""
    if playbook_id.startswith(SKILL_ID):
        skill = SkillStore().get(playbook_id.removeprefix(SKILL_ID))
        return example_ask(skill) if skill else None
    for pb in store.list_playbooks():
        if is_android_playbook(pb):
            continue
        if (playbook_id and pb.get("id") == playbook_id) or (title and pb.get("title") == title):
            return f"{RUN_PREFIX}{pb.get('title', '')}]"
    return None
