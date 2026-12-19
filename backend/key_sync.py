"""Đồng bộ API key giữa PC và điện thoại qua cầu nối LAN (mobile_bridge).

Quy tắc (Quýt, 19/12): bên nào bấm đồng bộ thì LẤY key của bên kia, chỉ thêm
key chưa có; key trùng bỏ qua; key đã có giữ nguyên (không sửa, không xóa).

Gói tin:
  key_sync_request {from}                      -> nhờ bên kia gửi key của nó
  key_sync {source, keys:[{provider,key,label}]} hoặc {source, refused, message}
"""
from __future__ import annotations

import re
from typing import Any, Dict, List

MAX_KEYS = 200
MAX_KEY_LEN = 512
_PREFIX = re.compile(r"^(?i:bearer\s+|[A-Z_]*API_KEY\s*=\s*|x-api-key:\s*)")


def clean_key(raw: Any) -> str:
    """Làm sạch key giống EncryptedKeyStore.clean bên Android để so trùng chính xác."""
    t = str(raw or "").strip()
    t = _PREFIX.sub("", t).strip().strip("\"'`“”")
    return "".join(ch for ch in t if 0x21 <= ord(ch) <= 0x7E)


def export_keys(store) -> List[Dict[str, str]]:
    """Mọi key đang lưu trên PC (kể cả key đang tắt), dạng gửi được qua LAN."""
    out: List[Dict[str, str]] = []
    for prov, pdata in (store.config.get("providers") or {}).items():
        for item in (pdata or {}).get("keys") or []:
            k = clean_key(item.get("key"))
            if k:
                out.append({"provider": str(prov), "key": k, "label": str(item.get("label") or "")})
    return out[:MAX_KEYS]


def import_keys(store, keys: Any, device_name: str = "điện thoại") -> Dict[str, Any]:
    """Thêm key nhận từ điện thoại. Chỉ thêm key chưa có; trùng thì bỏ qua."""
    providers = store.config.get("providers") or {}
    existing = {
        (prov, clean_key(item.get("key")))
        for prov, pdata in providers.items()
        for item in (pdata or {}).get("keys") or []
    }
    added: List[Dict[str, str]] = []
    skipped = 0
    unsupported: List[str] = []
    for raw in (keys if isinstance(keys, list) else [])[:MAX_KEYS]:
        if not isinstance(raw, dict):
            continue
        prov = str(raw.get("provider") or "").strip().lower()
        k = clean_key(raw.get("key"))
        if not prov or not k or len(k) > MAX_KEY_LEN:
            continue
        if prov not in providers:
            if prov not in unsupported:
                unsupported.append(prov)
            continue
        if (prov, k) in existing:
            skipped += 1
            continue
        label = str(raw.get("label") or "").strip() or f"Từ {device_name}"
        store.add_api_key(prov, label[:60], k)
        existing.add((prov, k))
        added.append({"provider": prov, "label": label[:60]})
    return {"ok": True, "added": len(added), "skipped": skipped, "unsupported": unsupported, "added_keys": added}
