"""Chế độ Key API: 1 key làm Điều phối, các key còn lại làm Sub-Agent (chỉ gọi khi cần).

Bật trong Cài đặt, API Key, Chế độ Key API.
- Key Điều phối xử lý mọi việc thường ngày ở mọi chế độ (Trò chuyện, Tìm kiếm, Suy nghĩ, Code,
  Tạo ảnh, đọc ảnh/video, Agent).
- Key Sub-Agent chỉ được gọi khi cần: khi Agent chia việc thành nhánh song song (mỗi nhánh 1 key
  riêng, không tranh hạn mức của nhau), hoặc khi key đang dùng hết hạn mức và "Tự xoay key" đang bật.
- Có 5 ô Sub-Agent, mỗi ô chọn key, model và số lần gọi mỗi phút riêng. Ô để "Tự động" lấy key còn trống
  theo thứ tự. Key không nằm trong ô nào là key dự phòng.
"""

from __future__ import annotations

import contextvars
from typing import Any, Dict, List, Optional, Tuple

# Các nhà cung cấp chat LLM có thể nhận vai (bỏ qua nhà cung cấp chỉ tạo ảnh).
TEXT_PROVIDERS = ("gemini", "groq", "openrouter", "mistral", "deepseek", "cloudflare", "openai", "anthropic")

# Số thứ tự nhánh Sub-Agent của tác vụ asyncio hiện tại (None = luồng chính).
# asyncio.gather/create_task sao chép context, nên đặt giá trị bên trong mỗi nhánh là đủ.
_subagent_slot: contextvars.ContextVar[Optional[int]] = contextvars.ContextVar("glass_subagent_slot", default=None)

KeyRef = Tuple[str, Dict[str, Any]]  # (provider, key_entry)

SUBAGENT_SLOTS = 5
MAX_RPM = 10_000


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


def clean_rpm(raw: Any) -> int:
    """Số lần gọi mỗi phút hợp lệ; 0 = không giới hạn."""
    try:
        return max(0, min(MAX_RPM, int(raw or 0)))
    except (TypeError, ValueError, OverflowError):
        return 0


def normalize_slots(raw: Any) -> List[Dict[str, Any]]:
    """Luôn trả về đúng 5 ô Sub-Agent {key, model, rpm}, bỏ qua dữ liệu hỏng."""
    items = raw if isinstance(raw, list) else []
    out: List[Dict[str, Any]] = []
    for i in range(SUBAGENT_SLOTS):
        item = items[i] if i < len(items) and isinstance(items[i], dict) else {}
        ref = parse_key_ref(item.get("key"))
        out.append({
            "key": f"{ref[0]}:{ref[1]}" if ref else "",
            # Model gắn với nhà cung cấp của key, nên ô "Tự động" không giữ model
            "model": str(item.get("model") or "").strip()[:200] if ref else "",
            "rpm": clean_rpm(item.get("rpm")),
        })
    return out


def _ref_of(item: KeyRef) -> str:
    return f"{item[0]}:{item[1].get('id')}"


def _assign(config: Dict[str, Any]) -> Tuple[List[Tuple[int, KeyRef, Dict[str, Any]]], List[KeyRef]]:
    """Xếp key vào 5 ô. Trả về ([(số ô, key, cài đặt ô)], [key dự phòng]).

    Ô trỏ tới key đã tắt/xóa, trùng ô trước hoặc trùng key Điều phối được coi là "Tự động".
    """
    settings = config.get("settings", {}) or {}
    coord = parse_key_ref(settings.get("coordinator_key"))
    coord_ref = f"{coord[0]}:{coord[1]}" if coord else ""
    free = {_ref_of(x): x for x in _all_active_keys(config) if _ref_of(x) != coord_ref}
    slots = normalize_slots(settings.get("subagents"))
    chosen: Dict[int, KeyRef] = {}
    for i, slot in enumerate(slots):
        if slot["key"] in free:
            chosen[i] = free.pop(slot["key"])
    filled: List[Tuple[int, KeyRef, Dict[str, Any]]] = []
    for i, slot in enumerate(slots):
        if i in chosen:
            filled.append((i, chosen[i], slot))
        elif free:
            filled.append((i, free.pop(next(iter(free))), {**slot, "model": ""}))
    return filled, list(free.values())


def subagent_pool(config: Dict[str, Any]) -> List[KeyRef]:
    """Các key không phải Điều phối: key trong 5 ô Sub-Agent trước, rồi key dự phòng."""
    filled, reserves = _assign(config)
    return [item for _i, item, _s in filled] + reserves


def subagent_count(config: Dict[str, Any]) -> int:
    return len(_assign(config)[0])


def rpm_for(config: Dict[str, Any], provider: str, key_id: Any) -> int:
    """Giới hạn số lần gọi mỗi phút của 1 key; 0 = không giới hạn (hoặc Chế độ Key API đang tắt)."""
    if not is_enabled(config):
        return 0
    settings = config.get("settings", {}) or {}
    ref = f"{provider}:{key_id}"
    if parse_key_ref(settings.get("coordinator_key")) == (provider, str(key_id)):
        return clean_rpm(settings.get("coordinator_rpm"))
    filled, reserves = _assign(config)
    for _i, item, slot in filled:
        if _ref_of(item) == ref:
            return slot["rpm"]
    if any(_ref_of(item) == ref for item in reserves):
        return clean_rpm(settings.get("reserve_rpm"))
    return 0


def model_for(config: Dict[str, Any], provider: str, key_id: Any) -> str:
    """Model riêng đã chọn cho ô Sub-Agent đang giữ key này ("" = tự động)."""
    if not is_enabled(config):
        return ""
    for _i, item, slot in _assign(config)[0]:
        if _ref_of(item) == f"{provider}:{key_id}":
            return slot["model"]
    return ""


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

    Chế độ Key API: key Điều phối làm MỌI việc (trò chuyện, tìm kiếm, suy nghĩ, code, tạo ảnh,
    đọc ảnh/video, lập kế hoạch và chạy Agent). Key Sub-Agent CHỈ được gọi khi cần:
    - Agent chia việc thành nhánh song song: nhánh i chạy trên key Sub-Agent i (quay vòng nếu thiếu key).
      Khi key của nhánh hết lượt thì mượn key dự phòng trước, rồi mới tới key của nhánh khác.
    - Key đang dùng hết hạn mức/lỗi và "Tự xoay key" đang bật: chuyển sang key Sub-Agent rảnh.
    """
    if not is_enabled(config):
        return None
    coord = coordinator_key(config)
    pool = subagent_pool(config)
    if coord is None and not pool:
        return None

    slot = current_subagent_slot()
    if slot is None or not pool:
        # Việc của Điều phối (hoặc chỉ có 1 key: Điều phối kiêm luôn Sub-Agent)
        head = [coord] if coord else []
        if not head:
            return _usable_first(pool) if auto_rotate else pool[:1]
        return head + (_usable_first(pool) if auto_rotate else [])

    n = subagent_count(config)
    start = slot % n
    assigned = pool[start]
    rest = pool[n:] + pool[start + 1:n] + pool[:start]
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
    filled, reserves = _assign(config)

    def _info(item: KeyRef) -> Dict[str, Any]:
        provider, entry = item
        return {
            "ref": f"{provider}:{entry.get('id')}",
            "provider": provider,
            "label": entry.get("label") or entry.get("id"),
            "status": entry.get("status"),
            "rpm": rpm_for(config, provider, entry.get("id")),
        }

    return {
        "enabled": is_enabled(config),
        "coordinator": _info(coord) if coord else None,
        "subagents": [{**_info(x), "slot": i + 1, "model": slot["model"]} for i, x, slot in filled],
        "reserves": [_info(x) for x in reserves],
    }


def max_parallel_subtasks(config: Dict[str, Any], default: int = 4) -> int:
    """Khi bật phân vai, cho phép số nhánh song song bằng số key Sub-Agent (tối thiểu default, tối đa 5 ô)."""
    if not is_enabled(config):
        return default
    return max(default, subagent_count(config))
