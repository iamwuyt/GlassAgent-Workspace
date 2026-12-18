"""Phân vai theo API key: 1 key làm Điều phối, các key còn lại làm Sub-Agent.

Bật trong Cài đặt → Chia vai Model → "Phân vai theo API key".
- Mọi lệnh gọi role "coordinator" (lập kế hoạch, chia nhánh, tổng hợp, đổi hướng)
  đi qua key Điều phối đã chọn.
- Mọi lệnh gọi còn lại trong lúc Agent chạy (Chrome CDP, Vision, chat, code...)
  đi qua các key Sub-Agent. Mỗi nhánh song song được gán 1 key riêng
  (nhánh 1 → key Sub-Agent 1, nhánh 2 → key Sub-Agent 2, ... quay vòng nếu thiếu key),
  nên các nhánh không tranh hạn mức (RPM) của nhau.
- Khi key được gán hết quota/lỗi và "Tự đổi key đến khi xong" đang bật, hệ thống
  thử các key Sub-Agent khác, cuối cùng mới dùng tới key Điều phối.
"""

from __future__ import annotations

import contextvars
import itertools
from typing import Any, Dict, List, Optional, Tuple

# Các nhà cung cấp chat LLM có thể nhận vai (bỏ qua nhà cung cấp chỉ tạo ảnh).
TEXT_PROVIDERS = ("gemini", "groq", "openrouter", "mistral", "deepseek", "cloudflare", "openai", "anthropic")

# Số thứ tự nhánh Sub-Agent của tác vụ asyncio hiện tại (None = luồng chính).
# asyncio.gather/create_task sao chép context, nên đặt giá trị bên trong mỗi nhánh là đủ.
_subagent_slot: contextvars.ContextVar[Optional[int]] = contextvars.ContextVar("glass_subagent_slot", default=None)

KeyRef = Tuple[str, Dict[str, Any]]  # (provider, key_entry)

# Lệnh gọi lẻ ngoài nhánh (chat, tìm kiếm, tạo ảnh, code...) được chia đều lần lượt cho các key Sub-Agent.
_round_robin = itertools.count()


def set_subagent_slot(slot: Optional[int]) -> contextvars.Token:
    return _subagent_slot.set(slot)


def reset_subagent_slot(token: contextvars.Token) -> None:
    _subagent_slot.reset(token)


def current_subagent_slot() -> Optional[int]:
    return _subagent_slot.get()


def parse_key_ref(raw: Any) -> Optional[Tuple[str, str]]:
    text = str(raw or "").strip()
    if ":" not in text:
        return None
    provider, key_id = text.split(":", 1)
    provider, key_id = provider.strip(), key_id.strip()
    if not provider or not key_id:
        return None
    return provider, key_id


def is_enabled(config: Dict[str, Any]) -> bool:
    settings = config.get("settings", {}) or {}
    return bool(settings.get("key_roles_enabled")) and parse_key_ref(settings.get("coordinator_key")) is not None


def _all_active_keys(config: Dict[str, Any]) -> List[KeyRef]:
    out: List[KeyRef] = []
    providers = config.get("providers", {}) or {}
    for provider in TEXT_PROVIDERS:
        for entry in (providers.get(provider, {}) or {}).get("keys", []) or []:
            if entry.get("enabled") and entry.get("key"):
                out.append((provider, entry))
    return out


def coordinator_key(config: Dict[str, Any]) -> Optional[KeyRef]:
    ref = parse_key_ref((config.get("settings", {}) or {}).get("coordinator_key"))
    if not ref:
        return None
    for provider, entry in _all_active_keys(config):
        if provider == ref[0] and entry.get("id") == ref[1]:
            return provider, entry
    return None


def subagent_pool(config: Dict[str, Any]) -> List[KeyRef]:
    """Các key Sub-Agent theo thứ tự cố định (nhà cung cấp → thứ tự thêm key)."""
    ref = parse_key_ref((config.get("settings", {}) or {}).get("coordinator_key"))
    return [
        (p, e) for p, e in _all_active_keys(config)
        if not (ref and p == ref[0] and e.get("id") == ref[1])
    ]


def _usable_first(keys: List[KeyRef]) -> List[KeyRef]:
    """Giữ thứ tự nhưng đẩy key hỏng/hết quota xuống cuối."""
    def rank(item: KeyRef) -> int:
        status = item[1].get("status")
        if status == "invalid":
            return 2
        if status == "quota_exceeded":
            return 1
        return 0
    return sorted(keys, key=rank)


def route_keys(config: Dict[str, Any], role: str, auto_rotate: bool) -> Optional[List[KeyRef]]:
    """Trả về danh sách key theo thứ tự cần thử, hoặc None nếu không bật phân vai.

    Ngoài nhánh Sub-Agent, role "coordinator" (lập kế hoạch, tổng hợp, đổi hướng) → key Điều phối,
    rồi (nếu tự đổi key) các key Sub-Agent.
    Còn lại (trong nhánh Sub-Agent, vòng Chrome CDP/Vision) → key Sub-Agent của nhánh; lệnh gọi lẻ
    (chat, tìm kiếm, suy nghĩ, code, tạo ảnh, đọc ảnh/video) → lần lượt từng key Sub-Agent.
    Sau đó thử các Sub-Agent khác, cuối cùng key Điều phối.
    """
    if not is_enabled(config):
        return None
    coord = coordinator_key(config)
    pool = subagent_pool(config)
    if coord is None and not pool:
        return None

    slot = current_subagent_slot()
    # Trong nhánh Sub-Agent thì mọi lệnh gọi (kể cả role "coordinator" của vòng Chrome CDP) là việc của Sub-Agent.
    if role == "coordinator" and slot is None:
        if coord is None:
            return _usable_first(pool) if auto_rotate else pool[:1]
        return [coord] + (_usable_first(pool) if auto_rotate else [])

    if not pool:
        # Chỉ có 1 key: Điều phối kiêm luôn Sub-Agent.
        return [coord] if coord else None

    start = (slot if slot is not None else next(_round_robin)) % len(pool)
    rotated = pool[start:] + pool[:start]
    assigned, rest = rotated[0], rotated[1:]
    if not auto_rotate:
        return [assigned]
    ordered = [assigned] + _usable_first(rest)
    if coord:
        ordered.append(coord)
    return ordered


def ordered_provider_keys(config: Dict[str, Any], provider: str, role: str = "work") -> Optional[List[Dict[str, Any]]]:
    """Thứ tự key của 1 nhà cung cấp theo phân vai (cho tìm kiếm Google, tạo ảnh, đọc video...).

    Trả về None khi không bật phân vai hoặc nhà cung cấp không có key nào trong phân vai → dùng thứ tự mặc định.
    """
    auto_rotate = bool((config.get("settings", {}) or {}).get("auto_rotate_until_done", True))
    routed = route_keys(config, role, auto_rotate)
    if not routed:
        return None
    picked = [entry for prov, entry in routed if prov == provider]
    if not picked and not auto_rotate:
        # Key được gán thuộc nhà cung cấp khác: vẫn cho dùng key của nhà cung cấp này theo thứ tự phân vai.
        picked = [entry for prov, entry in route_keys(config, role, True) or [] if prov == provider]
    return picked or None


def describe(config: Dict[str, Any]) -> Dict[str, Any]:
    """Tóm tắt cho giao diện và prompt Điều phối."""
    coord = coordinator_key(config)
    pool = subagent_pool(config)

    def _info(item: KeyRef) -> Dict[str, Any]:
        provider, entry = item
        return {
            "ref": f"{provider}:{entry.get('id')}",
            "provider": provider,
            "label": entry.get("label") or entry.get("id"),
            "status": entry.get("status"),
        }

    return {
        "enabled": is_enabled(config),
        "coordinator": _info(coord) if coord else None,
        "subagents": [_info(x) for x in pool],
    }


def max_parallel_subtasks(config: Dict[str, Any], default: int = 4, hard_cap: int = 8) -> int:
    """Khi bật phân vai, cho phép số nhánh song song bằng số key Sub-Agent (tối thiểu default, tối đa hard_cap)."""
    if not is_enabled(config):
        return default
    return max(default, min(hard_cap, len(subagent_pool(config))))
