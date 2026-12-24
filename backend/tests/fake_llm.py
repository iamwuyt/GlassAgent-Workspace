"""LLM giả lập cho bộ tự kiểm thử: thay hàm gọi API thật, không cần mạng hay API key.

- Ghi lại mọi lượt gọi (nhà cung cấp, key, model, system prompt) vào CALLS.
- Prompt Điều phối → trả JSON mode "direct".
- Key có giá trị trong QUOTA_KEYS → báo hết hạn mức (để thử tự xoay key).
- Prompt có "#het-luot" → Groq báo hết hạn mức; "#sai-key" → chỉ GOOD_KEY dùng được; key "sai" luôn hỏng.
- Prompt có "#buoc" → Agent làm hai thao tác thật (chờ, rồi quét thư mục phải xin duyệt) rồi báo xong.
- Prompt có "#khoa-do" → Agent định gõ số thẻ, bị Tầng Đỏ giữ lại, người dùng làm xong thì báo xong.
- Prompt có "#trang-mau" → Agent mở trang mẫu, gõ từ khóa rồi bấm lọc, để thử lưu thành Kĩ Năng.
- Prompt có "#cham" → trả lời sau 4 giây (để thử nhiều phiên cùng chạy).
"""
from __future__ import annotations

import asyncio
import json
from typing import Any, Dict, List, Optional, Set

import llm_providers
import model_quota
from llm_providers import ProviderAuthError, QuotaLimitError

CALLS: List[Dict[str, Any]] = []
QUOTA_KEYS: Set[str] = set()
GOOD_KEY = "gsk_e2e_moi"


def _reply(provider: str, api_key: str, model: str, system_prompt: str, user_prompt: str) -> str:
    CALLS.append({
        "provider": provider,
        "key": api_key,
        "model": model,
        "system": system_prompt,
        "user": user_prompt,
        "effort": llm_providers.current_effort(),
    })
    if api_key in QUOTA_KEYS:
        raise QuotaLimitError(provider, "429 quota exceeded per day (giả lập)")
    if "#het-luot" in (user_prompt or "") and provider == "groq":
        raise QuotaLimitError(provider, '{"error": {"message": "Rate limit reached: requests per day. Please try again in 2h14m8s."}}')
    if api_key == "sai" or ("#sai-key" in (user_prompt or "") and api_key != GOOD_KEY):
        raise ProviderAuthError(f'{provider} key không hợp lệ (401): {{"error": {{"code": "invalid_api_key"}}}}')
    if "#buoc" in (user_prompt or ""):
        if "Agent Điều phối (Coordinator)" in (system_prompt or ""):
            return json.dumps({"mode": "browser_cdp", "plan": ["Chờ", "Quét thư mục"]})
        if "Bước 2" in user_prompt:
            return json.dumps({"done": True, "final_answer": "[giả lập] Đã quét xong thư mục và ghi lại đủ các bước."}, ensure_ascii=False)
        action = {"type": "list_dir", "path": "."} if "Bước 1" in user_prompt else {"type": "wait", "seconds": 0}
        return json.dumps({"thought": "Làm bước kế tiếp", "done": False, "action": action}, ensure_ascii=False)
    if "#trang-mau" in (user_prompt or ""):
        if "Agent Điều phối (Coordinator)" in (system_prompt or ""):
            return json.dumps({"mode": "browser_cdp", "plan": ["Tìm", "Lọc giá"]})
        done = next((n for n in (3, 2, 1) if f"Bước {n}" in user_prompt), 0)
        action = [{"type": "cdp_goto", "url": "https://shop.vn/"}, {"type": "cdp_type", "element_id": 1, "text": "tai nghe"}, {"type": "cdp_click", "element_id": 2}, None][done]
        return json.dumps({"thought": "", "action": action} if action else {"done": True, "final_answer": "[giả lập] Đã lọc xong giá tai nghe trên shop."}, ensure_ascii=False)
    if "#khoa-do" in (user_prompt or ""):
        if "Agent Điều phối (Coordinator)" in (system_prompt or ""):
            return json.dumps({"mode": "browser_cdp", "plan": ["Nhập thẻ"]})
        if "Người dùng đã tự làm" in user_prompt:
            return json.dumps({"done": True, "final_answer": "[giả lập] Bạn đã nhập thẻ, mình làm nốt phần còn lại rồi."}, ensure_ascii=False)
        return json.dumps({"thought": "Nhập số thẻ", "done": False, "action": {"type": "type_text", "text": "4111 1111 1111 1111"}}, ensure_ascii=False)
    if "Agent Điều phối (Coordinator)" in (system_prompt or ""):
        return json.dumps({
            "mode": "direct",
            "direct_reply": f"[giả lập] Điều phối trả lời: {user_prompt.splitlines()[0][:80]}",
            "plan": [],
        }, ensure_ascii=False)
    tail = " ".join((user_prompt or "").split())[-200:]
    return f"[giả lập {provider}] Trả lời cho: {tail}"


async def _wait(user_prompt: str) -> None:
    if "#cham" in (user_prompt or ""):
        await asyncio.sleep(4)


async def fake_call_single_key(provider: str, api_key: str, model: str, system_prompt: str, user_prompt: str, **_kw: Any) -> str:
    await _wait(user_prompt)
    return _reply(provider, api_key, model, system_prompt, user_prompt)


async def fake_stream_single_key(provider: str, api_key: str, model: str, system_prompt: str, user_prompt: str,
                                 on_delta: Optional[Any] = None, **_kw: Any) -> str:
    await _wait(user_prompt)
    text = _reply(provider, api_key, model, system_prompt, user_prompt)
    if on_delta is not None:
        for i in range(0, len(text), 12):
            await on_delta(text[i:i + 12])
    return text


async def fake_fetch_models(provider: str, _api_key: str) -> Any:
    table = [m.id for m in model_quota.models_of(provider)]
    return table or [llm_providers.DEFAULT_FALLBACK_MODELS[provider]["chat"]], []


async def fake_transcribe(_llm: Any, wav: bytes, _client: Any = None) -> Dict[str, Any]:
    assert wav[8:12] == b"WAVE" and len(wav) > 16000  # hơn nửa giây ghi âm
    return {"text": "Mở lịch hôm nay", "provider": "groq"}


# Hàm gọi API thật, cho bài kiểm thử nào tự giả lập ở tầng HTTP.
REAL = {name: getattr(llm_providers, name) for name in ("fetch_provider_models_detailed", "_call_single_key", "_stream_single_key")}


def install() -> None:
    llm_providers.fetch_provider_models_detailed = fake_fetch_models
    llm_providers._call_single_key = fake_call_single_key
    llm_providers._stream_single_key = fake_stream_single_key


def reset() -> None:
    CALLS.clear()
    QUOTA_KEYS.clear()


def key_entry(key_id: str, status: str = "ok") -> Dict[str, Any]:
    return {"id": key_id, "label": key_id, "key": "K" + key_id, "enabled": True, "status": status}
