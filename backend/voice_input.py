"""Giữ nút gửi để nói: đổi đoạn ghi âm thành chữ bằng key AI mà người dùng đã thêm.

Thử lần lượt Groq, OpenAI, Gemini, vì chỉ các hãng này nhận âm thanh. Đoạn ghi không được lưu lại.
"""
from __future__ import annotations

import base64
from typing import Any, Dict, Optional

import httpx

import gemini_quota
from llm_providers import (
    MultiProviderLLM, NoApiKeyError, ProviderAuthError, QuotaLimitError, TransientServerError, _raise_for_provider_error,
    gemini_generation_config,
)

SOURCES = ("groq", "openai", "gemini")
# OpenAI ngừng whisper-1 và gpt-4o-transcribe vào 26/02/2027; model mới nhận `languages[]` thay cho `language`.
SPEECH_APIS = {
    "groq": ("https://api.groq.com/openai/v1", {"model": "whisper-large-v3-turbo", "language": "vi"}),
    "openai": ("https://api.openai.com/v1", {"model": "gpt-transcribe", "languages[]": "vi"}),
}
MAX_BYTES = 8 * 1024 * 1024  # khoảng 4 phút WAV 16 kHz
TIMEOUT = httpx.Timeout(45.0, connect=10.0)
GEMINI_PROMPT = "Chép lại đúng lời nói trong đoạn ghi âm, giữ nguyên ngôn ngữ người nói. Chỉ trả về lời đã nói. Không nghe thấy lời nào thì trả về chuỗi rỗng."


async def _speech_api(client: httpx.AsyncClient, provider: str, key: str, wav: bytes) -> str:
    base, fields = SPEECH_APIS[provider]
    resp = await client.post(
        f"{base}/audio/transcriptions",
        headers={"Authorization": f"Bearer {key}"},
        data={**fields, "response_format": "json"},
        files={"file": ("giong-noi.wav", wav, "audio/wav")},
    )
    if resp.status_code != 200:
        _raise_for_provider_error(provider, fields["model"], resp.status_code, resp.text)
    return str(resp.json().get("text") or "").strip()


async def _gemini(client: httpx.AsyncClient, key: str, wav: bytes, model: str) -> str:
    resp = await client.post(
        f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
        headers={"x-goog-api-key": key},
        json={
            "contents": [{"role": "user", "parts": [
                {"text": GEMINI_PROMPT}, {"inlineData": {"mimeType": "audio/wav", "data": base64.b64encode(wav).decode()}},
            ]}],
            "generationConfig": gemini_generation_config(model, 2000),
        },
    )
    if resp.status_code != 200:
        _raise_for_provider_error("gemini", model, resp.status_code, resp.text)
    parts = ((resp.json().get("candidates") or [{}])[0].get("content") or {}).get("parts") or []
    return "".join(str(p.get("text") or "") for p in parts if not p.get("thought")).strip()


async def _gemini_any(llm: MultiProviderLLM, client: httpx.AsyncClient, entry: Dict[str, Any], wav: bytes) -> str:
    """Model này hết lượt thì nghe bằng model khác của cùng key."""
    key_id = entry["id"]
    models = [m for m, _stage in llm.gemini_models(entry, gemini_quota.STEP, media=True)]
    models = [m for m in models if not llm.gemini.blocked_for(key_id, m)] or models[:1]
    last: Exception = NoApiKeyError("Key Gemini chưa có model nào nghe được giọng nói.")
    for model in models:
        llm.gemini.note(key_id, model, 0)
        try:
            text = await _gemini(client, entry["key"], wav, model)
        except QuotaLimitError as exc:
            llm.gemini.hit_limit(key_id, model, str(exc))
            last = exc
        except TransientServerError as exc:
            llm.gemini.block(key_id, model, gemini_quota.BUSY_SEC)
            last = exc
        else:
            llm.gemini.succeeded(key_id, model)
            return text
    raise last


async def transcribe(llm: MultiProviderLLM, wav: bytes, client: Optional[httpx.AsyncClient] = None) -> Dict[str, Any]:
    """{"text", "provider"}. Key này lỗi thì thử key kế tiếp; hết key thì báo lỗi cuối cùng."""
    last: Exception = NoApiKeyError("Chưa có key Groq, OpenAI hoặc Gemini nào đang bật.")
    async with client or httpx.AsyncClient(timeout=TIMEOUT) as http:
        for provider in SOURCES:
            for entry in llm.store.get_active_keys(provider):
                llm.note_request(provider, entry["id"])
                try:
                    if provider == "gemini":
                        text = await _gemini_any(llm, http, entry, wav)
                    else:
                        text = await _speech_api(http, provider, entry["key"], wav)
                    return {"text": text, "provider": provider}
                except httpx.TransportError:
                    raise  # mất mạng thì key nào cũng vậy
                except Exception as exc:
                    # Key hỏng không che mất lý do đáng nói hơn, ví dụ hết lượt.
                    if isinstance(last, NoApiKeyError) or not isinstance(exc, ProviderAuthError):
                        last = exc
    raise last
