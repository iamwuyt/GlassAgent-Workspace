"""Biến lỗi của nhà cung cấp AI thành lời dễ hiểu cho người dùng: chuyện gì xảy ra, khi nào dùng lại được, còn nguồn nào.

Giao diện không bao giờ nhận nội dung lỗi thô (JSON); nội dung đó chỉ nằm ở `last_error` của từng key.
"""
from __future__ import annotations

import time
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Dict, Optional

import httpx

from llm_providers import (
    FALLBACK_PROVIDER_ORDER,
    NoApiKeyError,
    ProviderAuthError,
    QuotaLimitError,
    TransientServerError,
    _extract_retry_after_sec,
)

LABELS = {
    "gemini": "Gemini", "groq": "Groq", "openrouter": "OpenRouter", "mistral": "Mistral", "deepseek": "DeepSeek",
    "cloudflare": "Cloudflare", "openai": "OpenAI", "anthropic": "Claude", "pollinations": "Pollinations", "aihorde": "AI Horde",
}
# Mất mạng thì tự thử lại sau từng này giây; hết danh sách thì chờ người dùng bấm.
NETWORK_RETRY_SEC = (5, 10, 20, 30, 60, 60, 60)


PickModel = Callable[[str, str], str]


def label_of(provider: str) -> str:
    return LABELS.get(provider, provider.upper() if provider else "Nguồn AI")


def _pacific_offset(utc: datetime) -> timedelta:
    """Giờ mùa hè của Mỹ: từ Chủ nhật thứ hai của tháng 3 tới Chủ nhật đầu tháng 11, đổi lúc 2 giờ sáng.

    Tự tính vì Windows không có sẵn dữ liệu múi giờ cho zoneinfo.
    """
    march = datetime(utc.year, 3, 8, 10, tzinfo=timezone.utc)
    november = datetime(utc.year, 11, 1, 9, tzinfo=timezone.utc)
    start = march + timedelta(days=(6 - march.weekday()) % 7)
    end = november + timedelta(days=(6 - november.weekday()) % 7)
    return timedelta(hours=-7 if start <= utc < end else -8)


def _next_pacific_midnight(now: float) -> float:
    utc = datetime.fromtimestamp(now, timezone.utc)
    local = utc + _pacific_offset(utc)
    midnight = (local + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
    # Đổi giờ diễn ra lúc 2 giờ sáng, nên lúc nửa đêm phải tính lại độ lệch.
    return (midnight - _pacific_offset(midnight - _pacific_offset(utc))).timestamp()


def _retry_at(provider: str, text: str, now: float) -> Optional[float]:
    low = text.lower().replace("_", "").replace(" ", "")
    # Gemini làm mới hạn mức ngày lúc 0 giờ theo giờ Thái Bình Dương. Hãng khác không công bố giờ cố định.
    if "perday" in low and provider == "gemini":
        return _next_pacific_midnight(now)
    wait = _extract_retry_after_sec(text, 0.0)
    return now + wait if wait > 0 else None


def _backup(config: Dict[str, Any], failed: str, pick_model: Optional[PickModel]) -> Optional[Dict[str, str]]:
    """Nguồn khác còn key dùng được. Khi tự đổi nguồn đang bật thì các nguồn này đã được thử hết rồi."""
    if (config.get("settings") or {}).get("auto_rotate_until_done", True):
        return None
    for provider in FALLBACK_PROVIDER_ORDER:
        if provider == failed:
            continue
        keys = ((config.get("providers") or {}).get(provider) or {}).get("keys") or []
        if any(k.get("enabled") and k.get("key") and k.get("status") not in ("quota_exceeded", "invalid") for k in keys):
            model = pick_model(provider, "chat") if pick_model else ""
            return {"provider": provider, "label": label_of(provider), "model": model or ""}
    return None


def describe(
    exc: BaseException,
    config: Dict[str, Any],
    pick_model: Optional[PickModel] = None,
    now: Optional[float] = None,
) -> Optional[Dict[str, Any]]:
    """Thông tin để hiện thẻ báo lỗi; None nếu lỗi không phải từ nguồn AI."""
    now = time.time() if now is None else now
    provider = str(getattr(exc, "provider", "") or "")
    label = label_of(provider)
    text = str(exc)
    retry_at: Optional[float] = None
    if isinstance(exc, QuotaLimitError):
        kind, code = "quota", "HTTP 402" if "402" in text[:80] else "HTTP 429"
        retry_at = _retry_at(provider, text, now)
        title = f"{label} đã hết lượt dùng"
        rotated = (config.get("settings") or {}).get("auto_rotate_until_done", True)
        body = ("Lumi đã thử hết các key đang bật và giữ nguyên cuộc trò chuyện. Bạn thêm một key mới là chạy tiếp được."
                if rotated else "Lumi đã giữ nguyên cuộc trò chuyện. Bạn có thể đổi sang nguồn khác hoặc thêm một key mới.")
    elif isinstance(exc, ProviderAuthError):
        kind, code = "auth", "HTTP 401"
        title = f"Key {label} không dùng được"
        body = "Key có thể đã hết hạn, bị thu hồi hoặc dán thiếu ký tự. Dán key mới vào ô bên dưới rồi kiểm tra."
    elif isinstance(exc, NoApiKeyError):
        kind, code = "no_key", ""
        title = "Chưa có key AI nào đang bật"
        body = "Dán một key vào ô bên dưới để bắt đầu. Groq và Gemini có gói miễn phí."
    elif isinstance(exc, httpx.TransportError):
        kind, code = "network", "Quá thời gian chờ" if isinstance(exc, httpx.TimeoutException) else "Không có kết nối"
        title = "Mất kết nối tới máy chủ AI"
        body = "Lumi giữ nguyên việc đang làm và tự thử lại. Bạn nên kiểm tra Wi-Fi hoặc mạng dây."
    elif isinstance(exc, TransientServerError):
        kind, code = "busy", "HTTP 503"
        title = f"{label} đang quá tải"
        body = "Máy chủ của hãng đang bận, thường chỉ vài phút là hết. Tin nhắn của bạn vẫn còn trong ô nhập."
    elif provider:
        kind, code = "other", ""
        title = f"{label} không trả lời được yêu cầu này"
        body = "Bạn thử gửi lại hoặc chọn model khác trong Cài đặt. Tin nhắn của bạn vẫn còn trong ô nhập."
    else:
        return None
    return {
        "kind": kind,
        "provider": provider,
        "label": label,
        "code": code,
        "title": title,
        "body": body,
        "retry_at": int(retry_at * 1000) if retry_at else None,
        "auto_retry_at": None,
        "backup": _backup(config, provider, pick_model) if kind != "network" else None,
    }
