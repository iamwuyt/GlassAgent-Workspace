from __future__ import annotations

import asyncio
import contextvars
import base64
import random
import re
import uuid
from urllib.parse import quote
import json
import time
from typing import Any, Awaitable, Callable, Collection, Dict, List, Optional, Tuple

import httpx

from config_store import ConfigStore
import context_packer
import key_roles
import model_quota
import rate_limiter

ANTHROPIC_FALLBACK_MODELS = [
    "claude-sonnet-5-6",
    "claude-haiku-5-5",
    "claude-opus-5-6",
]

_THINK_BLOCK_RE = re.compile(r"<think(?:ing)?>[\s\S]*?</think(?:ing)?>\s*", re.I)


def strip_reasoning(text: Optional[str]) -> str:
    """Remove <think>...</think> reasoning blocks that some models (Qwen3, DeepSeek-R1...) put in the answer."""
    if not text:
        return ""
    cleaned = _THINK_BLOCK_RE.sub("", text)
    # unterminated <think> (answer cut by max_tokens) -> drop everything after it
    low = cleaned.lower()
    pos = low.find("<think>")
    if pos != -1:
        cleaned = cleaned[:pos]
    return cleaned.strip()


class _ThinkStreamFilter:
    """Hide <think>...</think> blocks from live streamed deltas (tags may be split across chunks)."""

    def __init__(self) -> None:
        self.buf = ""
        self.inside = False

    def feed(self, delta: str) -> str:
        self.buf += delta
        out = []
        while self.buf:
            if self.inside:
                end = self.buf.lower().find("</think>")
                if end == -1:
                    # keep a tail in case the closing tag is split
                    self.buf = self.buf[-8:]
                    return "".join(out)
                self.buf = self.buf[end + len("</think>"):].lstrip("\n")
                self.inside = False
                continue
            start = self.buf.lower().find("<think>")
            if start == -1:
                # hold back a possible partial "<think" at the end
                hold = 0
                for i in range(1, 7):
                    if "<think>".startswith(self.buf[-i:].lower()):
                        hold = i
                if hold:
                    out.append(self.buf[:-hold])
                    self.buf = self.buf[-hold:]
                else:
                    out.append(self.buf)
                    self.buf = ""
                return "".join(out)
            out.append(self.buf[:start])
            self.buf = self.buf[start + len("<think>"):]
            self.inside = True
        return "".join(out)

    def flush(self) -> str:
        if self.inside:
            self.buf = ""
            return ""
        rest, self.buf = self.buf, ""
        return rest


# --- Mức suy nghĩ của AI (Cài đặt, Model, Cách trả lời): Nhanh = low, Xem kĩ = medium, Cẩn trọng = high ---
PROFILE_TO_EFFORT = {"fast": "low", "thorough": "medium", "careful": "high"}
_effort_var: contextvars.ContextVar[str] = contextvars.ContextVar("glass_ai_effort", default="medium")

AI_PROFILE_INSTRUCTIONS = {
    "low": "\n\n[CHẾ ĐỘ AI: NHANH] Trả lời ngắn gọn, súc tích, đi thẳng vào kết quả chính; tối ưu tốc độ xử lý, tránh giải thích dài dòng.",
    "medium": "\n\n[CHẾ ĐỘ AI: XEM KĨ] Đọc kỹ toàn bộ ngữ cảnh và chi tiết; phân tích rõ ràng, đầy đủ và kiểm tra logic trước khi kết luận.",
    "high": "\n\n[CHẾ ĐỘ AI: CẨN TRỌNG] Kiểm tra chéo kỹ từng số liệu, mã nguồn và thao tác; không suy đoán khi thiếu dữ liệu; luôn xác minh kết quả và nêu rõ rủi ro trước khi hành động.",
}


def effort_from_profile(profile: Any) -> str:
    return PROFILE_TO_EFFORT.get(str(profile or "thorough"), "medium")


def current_effort() -> str:
    return _effort_var.get()


def ai_profile_instruction(effort: Optional[str] = None) -> str:
    return AI_PROFILE_INSTRUCTIONS.get(effort or current_effort(), AI_PROFILE_INSTRUCTIONS["medium"])


def _supports_reasoning_effort(provider: str, model: str) -> bool:
    m = (model or "").lower()
    if provider == "openai":
        return _is_openai_reasoning_model(provider, model)
    if provider == "groq":
        return "gpt-oss" in m
    if provider == "openrouter":
        return any(t in m for t in ("gpt-oss", "/o1", "/o3", "/o4", "gpt-5", "-r1", "thinking", "grok-3-mini", "grok-4"))
    return False


def _is_openai_reasoning_model(provider: str, model: str) -> bool:
    """o1/o3/o4 and gpt-5 family reject `max_tokens` and custom temperature on OpenAI."""
    if provider != "openai":
        return False
    m = (model or "").lower()
    return bool(re.match(r"^(o\d|gpt-5)", m))


def _openai_compat_params(provider: str, model: str, max_tokens: int, temperature: float = 0.2) -> Dict[str, Any]:
    effort = current_effort()
    if _is_openai_reasoning_model(provider, model):
        # reasoning models spend hidden tokens before answering -> give them head-room
        mult = {"low": 2, "medium": 4, "high": 6}.get(effort, 4)
        return {"max_completion_tokens": max(max_tokens * mult, 2048), "reasoning_effort": effort}
    params: Dict[str, Any] = {"temperature": temperature, "max_tokens": max_tokens}
    if provider == "deepseek":
        # DeepSeek bật suy nghĩ sẵn; chỉ để bật khi chọn Cẩn trọng hoặc dùng bản Pro, còn lại tắt cho nhanh và rẻ.
        deep = effort == "high" or "pro" in (model or "").lower()
        params["thinking"] = {"type": "enabled" if deep else "disabled"}
        if deep:
            params["max_tokens"] = max_tokens + 8192
    if _supports_reasoning_effort(provider, model):
        params["max_tokens"] = max_tokens + {"low": 512, "medium": 2048, "high": 6144}.get(effort, 2048)
        if provider == "openrouter":
            params["reasoning"] = {"effort": effort}
        else:
            params["reasoning_effort"] = effort
    return params


def _anthropic_params(model: str, max_tokens: int) -> Dict[str, Any]:
    """Không gửi temperature: Claude từ 4.7 trở lên báo lỗi 400. Claude 5 luôn suy nghĩ nên cần chừa thêm token."""
    effort = current_effort()
    generation = re.match(r"claude-[a-z]+-(\d+)", (model or "").lower())
    if generation and 5 <= int(generation.group(1)) < 100:
        return {
            "max_tokens": max_tokens + {"low": 2048, "medium": 4096, "high": 8192}.get(effort, 4096),
            "output_config": {"effort": effort},
        }
    return {"max_tokens": int(max_tokens * (1.5 if effort == "high" else 1))}


def gemini_generation_config(model: str, max_tokens: int, temperature: float = 0.2) -> Dict[str, Any]:
    """Build a generationConfig that keeps Gemini 2.5+ 'thinking' from eating the whole output budget.

    Gemini 2.5 counts internal thoughts inside maxOutputTokens; with small limits the answer comes
    back empty (finishReason=MAX_TOKENS).  Flash/Flash-Lite can switch thinking off, Pro needs >=128.
    Newer/unknown models just get extra head-room.
    """
    m = (model or "").lower()
    effort = current_effort()
    cfg: Dict[str, Any] = {"temperature": temperature, "maxOutputTokens": max_tokens}
    if m.startswith("gemma"):
        # Gemma tự suy nghĩ 5 đến 14 giây nếu không tắt; chỉ nhận "minimal" hoặc "high". Gemma chỉ làm việc nhẹ nên luôn tắt.
        cfg["thinkingConfig"] = {"thinkingLevel": "minimal"}
        return cfg
    if "image" in m or m.startswith(("gemini-1.", "gemini-2.0")):
        return cfg
    if "2.5" in m:
        if "pro" in m:
            budget = {"low": 128, "medium": 2048, "high": 8192}.get(effort, 2048)
        else:
            budget = {"low": 0, "medium": 1024, "high": 8192}.get(effort, 1024)
        cfg["thinkingConfig"] = {"thinkingBudget": budget}
        cfg["maxOutputTokens"] = max_tokens + budget
        return cfg
    if m.startswith("gemini-"):
        # gemini-3.x+ / *-latest: dùng thinkingLevel; medium = mặc định của model nên không gửi (Helium mặc định là high)
        if effort in ("low", "high") or "helium" in m:
            cfg["thinkingConfig"] = {"thinkingLevel": effort}
        cfg["maxOutputTokens"] = max_tokens + {"low": 2048, "medium": 4096, "high": 8192}.get(effort, 4096)
    return cfg


# Xin thêm 1 lượt gọi trên key đang dùng, khi một lần thử phải gửi lại yêu cầu (tính vào giới hạn mỗi phút).
_extra_request_gate: contextvars.ContextVar[Optional[Callable[[], Awaitable[None]]]] = contextvars.ContextVar(
    "glass_extra_request_gate", default=None
)


async def _before_extra_request() -> None:
    gate = _extra_request_gate.get()
    if gate is not None:
        await gate()


def _drop_reasoning_if_rejected(payload: Dict[str, Any], status_code: int, body_text: str) -> bool:
    """Model không nhận tham số mức suy nghĩ (HTTP 400) → bỏ reasoning_effort/reasoning để gửi lại 1 lần."""
    if status_code != 400 or "reasoning" not in (body_text or "").lower():
        return False
    dropped = payload.pop("reasoning_effort", None) is not None
    dropped = (payload.pop("reasoning", None) is not None) or dropped
    return dropped


def _drop_json_mode(payload: Dict[str, Any]) -> bool:
    gen = payload.get("generationConfig") or {}
    return payload.pop("response_format", None) is not None or gen.pop("responseMimeType", None) is not None


def _drop_json_mode_if_rejected(payload: Dict[str, Any], status_code: int, body_text: str) -> bool:
    """Model không có chế độ JSON, hoặc Groq báo json_validate_failed → bỏ chế độ này để gửi lại 1 lần."""
    low = (body_text or "").lower()
    if status_code not in (400, 422) or not any(k in low for k in ("json", "response_format", "mime")):
        return False
    return _drop_json_mode(payload)


def _fit_small_window(provider: str, payload: Dict[str, Any], *texts: Optional[str], image: bool = False) -> None:
    """Groq miễn phí từ chối lượt gọi có câu hỏi cộng max_tokens quá 8.000, nên chừa đúng phần còn lại."""
    if provider != "groq" or "max_tokens" not in payload:
        return
    used = sum(context_packer.estimate_tokens(t or "") for t in texts) + (context_packer.IMAGE_TOKENS if image else 0)
    room = context_packer.TOTAL_TOKENS - used
    if room >= 1000:  # chật hơn nữa thì gói miễn phí đằng nào cũng từ chối, để nguyên cho gói trả tiền
        payload["max_tokens"] = min(payload["max_tokens"], room)


def _drop_gemini_thinking_if_rejected(payload: Dict[str, Any], status_code: int, body_text: str) -> bool:
    """Model không nhận mức suy nghĩ đã chọn (HTTP 400) → bỏ thinkingConfig để gửi lại 1 lần."""
    gen = payload.get("generationConfig") or {}
    if status_code == 400 and "thinkingConfig" in gen and "think" in (body_text or "").lower():
        gen.pop("thinkingConfig", None)
        return True
    return False


def _gemini_auth_error(status_code: int, body_text: str) -> bool:
    if status_code in (401, 403):
        return True
    low = (body_text or "").lower()
    return status_code == 400 and ("api_key_invalid" in low or "api key not valid" in low or "api key expired" in low)


def _raise_for_provider_error(provider: str, model: str, status_code: int, body: str) -> None:
    """Map an HTTP error from any provider to the exception classes the rotator understands."""
    label = "Gemini" if provider == "gemini" else ("Anthropic" if provider == "anthropic" else provider)
    if provider == "gemini" and _gemini_auth_error(status_code, body):
        raise ProviderAuthError(f"{label} key không hợp lệ ({status_code}): {body[:220]}", status_code)
    if _is_quota_error(status_code, body):
        detail = f"{model_quota.digest(body)} {body}".strip() if provider == "gemini" else body
        raise QuotaLimitError(provider, f"{label} hết hạn mức/rate limit: {detail[:900]}")
    if status_code in (401, 403):
        raise ProviderAuthError(f"{label} key không hợp lệ ({status_code}): {body[:220]}", status_code)
    if status_code == 400 and "tool_use_failed" in body:
        raise ProviderQuirkError(f"{provider}/{model} gọi nhầm native tool: {body[:180]}")
    if _is_transient_error(status_code, body):
        raise TransientServerError(f"{label} tạm quá tải ({status_code}): {body[:200]}")
    raise RuntimeError(f"{label} HTTP {status_code}: {body[:260]}")


class NoApiKeyError(Exception):
    """Raised when no enabled API key is configured (should not pause for quota)."""


class QuotaLimitError(Exception):
    """Raised when an API provider returns 429 / 402 / quota exhausted."""

    def __init__(self, provider: str, message: str, key_id: Optional[str] = None) -> None:
        super().__init__(message)
        self.provider = provider
        self.key_id = key_id


class ProviderAuthError(Exception):
    """Raised when an API key is invalid or unauthorized."""

    def __init__(self, message: str, status_code: int = 401) -> None:
        super().__init__(message)
        self.status_code = status_code


class ProviderQuirkError(Exception):
    """Raised when a model emits a native tool call when tool_choice is none."""


class TransientServerError(Exception):
    """Raised when a provider returns 500/502/503/504 or temporary high-demand overload."""


_NON_TEXT_MODEL_TOKENS = ("image", "imagen", "flux", "sdxl", "diffusion", "dall-e", "tts", "audio", "embed", "whisper", "veo")
_MULTIMODAL_PROVIDERS = ("gemini", "openai", "anthropic")


def tested_model_usable(provider: str, model: str, role: str) -> bool:
    """A model saved by 'Kiểm tra kết nối' may only stand in for a role it can actually serve."""
    m = (model or "").lower().strip()
    if not m or role == "image_gen":
        return False
    if any(tok in m for tok in _NON_TEXT_MODEL_TOKENS):
        return False
    if role == "vision" and provider not in _MULTIMODAL_PROVIDERS:
        return False
    return True


def _is_model_gone(status_code: int, low: str) -> bool:
    """Groq và OpenRouter báo model đã gỡ bằng mã 400."""
    return status_code == 400 and any(k in low for k in ("not a valid model", "decommissioned", "model_not_found"))


def _is_transient_error(status_code: int, body_text: str) -> bool:
    _low404 = (body_text or "").lower()
    if status_code == 404 and any(k in _low404 for k in ("no longer available", "not found", "deprecated", "does not exist", "no endpoints")):
        return True
    if _is_model_gone(status_code, _low404):
        return True
    if status_code in (500, 502, 503, 504, 529):
        return True
    lower = (body_text or "").lower()
    markers = (
        "unavailable",
        "high demand",
        "overloaded",
        "temporarily unavailable",
        "service unavailable",
        "bad gateway",
        "gateway timeout",
        "try again later",
    )
    return any(m in lower for m in markers)


def _parse_cloudflare_key(raw_key: str) -> Tuple[str, str]:
    cleaned = raw_key.strip()
    for sep in (":", "|", "/"):
        if sep in cleaned:
            acc, tok = cleaned.split(sep, 1)
            acc, tok = acc.strip(), tok.strip()
            if acc and tok:
                return acc, tok
    raise ProviderAuthError(
        "Cloudflare Workers AI cần nhập dạng ACCOUNT_ID:API_TOKEN (ví dụ: 1234abcd...:cfut_...)."
    )


def _is_quota_error(status_code: int, body_text: str) -> bool:
    lower = body_text.lower()
    if status_code in (429, 402):
        return True
    quota_markers = (
        "resource_exhausted",
        "quota",
        "rate limit",
        "rate_limit",
        "too many requests",
        "insufficient_quota",
        "credit balance is too low",
        "billing",
    )
    return any(m in lower for m in quota_markers)


def is_free_model(provider: str, model_id: str, pricing: Optional[Dict[str, Any]] = None) -> bool:
    """Identify whether a model is available on a free tier / $0 pricing."""
    m = (model_id or "").lower()
    if provider == "openrouter":
        if ":free" in m or m.endswith("/free"):
            return True
        if isinstance(pricing, dict):
            try:
                p_in = float(pricing.get("prompt", "1") or 1)
                p_out = float(pricing.get("completion", "1") or 1)
                if p_in == 0.0 and p_out == 0.0:
                    return True
            except Exception:
                pass
        return False
    if provider == "groq":
        return True
    if provider == "cloudflare":
        return True
    if provider == "gemini":
        if any(k in m for k in ("gemma", "flash", "helium", "hydrogen", "gemini-2.5-pro-exp", "gemini-2.0-pro-exp")):
            return True
        return False
    if provider == "mistral":
        if any(k in m for k in ("mistral-small", "open-mistral", "ministral", "codestral", "pixtral-12b")):
            return True
        return False
    return False


async def fetch_provider_models_detailed(provider: str, api_key: str) -> Tuple[List[str], List[str]]:
    """Fetch live usable chat/vision model list and free_models list directly from provider API."""
    timeout = httpx.Timeout(20.0)
    async with httpx.AsyncClient(timeout=timeout) as client:
        if provider == "gemini":
            url = f"https://generativelanguage.googleapis.com/v1beta/models?key={api_key}&pageSize=100"
            resp = await client.get(url)
            if resp.status_code != 200:
                _raise_for_provider_error("gemini", "models", resp.status_code, resp.text)
            data = resp.json()
            models: List[str] = []
            for m in data.get("models", []):
                methods = m.get("supportedGenerationMethods", [])
                if "generateContent" not in methods:
                    continue
                name = m.get("name", "")
                if name.startswith("models/"):
                    name = name[len("models/"):]
                lower = name.lower()
                if not name or any(skip in lower for skip in ("embedding", "aqa", "veo", "tts")):
                    continue
                models.append(name)
            uniq = sorted(set(models), reverse=True)
            free_list = [m for m in uniq if is_free_model("gemini", m)]
            ordered = free_list + [m for m in uniq if m not in free_list]
            return ordered, free_list

        if provider == "groq":
            resp = await client.get(
                "https://api.groq.com/openai/v1/models",
                headers={"Authorization": f"Bearer {api_key}"},
            )
            if resp.status_code != 200:
                _raise_for_provider_error("groq", "models", resp.status_code, resp.text)
            data = resp.json()
            models = [
                m["id"]
                for m in data.get("data", [])
                if m.get("id") and not any(skip in m["id"].lower() for skip in ("whisper", "tts", "guard"))
            ]
            uniq = sorted(set(models))
            return uniq, list(uniq)

        if provider == "mistral":
            resp = await client.get(
                "https://api.mistral.ai/v1/models",
                headers={"Authorization": f"Bearer {api_key}"},
            )
            if resp.status_code != 200:
                _raise_for_provider_error("mistral", "models", resp.status_code, resp.text)
            data = resp.json()
            models = [m["id"] for m in data.get("data", []) if m.get("id") and "embed" not in m["id"].lower()]
            uniq = sorted(set(models)) or ["mistral-small-latest", "mistral-large-latest", "pixtral-large-latest"]
            free_list = [m for m in uniq if is_free_model("mistral", m)]
            ordered = free_list + [m for m in uniq if m not in free_list]
            return ordered, free_list

        if provider == "openrouter":
            resp = await client.get(
                "https://openrouter.ai/api/v1/models",
                headers={"Authorization": f"Bearer {api_key}"},
            )
            if resp.status_code != 200:
                _raise_for_provider_error("openrouter", "models", resp.status_code, resp.text)
            data = resp.json()
            free_set = set()
            all_ids: List[str] = []
            for m in data.get("data", []):
                mid = m.get("id")
                if not mid:
                    continue
                all_ids.append(mid)
                if is_free_model("openrouter", mid, m.get("pricing")):
                    free_set.add(mid)
            free_list = sorted(free_set)
            paid_list = sorted(set(all_ids) - free_set)
            ordered = free_list + paid_list[: max(60, 200 - len(free_list))]
            return ordered, free_list

        if provider == "cloudflare":
            acc_id, token = _parse_cloudflare_key(api_key)
            resp = await client.get(
                f"https://api.cloudflare.com/client/v4/accounts/{acc_id}/ai/models/search?per_page=100&task=Text%20Generation",
                headers={"Authorization": f"Bearer {token}"},
            )
            if resp.status_code != 200:
                _raise_for_provider_error("cloudflare", "models", resp.status_code, resp.text)
            data = resp.json()
            models = [m["name"] for m in data.get("result", []) if m.get("name")]
            uniq = sorted(set(models)) or ["@cf/meta/llama-3.3-70b-instruct-fp8-fast", "@cf/meta/llama-3.2-11b-vision-instruct"]
            return uniq, list(uniq)

        if provider == "deepseek":
            resp = await client.get(
                "https://api.deepseek.com/models",
                headers={"Authorization": f"Bearer {api_key}"},
            )
            if resp.status_code != 200:
                _raise_for_provider_error("deepseek", "models", resp.status_code, resp.text)
            data = resp.json()
            models = [m["id"] for m in data.get("data", []) if m.get("id")]
            uniq = sorted(set(models)) or ["deepseek-flash", "deepseek-v4-pro"]
            return uniq, []

        if provider == "openai":
            resp = await client.get(
                "https://api.openai.com/v1/models",
                headers={"Authorization": f"Bearer {api_key}"},
            )
            if resp.status_code != 200:
                _raise_for_provider_error("openai", "models", resp.status_code, resp.text)
            data = resp.json()
            models = [
                m["id"]
                for m in data.get("data", [])
                if m.get("id")
                and any(prefix in m["id"] for prefix in ("gpt-", "o1", "o3", "o4", "chatgpt"))
                and not any(skip in m["id"].lower() for skip in ("realtime", "audio", "transcribe", "tts", "image"))
            ]
            return sorted(set(models), reverse=True), []

        if provider == "anthropic":
            resp = await client.get(
                "https://api.anthropic.com/v1/models",
                headers={
                    "x-api-key": api_key,
                    "anthropic-version": "2023-06-01",
                },
            )
            if resp.status_code == 200:
                data = resp.json()
                models = [m["id"] for m in data.get("data", []) if m.get("id")]
                if models:
                    return sorted(set(models), reverse=True), []
            if resp.status_code in (401, 403, 429) or _is_quota_error(resp.status_code, resp.text):
                _raise_for_provider_error("anthropic", "models", resp.status_code, resp.text)
            return list(ANTHROPIC_FALLBACK_MODELS), []

        if provider == "pollinations":
            models = ["flux", "turbo", "flux-realism", "flux-anime", "flux-3d"]
            return models, list(models)

        if provider == "aihorde":
            models = ["Deliberate", "DreamShaper", "majicMIX realistic"]
            return models, list(models)

        raise ValueError(f"Unsupported provider: {provider}")


async def fetch_provider_models(provider: str, api_key: str) -> List[str]:
    models, _ = await fetch_provider_models_detailed(provider, api_key)
    return models


async def _call_single_key(
    provider: str,
    api_key: str,
    model: str,
    system_prompt: str,
    user_prompt: str,
    image_base64: Optional[str] = None,
    max_tokens: int = 1200,
    media_base64: Optional[str] = None,
    media_mime: Optional[str] = None,
    json_mode: bool = False,
) -> str:
    """json_mode: bật chế độ chỉ trả JSON của hãng. Claude không có chế độ này nên chỉ dựa vào câu dặn trong prompt."""
    timeout = httpx.Timeout(60.0)
    async with httpx.AsyncClient(timeout=timeout) as client:
        if provider == "gemini":
            url = (
                f"https://generativelanguage.googleapis.com/v1beta/models/"
                f"{model}:generateContent?key={api_key}"
            )
            parts: List[Dict[str, Any]] = [{"text": user_prompt}]
            if media_base64 and media_mime:
                parts.append(
                    {
                        "inline_data": {
                            "mime_type": media_mime,
                            "data": media_base64,
                        }
                    }
                )
            elif image_base64:
                parts.append(
                    {
                        "inline_data": {
                            "mime_type": "image/jpeg",
                            "data": image_base64,
                        }
                    }
                )
            payload: Dict[str, Any] = {
                "contents": [{"role": "user", "parts": parts}],
                "generationConfig": gemini_generation_config(model, max_tokens),
            }
            if json_mode and not model.lower().startswith("gemma"):
                payload["generationConfig"]["responseMimeType"] = "application/json"
            if system_prompt:
                if model.lower().startswith("gemma"):
                    parts[0]["text"] = f"{system_prompt}\n\n{user_prompt}"
                else:
                    payload["systemInstruction"] = {"parts": [{"text": system_prompt}]}

            resp = await client.post(url, json=payload)
            for drop_rejected in (_drop_gemini_thinking_if_rejected, _drop_json_mode_if_rejected):
                if resp.status_code != 200 and drop_rejected(payload, resp.status_code, resp.text):
                    await _before_extra_request()
                    resp = await client.post(url, json=payload)
            if resp.status_code != 200:
                _raise_for_provider_error(provider, model, resp.status_code, resp.text)
            data = resp.json()
            candidates = data.get("candidates", [])
            if not candidates:
                block = (data.get("promptFeedback") or {}).get("blockReason")
                if block:
                    raise RuntimeError(f"Gemini từ chối nội dung (lý do an toàn: {block}). Hãy diễn đạt lại yêu cầu.")
                raise RuntimeError(f"Gemini không trả về nội dung: {json.dumps(data)[:260]}")
            text_parts = [
                p.get("text", "")
                for p in (candidates[0].get("content") or {}).get("parts", [])
                if "text" in p and not p.get("thought")
            ]
            return strip_reasoning("\n".join(text_parts))

        if provider in ("openai", "groq", "deepseek", "mistral", "openrouter", "cloudflare"):
            auth_token = api_key
            extra_headers: Dict[str, str] = {}
            if provider == "openai":
                base_url = "https://api.openai.com/v1/chat/completions"
            elif provider == "deepseek":
                base_url = "https://api.deepseek.com/chat/completions"
            elif provider == "mistral":
                base_url = "https://api.mistral.ai/v1/chat/completions"
            elif provider == "openrouter":
                base_url = "https://openrouter.ai/api/v1/chat/completions"
                extra_headers = {"HTTP-Referer": "https://glass-agent.local", "X-Title": "GlassAgent"}
            elif provider == "cloudflare":
                acc_id, auth_token = _parse_cloudflare_key(api_key)
                base_url = f"https://api.cloudflare.com/client/v4/accounts/{acc_id}/ai/v1/chat/completions"
            else:
                base_url = "https://api.groq.com/openai/v1/chat/completions"
            effective_system = system_prompt or ""
            if provider == "groq" and "gpt-oss" in model.lower():
                effective_system = (
                    effective_system
                    + "\nQUAN TRỌNG: Không dùng tool_calls / function calling API."
                    + ("" if json_mode else " Chỉ trả lời bằng văn bản thuần.")
                ).strip()
            messages: List[Dict[str, Any]] = []
            if effective_system:
                messages.append({"role": "system", "content": effective_system})

            if image_base64:
                messages.append(
                    {
                        "role": "user",
                        "content": [
                            {"type": "text", "text": user_prompt},
                            {
                                "type": "image_url",
                                "image_url": {
                                    "url": f"data:image/jpeg;base64,{image_base64}"
                                },
                            },
                        ],
                    }
                )
            else:
                messages.append({"role": "user", "content": user_prompt})

            payload = {
                "model": model,
                "messages": messages,
                **_openai_compat_params(provider, model, max_tokens),
            }
            if json_mode and provider != "cloudflare":  # Cloudflare chỉ có chế độ JSON ở vài model
                payload["response_format"] = {"type": "json_object"}
            _fit_small_window(provider, payload, effective_system, user_prompt, image=bool(image_base64))
            headers = {"Authorization": f"Bearer {auth_token}", **extra_headers}
            while True:
                resp = await client.post(base_url, headers=headers, json=payload)
                for drop_rejected in (_drop_reasoning_if_rejected, _drop_json_mode_if_rejected):
                    if resp.status_code != 200 and drop_rejected(payload, resp.status_code, resp.text):
                        await _before_extra_request()
                        resp = await client.post(base_url, headers=headers, json=payload)
                if resp.status_code != 200:
                    _raise_for_provider_error(provider, model, resp.status_code, resp.text)
                data = resp.json()
                choices = data.get("choices") or []
                if not choices:
                    raise RuntimeError(f"{provider} không trả về nội dung: {json.dumps(data, ensure_ascii=False)[:220]}")
                content = (choices[0].get("message") or {}).get("content") or ""
                if isinstance(content, list):  # some gateways return content parts
                    content = "".join(str(p.get("text", "")) for p in content if isinstance(p, dict))
                answer = strip_reasoning(str(content))
                # Ở chế độ JSON, DeepSeek có lúc trả toàn khoảng trắng: hỏi lại một lần không dùng chế độ này.
                if answer or not _drop_json_mode(payload):
                    return answer
                await _before_extra_request()

        if provider == "anthropic":
            content: Any
            if image_base64:
                content = [
                    {
                        "type": "image",
                        "source": {
                            "type": "base64",
                            "media_type": "image/jpeg",
                            "data": image_base64,
                        },
                    },
                    {"type": "text", "text": user_prompt},
                ]
            else:
                content = user_prompt

            payload = {
                "model": model,
                **_anthropic_params(model, max_tokens),
                "messages": [{"role": "user", "content": content}],
            }
            if system_prompt:
                payload["system"] = system_prompt

            resp = await client.post(
                "https://api.anthropic.com/v1/messages",
                headers={
                    "x-api-key": api_key,
                    "anthropic-version": "2023-06-01",
                    "content-type": "application/json",
                },
                json=payload,
            )
            if resp.status_code != 200:
                _raise_for_provider_error(provider, model, resp.status_code, resp.text)
            data = resp.json()
            text_blocks = [b.get("text", "") for b in data.get("content", []) if b.get("type") == "text"]
            return strip_reasoning("\n".join(text_blocks))

        raise ValueError(f"Unsupported provider: {provider}")



async def _stream_single_key(
    provider: str,
    api_key: str,
    model: str,
    system_prompt: str,
    user_prompt: str,
    image_base64: Optional[str] = None,
    max_tokens: int = 1800,
    media_base64: Optional[str] = None,
    media_mime: Optional[str] = None,
    on_delta: Optional[Callable[[str], Awaitable[None]]] = None,
) -> str:
    """Stream text tokens via SSE across Gemini, OpenAI-compatible providers, and Anthropic."""
    if on_delta is None:
        return await _call_single_key(
            provider=provider,
            api_key=api_key,
            model=model,
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            image_base64=image_base64,
            max_tokens=max_tokens,
            media_base64=media_base64,
            media_mime=media_mime,
        )

    timeout = httpx.Timeout(90.0, connect=20.0)
    chunks: List[str] = []

    async with httpx.AsyncClient(timeout=timeout) as client:
        if provider == "gemini":
            url = (
                f"https://generativelanguage.googleapis.com/v1beta/models/"
                f"{model}:streamGenerateContent?alt=sse&key={api_key}"
            )
            parts: List[Dict[str, Any]] = [{"text": user_prompt}]
            if media_base64 and media_mime:
                parts.append({"inline_data": {"mime_type": media_mime, "data": media_base64}})
            elif image_base64:
                parts.append({"inline_data": {"mime_type": "image/jpeg", "data": image_base64}})
            payload: Dict[str, Any] = {
                "contents": [{"role": "user", "parts": parts}],
                "generationConfig": gemini_generation_config(model, max_tokens),
            }
            if system_prompt:
                if model.lower().startswith("gemma"):
                    parts[0]["text"] = f"{system_prompt}\n\n{user_prompt}"
                else:
                    payload["systemInstruction"] = {"parts": [{"text": system_prompt}]}

            thinking_rejected = False
            async with client.stream("POST", url, json=payload) as resp:
                if resp.status_code != 200:
                    body = (await resp.aread()).decode("utf-8", errors="ignore")
                    if _drop_gemini_thinking_if_rejected(payload, resp.status_code, body):
                        thinking_rejected = True
                    else:
                        _raise_for_provider_error(provider, model, resp.status_code, body)

                if not thinking_rejected:
                    async for line in resp.aiter_lines():
                        if not line.startswith("data:"):
                            continue
                        raw = line[5:].strip()
                        if not raw or raw == "[DONE]":
                            continue
                        try:
                            obj = json.loads(raw)
                            for cand in obj.get("candidates", []):
                                for part in cand.get("content", {}).get("parts", []):
                                    if part.get("thought") is True:
                                        continue
                                    delta = part.get("text", "")
                                    if delta:
                                        chunks.append(delta)
                                        await on_delta(delta)
                        except Exception:
                            continue
            out_txt = strip_reasoning("".join(chunks))
            if not out_txt:
                await _before_extra_request()
                out_txt = await _call_single_key(
                    provider=provider,
                    api_key=api_key,
                    model=model,
                    system_prompt=system_prompt,
                    user_prompt=user_prompt,
                    image_base64=image_base64,
                    max_tokens=max_tokens,
                    media_base64=media_base64,
                    media_mime=media_mime,
                )
                if out_txt:
                    await on_delta(out_txt)
            return out_txt

        if provider in ("openai", "groq", "deepseek", "mistral", "openrouter", "cloudflare"):
            auth_token = api_key
            extra_headers: Dict[str, str] = {}
            if provider == "openai":
                base_url = "https://api.openai.com/v1/chat/completions"
            elif provider == "deepseek":
                base_url = "https://api.deepseek.com/chat/completions"
            elif provider == "mistral":
                base_url = "https://api.mistral.ai/v1/chat/completions"
            elif provider == "openrouter":
                base_url = "https://openrouter.ai/api/v1/chat/completions"
                extra_headers = {"HTTP-Referer": "https://glass-agent.local", "X-Title": "GlassAgent"}
            elif provider == "cloudflare":
                acc_id, auth_token = _parse_cloudflare_key(api_key)
                base_url = f"https://api.cloudflare.com/client/v4/accounts/{acc_id}/ai/v1/chat/completions"
            else:
                base_url = "https://api.groq.com/openai/v1/chat/completions"

            effective_system = system_prompt or ""
            if provider == "groq" and "gpt-oss" in model.lower():
                effective_system = (
                    effective_system
                    + "\nQUAN TRỌNG: Không dùng tool_calls / function calling API. Chỉ trả lời bằng văn bản thuần."
                ).strip()
            messages: List[Dict[str, Any]] = []
            if effective_system:
                messages.append({"role": "system", "content": effective_system})
            if image_base64:
                messages.append({
                    "role": "user",
                    "content": [
                        {"type": "text", "text": user_prompt},
                        {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{image_base64}"}},
                    ],
                })
            else:
                messages.append({"role": "user", "content": user_prompt})

            payload = {
                "model": model,
                "messages": messages,
                **_openai_compat_params(provider, model, max_tokens),
                "stream": True,
            }
            _fit_small_window(provider, payload, effective_system, user_prompt, image=bool(image_base64))
            headers = {"Authorization": f"Bearer {auth_token}", **extra_headers}
            for _try in range(2):
                if _try:
                    await _before_extra_request()
                async with client.stream("POST", base_url, headers=headers, json=payload) as resp:
                    if resp.status_code != 200:
                        body = (await resp.aread()).decode("utf-8", errors="ignore")
                        if _try == 0 and _drop_reasoning_if_rejected(payload, resp.status_code, body):
                            continue
                        _raise_for_provider_error(provider, model, resp.status_code, body)

                    async for line in resp.aiter_lines():
                        if not line.startswith("data:"):
                            continue
                        raw = line[5:].strip()
                        if not raw or raw == "[DONE]":
                            continue
                        try:
                            obj = json.loads(raw)
                        except Exception:
                            continue
                        if isinstance(obj, dict) and obj.get("error"):
                            # OpenRouter & co. report upstream failures inside the SSE stream
                            err_obj = obj["error"]
                            if isinstance(err_obj, dict):
                                code_raw = str(err_obj.get("code", ""))
                                err_status = int(code_raw) if code_raw.isdigit() else 500
                                err_msg = str(err_obj.get("message") or err_obj)
                            else:
                                err_status, err_msg = 500, str(err_obj)
                            _raise_for_provider_error(provider, model, err_status, err_msg)
                        choices = obj.get("choices") or []
                        if choices:
                            delta = (choices[0].get("delta") or {}).get("content") or ""
                            if delta:
                                chunks.append(delta)
                                await on_delta(delta)
                break
            out_txt = strip_reasoning("".join(chunks))
            if not out_txt:
                await _before_extra_request()
                # stream produced nothing visible (reasoning only / gateway quirk) -> ask once without streaming
                out_txt = await _call_single_key(
                    provider=provider,
                    api_key=api_key,
                    model=model,
                    system_prompt=system_prompt,
                    user_prompt=user_prompt,
                    image_base64=image_base64,
                    max_tokens=max_tokens,
                )
                if out_txt:
                    await on_delta(out_txt)
            return out_txt

        if provider == "anthropic":
            content: Any = (
                [
                    {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": image_base64}},
                    {"type": "text", "text": user_prompt},
                ]
                if image_base64
                else user_prompt
            )
            payload = {
                "model": model,
                **_anthropic_params(model, max_tokens),
                "stream": True,
                "messages": [{"role": "user", "content": content}],
            }
            if system_prompt:
                payload["system"] = system_prompt

            async with client.stream(
                "POST",
                "https://api.anthropic.com/v1/messages",
                headers={
                    "x-api-key": api_key,
                    "anthropic-version": "2023-06-01",
                    "content-type": "application/json",
                },
                json=payload,
            ) as resp:
                if resp.status_code != 200:
                    body = (await resp.aread()).decode("utf-8", errors="ignore")
                    _raise_for_provider_error(provider, model, resp.status_code, body)

                async for line in resp.aiter_lines():
                    if not line.startswith("data:"):
                        continue
                    raw = line[5:].strip()
                    if not raw or raw == "[DONE]":
                        continue
                    try:
                        obj = json.loads(raw)
                    except Exception:
                        continue
                    if obj.get("type") == "error":
                        err = obj.get("error") or {}
                        etype = str(err.get("type", ""))
                        status = 529 if "overloaded" in etype else (429 if "rate_limit" in etype else 500)
                        _raise_for_provider_error(provider, model, status, str(err.get("message") or etype))
                    if obj.get("type") == "content_block_delta":
                        delta = (obj.get("delta") or {}).get("text") or ""
                        if delta:
                            chunks.append(delta)
                            await on_delta(delta)
            return strip_reasoning("".join(chunks))

        raise ValueError(f"Unsupported provider: {provider}")


def _test_candidates(provider: str, models: List[str]) -> List[str]:
    """Model để thử kết nối, theo thứ tự: model app hay dùng, rồi các model chữ khác mà key đang có."""
    skip = ("image", "tts", "audio", "embed", "whisper", "guard", "flux", "vision", "realtime", "transcribe", "veo", "imagen")
    known = [m for m in DEFAULT_FALLBACK_MODELS.get(provider, {}).values() if m in models]
    if provider in model_quota.AUTO:  # thử bằng model nhẹ, đừng tốn 20 lượt mỗi ngày của model Gemini mạnh
        known = [m.id for tier in ("lite", "small", "strong") for m in model_quota.models_of(provider) if m.tier == tier and m.id in models]
    text = [m for m in models if not any(s in m.lower() for s in skip)]
    return list(dict.fromkeys(known + text)) or models[:1]


MAX_TEST_MODELS = 4


async def test_api_connection(provider: str, api_key: str, model: Optional[str] = None) -> Dict[str, Any]:
    started = time.perf_counter()
    try:
        models, free_models = await fetch_provider_models_detailed(provider, api_key)
        if provider in ("pollinations", "aihorde"):
            async with httpx.AsyncClient(timeout=httpx.Timeout(12.0)) as client:
                ping_url = (
                    "https://image.pollinations.ai/models"
                    if provider == "pollinations"
                    else "https://stablehorde.net/api/v2/status/heartbeat"
                )
                r = await client.get(ping_url, follow_redirects=True)
                if r.status_code >= 500:
                    raise RuntimeError(f"{provider} HTTP {r.status_code}")
            latency_ms = int((time.perf_counter() - started) * 1000)
            return {
                "ok": True,
                "latency_ms": latency_ms,
                "model_tested": model or (models[0] if models else provider),
                "models_count": len(models),
                "models": models,
                "free_models": free_models,
                "free_count": len(free_models),
                "reply": "OK (Miễn phí · Không cần Key)",
            }
        # Key đã tải được danh sách model. Model đầu tiên không trả lời (đã ngừng, không trò chuyện được, key không
        # được cấp riêng model đó...) thì thử model kế tiếp thay vì báo oan là key hỏng.
        candidates = list(dict.fromkeys(([model] if model else []) + _test_candidates(provider, models)))[:MAX_TEST_MODELS]
        chosen_model = candidates[0] if candidates else ""
        reply = ""
        warning = ""
        failure: Optional[Exception] = None
        for candidate in candidates:
            try:
                reply = await _call_single_key(
                    provider=provider,
                    api_key=api_key,
                    model=candidate,
                    system_prompt="Reply with only OK.",
                    user_prompt="Ping",
                    max_tokens=16,
                )
            except (QuotaLimitError, httpx.TransportError):
                raise
            except Exception as exc:
                if isinstance(exc, ProviderAuthError) and exc.status_code == 401:
                    raise
                failure = failure or exc
                continue
            if failure and model:
                warning = f"Key hợp lệ, nhưng model '{model}' không trò chuyện được: {str(failure)[:160]}"
            chosen_model, failure = candidate, None
            break
        if isinstance(failure, (ProviderAuthError, TransientServerError)):
            raise failure
        if failure:
            raise TransientServerError(str(failure))
        latency_ms = int((time.perf_counter() - started) * 1000)
        out: Dict[str, Any] = {
            "ok": True,
            "latency_ms": latency_ms,
            "model_tested": chosen_model,
            "models_count": len(models),
            "models": models,
            "free_models": free_models,
            "free_count": len(free_models),
            "reply": reply[:60],
        }
        if warning:
            out["warning"] = warning
        return out
    except TransientServerError as exc:
        latency_ms = int((time.perf_counter() - started) * 1000)
        return {
            "ok": False,
            "status_hint": "busy",
            "latency_ms": latency_ms,
            "error": f"Key tải được danh sách model nhưng chưa model nào trả lời. Hãy thử lại sau hoặc chọn model khác: {exc}",
        }
    except httpx.TransportError as exc:
        # Mất mạng thì chưa biết key đúng hay sai, không được đánh dấu key hỏng.
        return {
            "ok": False,
            "status_hint": "busy",
            "latency_ms": int((time.perf_counter() - started) * 1000),
            "error": f"Không kết nối được tới máy chủ của hãng, chưa kiểm tra được key. Hãy xem lại mạng rồi thử lại. ({type(exc).__name__})",
        }
    except QuotaLimitError as exc:
        latency_ms = int((time.perf_counter() - started) * 1000)
        return {
            "ok": False,
            "status_hint": "quota_exceeded",
            "latency_ms": latency_ms,
            "error": str(exc),
        }
    except Exception as exc:
        latency_ms = int((time.perf_counter() - started) * 1000)
        return {
            "ok": False,
            "status_hint": "invalid",
            "latency_ms": latency_ms,
            "error": str(exc),
        }


FALLBACK_PROVIDER_ORDER = ("gemini", "groq", "openrouter", "mistral", "deepseek", "cloudflare", "openai", "anthropic")
GROQ_PLAIN_MODEL = "qwen/qwen3.8-27b"  # dùng thay khi gpt-oss cứ gọi công cụ thay vì trả lời bằng chữ
DEFAULT_FALLBACK_MODELS = {
    # Gemini, Groq, OpenRouter: Lumi tự xoay model, xem model_quota.py
    **{p: dict.fromkeys(("chat", "search", "thinking", "coder", "coordinator", "vision"), auto) for p, auto in model_quota.AUTO.items()},
    "mistral": {
        "chat": "mistral-small-latest",
        "search": "mistral-small-latest",
        "thinking": "mistral-large-latest",
        "coder": "codestral-latest",
        "coordinator": "mistral-small-latest",
        "vision": "pixtral-large-latest",
    },
    "deepseek": {
        "chat": "deepseek-flash",
        "search": "deepseek-flash",
        "thinking": "deepseek-v4-pro",
        "coder": "deepseek-flash",
        "coordinator": "deepseek-flash",
        "vision": "",
    },
    "cloudflare": {
        "chat": "@cf/meta/llama-3.3-70b-instruct-fp8-fast",
        "search": "@cf/meta/llama-3.3-70b-instruct-fp8-fast",
        "thinking": "@cf/deepseek-ai/deepseek-r1-distill-qwen-32b",
        "coder": "@cf/qwen/qwen2.5-coder-32b-instruct",
        "coordinator": "@cf/meta/llama-3.3-70b-instruct-fp8-fast",
        "vision": "@cf/meta/llama-3.2-11b-vision-instruct",
    },
    "openai": {
        "chat": "gpt-4o-mini",
        "search": "gpt-4o-mini",
        "thinking": "gpt-4.1",
        "coder": "gpt-4.1",
        "coordinator": "gpt-4o-mini",
        "vision": "gpt-4o",
    },
    "anthropic": {
        "chat": "claude-haiku-5-5",
        "search": "claude-haiku-5-5",
        "thinking": "claude-sonnet-5-6",
        "coder": "claude-sonnet-5-6",
        "coordinator": "claude-sonnet-5-6",
        "vision": "claude-sonnet-5-6",
    },
}


def _is_hard_quota_error(err_text: str) -> bool:
    low = (err_text or "").lower()
    hard_markers = (
        "insufficient_quota",
        "billing",
        "credit balance",
        "payment required",
        "status 402",
        "per day",
        "daily limit",
        "generate_requests_per_model_per_day",
        "free_tier_requests",
    )
    return any(m in low for m in hard_markers)


_RETRY_MARKER = re.compile(r"(?:retry[\s_-]*after|retry[\s_-]*delay|retry in|try again in)[\s\"':=]*", re.I)
_DURATION_PART = re.compile(
    r"\s*(\d+(?:\.\d+)?)\s*(?:(ms|milliseconds?|d(?:ays?)?|h(?:ours?|rs?)?|m(?:in(?:ute)?s?)?|s(?:ec(?:ond)?s?)?)(?![a-z]))?",
    re.I,
)
_UNIT_SEC = {"d": 86400.0, "h": 3600.0, "m": 60.0, "s": 1.0}


def _extract_retry_after_sec(err_text: str, default_sec: float) -> float:
    """Số giây nhà cung cấp bảo chờ, vd "try again in 7m12.5s", "retry in 34.07s", "retry-after: 20"."""
    text = err_text or ""
    marker = _RETRY_MARKER.search(text)
    part = _DURATION_PART.match(text, marker.end()) if marker else None
    if not part:
        return default_sec
    total = 0.0
    while part:
        unit = (part.group(2) or "s").lower()
        total += float(part.group(1)) * (0.001 if unit.startswith(("ms", "mil")) else _UNIT_SEC[unit[0]])
        part = _DURATION_PART.match(text, part.end())
    return max(1.0, total + 0.5)


# Key bị nhà cung cấp chặn lâu hơn mức này thì không ngồi chờ: báo hết hạn mức để người dùng thêm key.
MAX_COOLDOWN_WAIT_SEC = 65.0


class MultiProviderLLM:
    def __init__(self, store: ConfigStore) -> None:
        self.store = store
        self._last_key_call: Dict[str, float] = {}
        self.limiter = rate_limiter.RateLimiter()
        # "provider:key_id:model" -> thời điểm dùng lại được sau khi nhà cung cấp báo 429
        self._cooldown_until: Dict[str, float] = {}
        data_dir = getattr(store, "data_dir", None)
        self.quota = model_quota.ModelQuota(data_dir / "model_quota.json" if data_dir else None)

    def _start_cooldown(self, provider: str, key_id: Any, model: str, wait_sec: float) -> None:
        self._cooldown_until[f"{provider}:{key_id}:{model}"] = self.limiter.clock() + wait_sec

    def _cooldown_wait(self, provider: str, key_id: Any, model: str) -> float:
        if provider in model_quota.AUTO:
            return self.quota.blocked_for(f"{provider}:{key_id}", model)
        return max(0.0, self._cooldown_until.get(f"{provider}:{key_id}:{model}", 0.0) - self.limiter.clock())

    def clear_cooldowns(self) -> None:
        self._cooldown_until.clear()
        self.quota.forget_blocks()

    def lead_provider(self, role: str) -> str:
        """Hãng của key sẽ được hỏi đầu tiên cho vai này."""
        routed = key_roles.route_keys(self.store.config, role, True)
        if routed:
            return routed[0][0]
        chosen = str(self.store.config["model_roles"].get(role, {}).get("provider") or "")
        return next((p for p in (chosen, *FALLBACK_PROVIDER_ORDER) if p and self.store.get_active_keys(p)), "")

    def rotation(
        self, provider: str, key_entry: Dict[str, Any], kind: str, tokens: int = 0, web: bool = False, media: bool = False, image: bool = False,
    ) -> List[Tuple[str, int]]:
        """Thang model của một key cho loại việc này (xem model_quota.ladder)."""
        key = f"{provider}:{key_entry.get('id')}"
        paid = key_entry.get("billing_tier") == "paid"
        steps = model_quota.ladder(provider, kind, tokens, (lambda _m: 0) if paid else (lambda m: self.quota.spent(key, m)), web, media, image)
        if provider != "openrouter":
            return steps
        # Danh sách model miễn phí của OpenRouter đổi thường xuyên, nên bỏ model không còn trong danh sách đã tải.
        live = self.store.config.get("providers", {}).get(provider, {}).get("free_models") or []
        return [x for x in steps if x[0] in live or x[0] == model_quota.OPENROUTER_ANY] if live else steps

    def gemini_search_models(self, key_entry: Dict[str, Any]) -> List[str]:
        """Model Gemini còn tìm Google được trên key này. Thử model miễn phí tìm được Google trước."""
        key = f"gemini:{key_entry.get('id')}"
        return [
            m for m, _stage in self.rotation("gemini", key_entry, model_quota.STEP, web=True)
            if not self.quota.blocked_for(key, m) and not self.quota.blocked_for(key, m + model_quota.SEARCH)
            and not self.quota.minute_wait(key, m, 400)
        ]

    def note_gemini_search(self, key_id: Any, model: str, status_code: int, text: str) -> None:
        """Hạn mức tìm Google tính riêng: hết lượt tìm thì model vẫn trò chuyện được."""
        key = f"gemini:{key_id}"
        if status_code == 200:
            self.quota.succeeded(key, model)
        elif status_code == 404:
            self.quota.block_until_tomorrow(key, model)
        elif _is_quota_error(status_code, text):
            self.quota.hit_search(key, model, text)
        elif status_code == 400:
            self.quota.block_until_tomorrow(key, model + model_quota.SEARCH)

    def _spread_models(
        self, attempts: List[Tuple[str, str, Dict[str, Any]]], kind: str, sizes: Callable[[str], int], media: bool, image: bool
    ) -> List[Tuple[str, str, Dict[str, Any]]]:
        """Mỗi key Gemini, Groq, OpenRouter được thử lần lượt nhiều model, kể cả khi tắt đổi key. Model người dùng tự chọn
        đứng trước thang."""
        out: List[Tuple[int, Tuple[str, str, Dict[str, Any]]]] = []
        for provider, model, entry in attempts:
            if model not in model_quota.AUTO_IDS:
                out.append((0, (provider, model, entry)))
            if provider in model_quota.AUTO:
                out.extend(
                    (stage, (provider, m, entry))
                    for m, stage in self.rotation(provider, entry, kind, sizes(provider), media=media, image=image) if m != model
                )
        return [item for _stage, item in sorted(out, key=lambda x: x[0])]

    def _worth_calling(self, attempts: List[Tuple[str, str, Dict[str, Any]]]) -> List[Tuple[str, str, Dict[str, Any]]]:
        """Bỏ model mà hãng đã báo còn phải nghỉ lâu, để không gọi hụt."""
        return [
            a for a in attempts
            if a[0] not in model_quota.AUTO or self.quota.blocked_for(f"{a[0]}:{a[2].get('id')}", a[1]) <= MAX_COOLDOWN_WAIT_SEC
        ]

    def _revive_keys(self) -> None:
        """Key từng hết sạch lượt mà nay đã có model dùng lại được thì về trạng thái bình thường."""
        for provider in model_quota.AUTO:
            for entry in self.store.get_active_keys(provider):
                until = entry.get("quota_until")
                if entry.get("status") == "quota_exceeded" and until and until <= self.quota.now():
                    self.store.update_api_key(provider, entry["id"], status="untested", last_error="", quota_until=0)

    def _rpm_wait(self, provider: str, key_id: Any) -> float:
        rpm = key_roles.rpm_for(self.store.config, provider, key_id)
        return self.limiter.wait_time(f"{provider}:{key_id}", rpm)

    def has_capacity(self, provider: str, key_id: Any) -> bool:
        """Key còn lượt gọi trong phút này không."""
        return self._rpm_wait(provider, key_id) <= 0

    def note_request(self, provider: str, key_id: Any) -> None:
        """Ghi 1 lượt gọi được gửi ngay, không qua hàng chờ."""
        self.limiter.record(f"{provider}:{key_id}")

    async def _reserve(self, provider: str, key_id: Any, min_interval: float, model: str = "", tokens: int = 0) -> None:
        """Space out calls on the same key (free tiers have low RPM) without blocking calls on other keys."""
        bucket = f"{provider}:{key_id}"
        # Gemini, Groq tính hạn mức theo từng model nên đổi model thì không phải giãn cách.
        pace = f"{bucket}:{model}" if provider in ("gemini", "groq") else bucket
        now = self.limiter.clock()
        slot = max(now, self._last_key_call.get(pace, now - min_interval) + min_interval)
        self._last_key_call[pace] = slot
        self.limiter.record(bucket, slot - now)
        if provider in model_quota.AUTO and model:
            self.quota.note(bucket, model, tokens, slot - now)
        if slot > now:
            await asyncio.sleep(slot - now)

    async def _acquire(
        self,
        keys: List[Tuple[str, Dict[str, Any]]],
        min_interval: float = 1.6,
        models: Optional[List[str]] = None,
        sizes: Callable[[str], int] = lambda _provider: 0,
        picked: Collection[Tuple[Any, str]] = (),
    ) -> int:
        """Chọn key đầu tiên còn lượt gọi trong phút này và giữ 1 lượt; trả về vị trí của key.

        Mọi key đều chạm giới hạn thì chờ tới khi có key hồi lượt. Key đã báo hết hạn mức chỉ được chọn khi
        nó đứng đầu danh sách hoặc không còn key nào khác, để không gọi hụt trong lúc các key tốt đang chờ.
        Có `models` (model của từng key) thì key vừa bị nhà cung cấp báo 429 cũng được bỏ qua tới khi hết hạn chờ,
        và model miễn phí đã đủ lượt hoặc token trong phút thì nhường model kế tiếp. Riêng model người dùng tự chọn
        (`picked`: các cặp mã key, model) và key trả tiền thì không áp bảng miễn phí, chỉ nghỉ khi hãng báo.
        """
        waiting = False
        try:
            while True:
                waits = [self._rpm_wait(p, k.get("id")) for p, k in keys]
                cooldowns, minutes, firm = [0.0] * len(keys), [0.0] * len(keys), waits
                if models:
                    cooldowns = [self._cooldown_wait(p, k.get("id"), m) for (p, k), m in zip(keys, models)]
                    minutes = [
                        self.quota.minute_wait(f"{p}:{k.get('id')}", m, sizes(p))
                        if p in model_quota.AUTO and (k.get("id"), m) not in picked and k.get("billing_tier") != "paid" else 0.0
                        for (p, k), m in zip(keys, models)
                    ]
                    # Groq báo hết token thì nói rõ phải chờ bao lâu và không trừ lượt, nên bảng chỉ dùng để chọn model.
                    firm = [max(w, c, 0.0 if p == "groq" else n) for (p, _k), w, c, n in zip(keys, waits, cooldowns, minutes)]
                    waits = [max(f, n) for f, n in zip(firm, minutes)]
                good = [i for i, (_p, k) in enumerate(keys) if k.get("status") != "quota_exceeded"]
                candidates = sorted({0, *good}) if good else list(range(len(keys)))
                ready = next((i for i in candidates if waits[i] <= 0), None)
                if ready is None:
                    ready = min((i for i in candidates if firm[i] <= 0), key=lambda i: minutes[i], default=None)
                if ready is not None:
                    break
                soonest = min(candidates, key=lambda i: firm[i])
                if cooldowns[soonest] > MAX_COOLDOWN_WAIT_SEC:
                    ready = soonest  # chờ quá lâu: cứ gọi thử để nhận lỗi hạn mức ngay
                    break
                if not waiting:
                    waiting = True
                    provider, entry = keys[soonest]
                    await rate_limiter.notify_wait({
                        "state": "start",
                        "provider": provider,
                        "key_label": entry.get("label") or entry.get("id"),
                        "rpm": key_roles.rpm_for(self.store.config, provider, entry.get("id")),
                        "wait_sec": firm[soonest],
                        "cooldown": cooldowns[soonest] >= firm[soonest],
                    })
                # Chờ từng nhịp ngắn để nhận ngay giới hạn mới nếu người dùng đổi trong Cài đặt
                await asyncio.sleep(max(0.05, min(1.0, firm[soonest])))
        finally:
            if waiting:
                await rate_limiter.notify_wait({"state": "end"})
        await self._reserve(keys[ready][0], keys[ready][1].get("id"), min_interval, models[ready] if models else "", sizes(keys[ready][0]))
        return ready

    def _pick_fallback_model(self, provider: str, role: str) -> str:
        if provider in model_quota.AUTO and role != "image_gen":
            return model_quota.AUTO[provider]
        prov_cfg = self.store.config.get("providers", {}).get(provider, {})
        cached = prov_cfg.get("cached_models") or []
        tested_model = (prov_cfg.get("tested_model") or "").strip()
        if tested_model_usable(provider, tested_model, role):
            return tested_model
        preferred = DEFAULT_FALLBACK_MODELS.get(provider, {}).get(role, "")
        if preferred and (not cached or preferred in cached):
            return preferred
        if role == "vision" and not preferred:
            return ""
        if role == "vision":
            for m in cached:
                ml = m.lower()
                if any(tag in ml for tag in ("flash", "pro", "4o", "gpt-4.1", "claude", "vision", "scout", "maverick", "qwen3.8")):
                    return m
        elif role == "coder":
            for m in cached:
                ml = m.lower()
                if any(tag in ml for tag in ("coder", "codestral", "sonnet", "gpt-4.1", "deepseek", "pro", "flash", "70b")):
                    return m
        else:
            for m in cached:
                ml = m.lower()
                if any(tag in ml for tag in ("flash", "70b", "4o", "gpt-4.1", "claude", "oss", "qwen")):
                    return m
        return cached[0] if cached else preferred

    def _same_provider_backup_models(self, provider: str, failed_model: str, role: str) -> List[str]:
        if provider == "gemini":
            return [m for m in ("gemini-3.5-flash-lite", "gemini-3.1-flash-lite") if m != failed_model]
        prov_cfg = self.store.config.get("providers", {}).get(provider, {})
        cached = prov_cfg.get("cached_models") or []
        cands: List[str] = []
        tested_model = (prov_cfg.get("tested_model") or "").strip()
        if tested_model != failed_model and tested_model_usable(provider, tested_model, role):
            cands.append(tested_model)
        preferred = DEFAULT_FALLBACK_MODELS.get(provider, {}).get(role, "")
        if preferred and preferred != failed_model and preferred not in cands:
            cands.append(preferred)
        if provider == "groq" and role != "vision":  # hai model này không đọc được ảnh
            for m in ("openai/gpt-oss-120b", "openai/gpt-oss-20b"):
                if m != failed_model and m not in cands:
                    cands.append(m)
        return cands[:2]

    async def complete(
        self,
        role: str,
        system_prompt: str,
        user_prompt: str,
        image_base64: Optional[str] = None,
        max_tokens: int = 1400,
        media_base64: Optional[str] = None,
        media_mime: Optional[str] = None,
        on_delta: Optional[Callable[[str], Awaitable[None]]] = None,
        on_reset: Optional[Callable[[], Awaitable[None]]] = None,
        wide_prompt: Optional[str] = None,
        json_example: Optional[str] = None,
        kind: str = "",
        avoid: Collection[str] = (),
    ) -> Tuple[str, Dict[str, Any]]:
        """Gọi model theo vai trò; áp dụng Chế độ AI (Nhanh/Xem kĩ/Cẩn trọng = low/medium/high) cho MỌI chế độ.

        wide_prompt: bản câu hỏi đủ chữ hơn user_prompt, chỉ gửi cho nguồn AI có cửa sổ lớn.
        json_example khác None: câu trả lời phải là JSON (xem context_packer.format_guard).
        kind: loại việc để chọn model miễn phí (model_quota: deep, chat, plan, step, tap, quick); để trống thì tự suy ra từ vai trò.
        avoid: model vừa thử mà chưa được việc, chỉ dùng lại khi không còn model nào khác.
        """
        effort = effort_from_profile(self.store.config.get("settings", {}).get("ai_profile"))
        token = _effort_var.set(effort)
        try:
            sys_p = system_prompt or ""
            if "[CHẾ ĐỘ AI:" not in sys_p:
                sys_p = sys_p + ai_profile_instruction(effort)
            text, meta = await self._complete_impl(
                role, sys_p, user_prompt, image_base64, max_tokens, media_base64, media_mime, on_delta, on_reset,
                wide_prompt, json_example, kind, avoid,
            )
            meta["effort"] = effort
            return text, meta
        finally:
            _effort_var.reset(token)

    async def _complete_impl(
        self,
        role: str,
        system_prompt: str,
        user_prompt: str,
        image_base64: Optional[str] = None,
        max_tokens: int = 1400,
        media_base64: Optional[str] = None,
        media_mime: Optional[str] = None,
        on_delta: Optional[Callable[[str], Awaitable[None]]] = None,
        on_reset: Optional[Callable[[], Awaitable[None]]] = None,
        wide_prompt: Optional[str] = None,
        json_example: Optional[str] = None,
        kind: str = "",
        avoid: Collection[str] = (),
    ) -> Tuple[str, Dict[str, Any]]:
        effective_role = "vision" if (image_base64 or media_base64) else role
        role_cfg = self.store.config["model_roles"].get(effective_role) or self.store.config["model_roles"].get(role)
        if not role_cfg:
            raise ValueError(f"Unknown model role: {role}")
        primary_provider = role_cfg["provider"]
        primary_model = role_cfg["model"]
        if primary_provider in model_quota.AUTO and not role_cfg.get("user_overridden"):
            primary_model = model_quota.AUTO[primary_provider]
        elif not role_cfg.get("user_overridden"):
            prov_tested = (
                self.store.config.get("providers", {}).get(primary_provider, {}).get("tested_model") or ""
            ).strip()
            if tested_model_usable(primary_provider, prov_tested, effective_role):
                primary_model = prov_tested

        auto_rotate = bool(
            self.store.config.get("settings", {}).get("auto_rotate_until_done", True)
        )

        targets: List[Tuple[str, str]] = [(primary_provider, primary_model)]
        if media_base64 and primary_provider != "gemini" and self.store.get_active_keys("gemini"):
            targets.insert(0, ("gemini", model_quota.AUTO["gemini"]))
        if auto_rotate:
            for fb_prov in FALLBACK_PROVIDER_ORDER:
                if any(p == fb_prov for p, _ in targets):
                    continue
                if self.store.get_active_keys(fb_prov):
                    fb_model = self._pick_fallback_model(fb_prov, effective_role)
                    if fb_model:
                        targets.append((fb_prov, fb_model))

        # Phân vai theo API key (key Điều phối / key Sub-Agent) — xem key_roles.py
        routed = key_roles.route_keys(self.store.config, role, auto_rotate)
        if routed and media_base64:
            # Video/âm thanh chỉ Gemini đọc được: giữ thứ tự phân vai nhưng chỉ lấy key Gemini
            gem_order = key_roles.ordered_provider_keys(self.store.config, "gemini", role)
            routed = [("gemini", e) for e in gem_order] if gem_order else None
        attempts: List[Tuple[str, str, Dict[str, Any]]] = []
        if routed:
            routed = [x for x in routed if x[1].get("status") != "invalid"] or routed
            for r_provider, r_entry in routed:
                own_model = key_roles.model_for(self.store.config, r_provider, r_entry.get("id"))
                if own_model and tested_model_usable(r_provider, own_model, effective_role):
                    attempts.append((r_provider, own_model, r_entry))
                    continue
                r_model = primary_model if (r_provider == primary_provider and not (media_base64 and primary_provider != "gemini")) else self._pick_fallback_model(r_provider, effective_role)
                if r_model:
                    attempts.append((r_provider, r_model, r_entry))
        if not attempts:
            for provider, model in targets:
                keys = self.store.get_active_keys(provider)
                usable_keys = [k for k in keys if k.get("status") != "invalid"] or keys
                for key_entry in usable_keys:
                    attempts.append((provider, model, key_entry))
        if not kind:
            deep = role in ("thinking", "coder") or effort_from_profile(self.store.config["settings"].get("ai_profile")) == "high"
            kind = model_quota.STEP if json_example else model_quota.DEEP if deep else model_quota.CHAT
        fixed = context_packer.estimate_tokens(system_prompt) + (context_packer.IMAGE_TOKENS if image_base64 else 0)
        narrow = fixed + context_packer.estimate_tokens(user_prompt)
        wide = fixed + context_packer.estimate_tokens(wide_prompt) if wide_prompt else narrow

        def sizes(prov: str) -> int:
            return narrow if context_packer.is_small_window(prov) else wide

        self._revive_keys()
        # Agent dùng key miễn phí thì theo thang, không dồn mọi bước vào model mạnh người dùng chọn.
        attempts = [
            (p, model_quota.AUTO[p] if k.get("billing_tier") != "paid" and model_quota.saves_picked(p, kind, m) else m, k) for p, m, k in attempts
        ]
        picked_models = {(k.get("id"), m) for _p, m, k in attempts if m not in model_quota.AUTO_IDS}
        attempts = self._spread_models(attempts, kind, sizes, bool(media_base64), bool(image_base64))
        attempts.sort(key=lambda a: a[1] in avoid)
        coord_ref = key_roles.coordinator_key(self.store.config) if routed else None
        sub_slot = key_roles.current_subagent_slot()

        has_any_key = bool(attempts)
        if not has_any_key:
            raise NoApiKeyError(
                f"Chưa có API key đang bật cho {primary_provider.upper()}. Vui lòng mở Cài đặt, API Key để thêm hoặc bật key."
            )

        # --- streaming bookkeeping: hide <think> blocks and let the UI clear text of a failed attempt
        stream_state: Dict[str, Any] = {"emitted": False, "filter": _ThinkStreamFilter()}

        async def _delta(chunk: str) -> None:
            visible = stream_state["filter"].feed(chunk)
            if visible and on_delta is not None:
                stream_state["emitted"] = True
                await on_delta(visible)

        async def _attempt(provider: str, api_key: str, model: str) -> str:
            try:
                return await _attempt_raw(provider, api_key, model)
            except Exception as exc:
                if not getattr(exc, "provider", ""):
                    exc.provider = provider  # type: ignore[attr-defined]  # để báo lỗi đúng tên hãng
                raise

        async def _attempt_raw(provider: str, api_key: str, model: str) -> str:
            use_media = provider == "gemini"
            fitted_prompt = wide_prompt if wide_prompt and not context_packer.is_small_window(provider) else user_prompt
            guarded_system = system_prompt + context_packer.format_guard(provider, json_example)
            if on_delta is None:
                text = await _call_single_key(
                    provider=provider,
                    api_key=api_key,
                    model=model,
                    system_prompt=guarded_system,
                    user_prompt=fitted_prompt,
                    image_base64=image_base64,
                    max_tokens=max_tokens,
                    media_base64=media_base64 if use_media else None,
                    media_mime=media_mime if use_media else None,
                    json_mode=json_example is not None,
                )
            else:
                if stream_state["emitted"] and on_reset is not None:
                    await on_reset()
                stream_state["emitted"] = False
                stream_state["filter"] = _ThinkStreamFilter()
                text = await _stream_single_key(
                    provider=provider,
                    api_key=api_key,
                    model=model,
                    system_prompt=guarded_system,
                    user_prompt=fitted_prompt,
                    image_base64=image_base64,
                    max_tokens=max_tokens,
                    media_base64=media_base64 if use_media else None,
                    media_mime=media_mime if use_media else None,
                    on_delta=_delta,
                )
                tail = stream_state["filter"].flush()
                if tail:
                    stream_state["emitted"] = True
                    await on_delta(tail)
            if not (text or "").strip():
                raise RuntimeError(f"{provider}/{model} trả về nội dung rỗng.")
            return text

        def _success(provider: str, key_entry: Dict[str, Any], model: str, started: float, rotated_from: str = "") -> Dict[str, Any]:
            latency_ms = int((time.perf_counter() - started) * 1000)
            self.store.update_api_key(provider, key_entry["id"], status="ok", last_latency_ms=latency_ms, last_error="")
            self.store.record_api_usage(provider, key_entry["id"], model, kind=effective_role)
            if provider in model_quota.AUTO:
                self.quota.succeeded(f"{provider}:{key_entry['id']}", model)
            meta: Dict[str, Any] = {
                "provider": provider,
                "model": model,
                "key_id": key_entry["id"],
                "key_label": key_entry.get("label", key_entry["id"]),
                "latency_ms": latency_ms,
            }
            if routed:
                is_coord_key = bool(coord_ref and coord_ref[0] == provider and coord_ref[1].get("id") == key_entry["id"])
                meta["key_role"] = "coordinator" if is_coord_key else "subagent"
                if sub_slot is not None:
                    meta["subagent_slot"] = sub_slot
            if rotated_from:
                meta["rotated_from"] = rotated_from
            elif routed:
                assigned = attempts[0]
                if assigned[0] != provider or assigned[2].get("id") != key_entry["id"]:
                    meta["rotated_from"] = f"{assigned[0]} key {assigned[2].get('label') or assigned[2].get('id')}"
            elif provider != primary_provider or primary_model not in (model, *model_quota.AUTO_IDS):
                meta["rotated_from"] = f"{primary_provider}/{primary_model}"
            return meta

        max_rounds = 2 if auto_rotate else 1
        last_quota_err: Optional[QuotaLimitError] = None
        last_err: Optional[Exception] = None
        soft_limit_hits: Dict[Tuple[str, Any, str], int] = {}
        too_small: set = set()  # key có hạn mức một phút nhỏ hơn câu hỏi này

        for round_idx in range(max_rounds):
            if round_idx > 0:
                attempts = [a for a in attempts if a[2]["id"] not in too_small]
                if not self._worth_calling(attempts):
                    break
                await asyncio.sleep(10.0)

            skipped_providers: set = set()
            pending = self._worth_calling(attempts) or attempts[:1]  # không còn gì thì gọi một lượt để nhận đúng lỗi
            while True:
                pending = [a for a in pending if a[0] not in skipped_providers]
                if not pending:
                    break
                picked = await self._acquire(
                    [(p, k) for p, _m, k in pending], models=[m for _p, m, _k in pending], sizes=sizes, picked=picked_models,
                )
                provider, model, key_entry = pending.pop(picked)
                this_key = [(provider, key_entry)]
                rotating, quota_key = provider in model_quota.AUTO, f"{provider}:{key_entry['id']}"
                others_left = any(a[0] != provider or a[2]["id"] != key_entry["id"] for a in pending)

                async def _extra(key: List[Tuple[str, Dict[str, Any]]] = this_key, same: str = model) -> None:
                    await self._acquire(key, min_interval=0.0)
                    if key[0][0] in model_quota.AUTO:
                        self.quota.note(f"{key[0][0]}:{key[0][1].get('id')}", same, sizes(key[0][0]))

                _extra_request_gate.set(_extra)
                key_id = key_entry["id"]
                api_key = key_entry["key"]
                started = time.perf_counter()
                try:
                    text = await _attempt(provider, api_key, model)
                    return text, _success(provider, key_entry, model, started)
                except QuotaLimitError as qerr:
                    if rotating and model_quota.is_too_large(str(qerr)):
                        too_small.add(key_id)
                        pending = [a for a in pending if a[2]["id"] != key_id]
                    elif rotating:
                        # Chỉ model này nghỉ, key vẫn chạy tiếp bằng model khác.
                        rest = self.quota.hit_limit(quota_key, model, str(qerr))
                        hits = soft_limit_hits.get((provider, key_id, model), 0) + 1
                        soft_limit_hits[(provider, key_id, model)] = hits
                        if hits < 3 and rest <= MAX_COOLDOWN_WAIT_SEC:
                            pending.append((provider, model, key_entry))
                        pending = self._worth_calling(pending)  # OpenRouter hết lượt là hết cho mọi model miễn phí
                        out_for = self.quota.key_out_for(quota_key)
                        if out_for > MAX_COOLDOWN_WAIT_SEC:
                            self.store.update_api_key(
                                provider, key_id, status="quota_exceeded", last_error=str(qerr)[:200],
                                quota_until=self.quota.now() + out_for,
                            )
                        else:
                            self.store.update_api_key(provider, key_id, last_error=f"{model} đang hết lượt, đã chuyển model khác.")
                    elif _is_hard_quota_error(str(qerr)):
                        self.store.update_api_key(
                            provider,
                            key_id,
                            status="quota_exceeded",
                            last_error=str(qerr)[:200],
                        )
                    else:
                        # 429 tạm thời: để key này nghỉ đúng số giây được báo và gọi key khác ngay.
                        # Key được xếp lại cuối hàng, nên chỉ phải chờ khi không còn key nào rảnh.
                        hit_key = (provider, key_id, model)
                        hits = soft_limit_hits.get(hit_key, 0) + 1
                        soft_limit_hits[hit_key] = hits
                        wait_s = _extract_retry_after_sec(str(qerr), 4.0 * hits)
                        self._start_cooldown(provider, key_id, model, wait_s)
                        if hits < 3 and wait_s <= MAX_COOLDOWN_WAIT_SEC:
                            pending.append((provider, model, key_entry))
                        self.store.update_api_key(
                            provider,
                            key_id,
                            last_error=f"Rate limit tạm thời: {str(qerr)[:160]}",
                        )
                    last_quota_err = QuotaLimitError(provider, str(qerr), key_id=key_id)
                    continue
                except TransientServerError as terr:
                    last_err = terr
                    if rotating:
                        if "(404)" in str(terr) or "(400)" in str(terr):
                            self.quota.block_until_tomorrow(quota_key, model)  # key này không có model đó
                        else:
                            self.quota.block(quota_key, model, model_quota.BUSY_SEC)
                        continue
                    # Model 503/high-demand: keep key healthy and slide to an alternate model on same provider immediately
                    for alt_model in self._same_provider_backup_models(provider, model, effective_role):
                        if others_left and not self.has_capacity(provider, key_id):
                            break
                        try:
                            await _extra()
                            text = await _attempt(provider, api_key, alt_model)
                            return text, _success(provider, key_entry, alt_model, started, rotated_from=f"{provider}/{model} (503)")
                        except Exception as alt_exc:
                            last_err = alt_exc
                            continue
                    skipped_providers.add(provider)
                    continue
                except ProviderAuthError as aerr:
                    self.store.update_api_key(
                        provider,
                        key_id,
                        status="invalid",
                        last_error=str(aerr)[:200],
                    )
                    last_err = aerr
                    pending = [a for a in pending if a[2]["id"] != key_id]
                    continue
                except ProviderQuirkError as qkerr:
                    last_err = qkerr
                    if any(a[2]["id"] == key_id and a[1] == GROQ_PLAIN_MODEL for a in pending):
                        pending = [a for a in pending if a[2]["id"] != key_id or "gpt-oss" not in a[1]]
                        continue
                    if provider == "groq" and model != GROQ_PLAIN_MODEL:
                        try:
                            await _extra()
                            text = await _attempt(provider, api_key, GROQ_PLAIN_MODEL)
                            return text, _success(provider, key_entry, GROQ_PLAIN_MODEL, started, rotated_from=f"{provider}/{model}")
                        except Exception:
                            pass
                    skipped_providers.add(provider)
                    continue
                except Exception as exc:
                    last_err = exc
                    if rotating:
                        # Mất mạng thì model nào của key cũng vậy; yêu cầu bị từ chối thì chỉ đáng thử loại model khác.
                        lost, tier = isinstance(exc, httpx.ConnectError), model_quota.tier_of(provider, model)
                        pending = [
                            a for a in pending
                            if a[2]["id"] != key_id or not (lost or model_quota.tier_of(provider, a[1]) == tier)
                        ]
                        if any(a[2]["id"] == key_id for a in pending):
                            continue
                    if auto_rotate:
                        continue
                    skipped_providers.add(provider)
                    continue

        if last_quota_err:
            raise last_quota_err
        if last_err:
            raise last_err
        raise RuntimeError(f"Không thể gọi model {primary_provider}/{primary_model}.")

    async def generate_image(
        self,
        prompt: str,
        reference_images: Optional[List[Dict[str, str]]] = None,
        aspect_ratio: str = "1:1",
    ) -> Tuple[Dict[str, Any], Dict[str, Any]]:
        """Generate or edit an image using the configured image_gen role (Gemini, Imagen, OpenAI, OpenRouter, Cloudflare)."""
        role_cfg = self.store.config.get("model_roles", {}).get("image_gen") or {
            "provider": "gemini",
            "model": "gemini-2.5-flash-image",
        }
        provider = str(role_cfg.get("provider") or "gemini")
        model = str(role_cfg.get("model") or "gemini-2.5-flash-image")
        if provider in ("pollinations", "aihorde"):
            user_keys = self.store.get_active_keys(provider)
            keys = user_keys if user_keys else [{"id": "no_key_free", "key": "0000000000" if provider == "aihorde" else ""}]
        else:
            keys = key_roles.ordered_provider_keys(self.store.config, provider) or self.store.get_active_keys(provider)
            if not keys:
                raise NoApiKeyError(
                    f"Chưa có API key nào cho provider '{provider}' (vai trò AI Tạo ảnh). Hãy mở Cài đặt, API Key để thêm key, hoặc chọn Pollinations AI / AI Horde (Miễn phí · Không cần Key)."
                )

        refs = reference_images or []
        out_dir = self.store.data_dir / "generated_images"
        out_dir.mkdir(parents=True, exist_ok=True)
        last_err: Optional[Exception] = None

        async def _call_pollinations(client_obj: httpx.AsyncClient, p_text: str, p_model: str, p_ratio: str) -> Tuple[bytes, str, str]:
            dim_map = {
                "1:1": (1024, 1024),
                "16:9": (1280, 720),
                "9:16": (720, 1280),
                "4:3": (1024, 768),
                "3:4": (768, 1024),
            }
            w, h = dim_map.get(p_ratio, (1024, 1024))
            candidates = [p_model or "flux"]
            if "turbo" not in candidates:
                candidates.append("turbo")
            last_p_err: Optional[Exception] = None
            for cand_m in candidates:
                seed = random.randint(1, 999999999)
                url = (
                    f"https://image.pollinations.ai/prompt/{quote(p_text)}"
                    f"?width={w}&height={h}&model={quote(cand_m)}&nologo=true&seed={seed}"
                )
                try:
                    r = await client_obj.get(url, headers={"User-Agent": "GlassAgent/1.0"}, follow_redirects=True, timeout=35.0)
                    if r.status_code in (402, 429, 503):
                        last_p_err = RuntimeError(f"Pollinations HTTP {r.status_code}: {r.text[:180]}")
                        break
                    if r.status_code != 200:
                        last_p_err = RuntimeError(f"Pollinations HTTP {r.status_code}: {r.text[:180]}")
                        continue
                    ctype = (r.headers.get("content-type") or "").lower()
                    if "image/" not in ctype or len(r.content) < 1024:
                        last_p_err = RuntimeError("Pollinations không trả về dữ liệu ảnh hợp lệ.")
                        continue
                    return r.content, ctype.split(";")[0].strip(), cand_m
                except Exception as pe:
                    last_p_err = pe
                    continue
            raise last_p_err or RuntimeError("Không thể kết nối tới Pollinations AI.")

        async def _call_aihorde(client_obj: httpx.AsyncClient, p_text: str, p_model: str, p_ratio: str, horde_key: str = "0000000000") -> Tuple[bytes, str, str]:
            dim_map = {
                "1:1": (512, 512),
                "16:9": (768, 448),
                "9:16": (448, 768),
                "4:3": (640, 512),
                "3:4": (512, 640),
            }
            w, h = dim_map.get(p_ratio, (512, 512))
            chosen_m = (p_model or "").strip()
            headers = {"apikey": horde_key or "0000000000", "Client-Agent": "GlassAgent:1.3.7-beta:local"}
            payload: Dict[str, Any] = {
                "prompt": p_text,
                "params": {
                    "width": w,
                    "height": h,
                    "steps": 20,
                    "n": 1,
                    "sampler_name": "k_euler_a",
                },
                "nsfw": False,
                "slow_workers": True,
                "r2": True,
            }
            if chosen_m:
                payload["models"] = [chosen_m]
            submit = await client_obj.post("https://stablehorde.net/api/v2/generate/async", headers=headers, json=payload, timeout=15.0)
            if submit.status_code not in (200, 202):
                raise RuntimeError(f"AI Horde HTTP {submit.status_code}")
            job_id = (submit.json() or {}).get("id")
            if not job_id:
                raise RuntimeError("AI Horde không trả về mã tác vụ.")
            for _ in range(15):
                await asyncio.sleep(2.0)
                chk = await client_obj.get(f"https://stablehorde.net/api/v2/generate/check/{job_id}", headers=headers, timeout=10.0)
                if chk.status_code != 200:
                    continue
                cj = chk.json() or {}
                if cj.get("faulted") or cj.get("is_possible") is False:
                    raise RuntimeError("AI Horde không thể xử lý yêu cầu này.")
                if cj.get("done"):
                    st_resp = await client_obj.get(f"https://stablehorde.net/api/v2/generate/status/{job_id}", headers=headers, timeout=15.0)
                    gens = (st_resp.json() or {}).get("generations") or []
                    if gens and gens[0].get("img"):
                        img_val = gens[0]["img"]
                        used_model = gens[0].get("model") or chosen_m or "AI Horde"
                        if img_val.startswith("http"):
                            dl = await client_obj.get(img_val, follow_redirects=True, timeout=25.0)
                            ctype = (dl.headers.get("content-type") or "").lower()
                            return dl.content, (ctype.split(";")[0].strip() if "image/" in ctype else "image/webp"), used_model
                        return base64.b64decode(img_val), "image/webp", used_model
                    break
            raise RuntimeError("AI Horde hàng đợi quá thời gian chờ.")

        async with httpx.AsyncClient(timeout=httpx.Timeout(90.0)) as client:
            pending = list(keys)
            while pending:
                key_entry = pending.pop(await self._acquire([(provider, k) for k in pending], min_interval=0.0))
                api_key = key_entry.get("key") or key_entry.get("api_key") or ""
                key_id = key_entry.get("id") or "no_key_free"
                started = time.perf_counter()
                try:
                    img_bytes: Optional[bytes] = None
                    img_mime = "image/png"
                    caption = ""

                    if provider == "gemini":
                        if "imagen" in model.lower():
                            url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:predict?key={api_key}"
                            payload = {
                                "instances": [{"prompt": prompt}],
                                "parameters": {"sampleCount": 1, "aspectRatio": aspect_ratio},
                            }
                            resp = await client.post(url, json=payload)
                            if resp.status_code != 200 and _is_quota_error(resp.status_code, resp.text):
                                raise QuotaLimitError(provider, resp.text[:260], key_id)
                            if resp.status_code != 200:
                                raise RuntimeError(f"Imagen HTTP {resp.status_code}: {resp.text[:300]}")
                            data = resp.json()
                            preds = data.get("predictions") or []
                            if preds and preds[0].get("bytesBase64Encoded"):
                                img_bytes = base64.b64decode(preds[0]["bytesBase64Encoded"])
                                img_mime = preds[0].get("mimeType") or "image/png"
                        else:
                            url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
                            parts: List[Dict[str, Any]] = []
                            for r in refs[:4]:
                                b64 = (r.get("base64") or "").strip()
                                if b64:
                                    parts.append({
                                        "inlineData": {
                                            "mimeType": r.get("mime_type") or "image/png",
                                            "data": b64,
                                        }
                                    })
                            ratio_hint = f" (Aspect ratio: {aspect_ratio})" if aspect_ratio else ""
                            parts.append({"text": f"{prompt}{ratio_hint}"})
                            gen_cfg: Dict[str, Any] = {"responseModalities": ["TEXT", "IMAGE"]}
                            ml = model.lower()
                            if aspect_ratio and ("2.5-flash-image" in ml or ml.startswith("gemini-3")):
                                # native aspect-ratio control (prompt hint alone is often ignored)
                                gen_cfg["imageConfig"] = {"aspectRatio": aspect_ratio}
                            payload = {
                                "contents": [{"role": "user", "parts": parts}],
                                "generationConfig": gen_cfg,
                            }
                            resp = await client.post(url, json=payload)
                            if resp.status_code != 200 and _is_quota_error(resp.status_code, resp.text):
                                raise QuotaLimitError(provider, resp.text[:260], key_id)
                            if resp.status_code != 200:
                                raise RuntimeError(f"Gemini Image HTTP {resp.status_code}: {resp.text[:300]}")
                            data = resp.json()
                            cands = data.get("candidates") or []
                            for c in cands:
                                for p in c.get("content", {}).get("parts", []):
                                    if isinstance(p, dict) and p.get("inlineData", {}).get("data"):
                                        img_bytes = base64.b64decode(p["inlineData"]["data"])
                                        img_mime = p["inlineData"].get("mimeType") or "image/png"
                                    elif isinstance(p, dict) and p.get("text"):
                                        caption += p["text"]

                    elif provider == "openai":
                        size_map = {
                            "1:1": "1024x1024",
                            "16:9": "1536x1024" if "gpt-image" in model else "1792x1024",
                            "9:16": "1024x1536" if "gpt-image" in model else "1024x1792",
                            "4:3": "1536x1024" if "gpt-image" in model else "1024x1024",
                            "3:4": "1024x1536" if "gpt-image" in model else "1024x1024",
                        }
                        size_val = size_map.get(aspect_ratio, "1024x1024")
                        headers = {"Authorization": f"Bearer {api_key}"}
                        if refs and "gpt-image" in model:
                            ref_b64 = refs[0].get("base64") or ""
                            ref_bytes = base64.b64decode(ref_b64)
                            files = [("image[]", (refs[0].get("name") or "ref.png", ref_bytes, refs[0].get("mime_type") or "image/png"))]
                            form = {"model": model, "prompt": prompt, "size": size_val}
                            resp = await client.post("https://api.openai.com/v1/images/edits", headers=headers, data=form, files=files)
                        else:
                            payload = {"model": model, "prompt": prompt, "size": size_val, "n": 1}
                            if "dall-e" in model:
                                payload["response_format"] = "b64_json"
                            resp = await client.post("https://api.openai.com/v1/images/generations", headers=headers, json=payload)
                        if resp.status_code != 200 and _is_quota_error(resp.status_code, resp.text):
                            raise QuotaLimitError(provider, resp.text[:260], key_id)
                        if resp.status_code != 200:
                            raise RuntimeError(f"OpenAI Image HTTP {resp.status_code}: {resp.text[:300]}")
                        data = resp.json()
                        item = (data.get("data") or [{}])[0]
                        if item.get("b64_json"):
                            img_bytes = base64.b64decode(item["b64_json"])
                        elif item.get("url"):
                            dl = await client.get(item["url"])
                            img_bytes = dl.content
                        caption = item.get("revised_prompt") or ""

                    elif provider == "openrouter":
                        content_parts: List[Dict[str, Any]] = []
                        for r in refs[:4]:
                            b64 = (r.get("base64") or "").strip()
                            if b64:
                                mime = r.get("mime_type") or "image/png"
                                content_parts.append({"type": "image_url", "image_url": {"url": f"data:{mime};base64,{b64}"}})
                        content_parts.append({"type": "text", "text": f"{prompt} (aspect ratio {aspect_ratio})"})
                        payload = {
                            "model": model,
                            "messages": [{"role": "user", "content": content_parts}],
                            "modalities": ["image", "text"],
                        }
                        resp = await client.post(
                            "https://openrouter.ai/api/v1/chat/completions",
                            headers={"Authorization": f"Bearer {api_key}"},
                            json=payload,
                        )
                        if resp.status_code != 200 and _is_quota_error(resp.status_code, resp.text):
                            raise QuotaLimitError(provider, resp.text[:260], key_id)
                        if resp.status_code != 200:
                            raise RuntimeError(f"OpenRouter Image HTTP {resp.status_code}: {resp.text[:300]}")
                        data = resp.json()
                        msg_obj = ((data.get("choices") or [{}])[0]).get("message") or {}
                        caption = msg_obj.get("content") or ""
                        imgs = msg_obj.get("images") or []
                        if imgs:
                            u = imgs[0].get("image_url", {}).get("url") or ""
                            if u.startswith("data:") and "," in u:
                                hdr, b64s = u.split(",", 1)
                                img_bytes = base64.b64decode(b64s)
                                if "jpeg" in hdr or "jpg" in hdr:
                                    img_mime = "image/jpeg"
                            elif u.startswith("http"):
                                dl = await client.get(u)
                                img_bytes = dl.content

                    elif provider == "cloudflare":
                        acc_id, token = _parse_cloudflare_key(api_key)
                        url = f"https://api.cloudflare.com/client/v4/accounts/{acc_id}/ai/run/{model}"
                        resp = await client.post(url, headers={"Authorization": f"Bearer {token}"}, json={"prompt": prompt})
                        if resp.status_code != 200 and _is_quota_error(resp.status_code, resp.text):
                            raise QuotaLimitError(provider, resp.text[:260], key_id)
                        if resp.status_code != 200:
                            raise RuntimeError(f"Cloudflare Image HTTP {resp.status_code}: {resp.text[:300]}")
                        ctype = (resp.headers.get("content-type") or "").lower()
                        if "image/" in ctype:
                            img_bytes = resp.content
                            img_mime = ctype.split(";")[0].strip()
                        else:
                            j = resp.json()
                            b64s = (j.get("result") or {}).get("image") or ""
                            if b64s:
                                img_bytes = base64.b64decode(b64s)
                                img_mime = "image/jpeg"
                    elif provider == "pollinations":
                        try:
                            img_bytes, img_mime, used_m = await _call_pollinations(client, prompt, model or "flux", aspect_ratio)
                            if refs:
                                caption = f"Đã tạo ảnh miễn phí bằng Pollinations ({used_m}). Lưu ý: Pollinations tạo trực tiếp từ mô tả chữ, chưa hỗ trợ ảnh tham chiếu."
                            else:
                                caption = f"Đã tạo ảnh miễn phí bằng Pollinations ({used_m})."
                        except Exception as poll_exc:
                            # Auto-fallback 1: AI Horde (miễn phí, không cần key)
                            try:
                                img_bytes, img_mime, horde_m = await _call_aihorde(client, prompt, "", aspect_ratio, "0000000000")
                                caption = "Pollinations đang giới hạn tốc độ miễn phí nên đã tự chuyển sang AI Horde" + (f" ({horde_m})" if horde_m and horde_m != "AI Horde" else "") + " miễn phí cho bạn."
                            except Exception:
                                # Auto-fallback 2: Gemini image model nếu người dùng đã có Gemini key đang bật
                                gem_keys = key_roles.ordered_provider_keys(self.store.config, "gemini") or self.store.get_active_keys("gemini")
                                gem_ok = False
                                gem_entry = next((k for k in gem_keys if self.has_capacity("gemini", k.get("id"))), None)
                                if gem_entry:
                                    gk = gem_entry.get("key") or gem_entry.get("api_key") or ""
                                    for gm in ("gemini-2.5-flash-image", "gemini-2.0-flash-preview-image-generation"):
                                        if not self.has_capacity("gemini", gem_entry.get("id")):
                                            break
                                        self.note_request("gemini", gem_entry.get("id"))
                                        try:
                                            g_url = f"https://generativelanguage.googleapis.com/v1beta/models/{gm}:generateContent?key={gk}"
                                            g_payload = {
                                                "contents": [{"role": "user", "parts": [{"text": f"{prompt} (Aspect ratio: {aspect_ratio})"}]}],
                                                "generationConfig": {"responseModalities": ["TEXT", "IMAGE"]},
                                            }
                                            gr = await client.post(g_url, json=g_payload, timeout=45.0)
                                            if gr.status_code == 200:
                                                for c in (gr.json().get("candidates") or []):
                                                    for p in c.get("content", {}).get("parts", []):
                                                        if isinstance(p, dict) and p.get("inlineData", {}).get("data"):
                                                            img_bytes = base64.b64decode(p["inlineData"]["data"])
                                                            img_mime = p["inlineData"].get("mimeType") or "image/png"
                                                            caption = f"Pollinations đang giới hạn tốc độ nên đã tự chuyển sang Gemini ({gm}) cho bạn."
                                                            gem_ok = True
                                                            break
                                                    if gem_ok:
                                                        break
                                            if gem_ok:
                                                break
                                        except Exception:
                                            continue
                                if not gem_ok:
                                    err_txt = str(poll_exc)
                                    if "402" in err_txt or "FREE_LIMIT" in err_txt or "429" in err_txt:
                                        raise RuntimeError("Pollinations miễn phí đang giới hạn 1 ảnh mỗi 45 giây và AI Horde đang bận. Bạn hãy đợi khoảng 30-45 giây rồi thử lại, hoặc chọn Gemini/OpenAI/Cloudflare trong Cài đặt, Model, Tạo ảnh.")
                                    if "503" in err_txt or "SERVICE_UNAVAILABLE" in err_txt:
                                        raise RuntimeError("Máy chủ Pollinations miễn phí đang quá tải tạm thời và AI Horde đang bận. Bạn hãy thử lại sau 10-20 giây hoặc đổi sang Gemini/OpenAI/Cloudflare trong Cài đặt, Model.")
                                    raise RuntimeError(f"Tạo ảnh thất bại tạm thời ({err_txt[:120]}). Bạn hãy thử lại sau ít giây.")

                    elif provider == "aihorde":
                        dim_map = {
                            "1:1": (512, 512),
                            "16:9": (768, 448),
                            "9:16": (448, 768),
                            "4:3": (640, 512),
                            "3:4": (512, 640),
                        }
                        w, h = dim_map.get(aspect_ratio, (512, 512))
                        horde_key = api_key or "0000000000"
                        chosen_model = model or "Deliberate"
                        headers = {"apikey": horde_key, "Client-Agent": "GlassAgent:1.0:local"}
                        payload = {
                            "prompt": prompt,
                            "params": {
                                "width": w,
                                "height": h,
                                "steps": 22,
                                "n": 1,
                                "sampler_name": "k_euler_a",
                            },
                            "models": [chosen_model],
                            "nsfw": False,
                            "r2": True,
                        }
                        img_url = ""
                        horde_failed = False
                        try:
                            submit = await client.post("https://stablehorde.net/api/v2/generate/async", headers=headers, json=payload, timeout=15.0)
                            if submit.status_code in (200, 202):
                                job_id = (submit.json() or {}).get("id")
                                if job_id:
                                    for _ in range(12):
                                        await asyncio.sleep(2.0)
                                        chk = await client.get(f"https://stablehorde.net/api/v2/generate/check/{job_id}", headers=headers, timeout=10.0)
                                        if chk.status_code != 200:
                                            continue
                                        cj = chk.json() or {}
                                        if cj.get("faulted") or cj.get("is_possible") is False:
                                            horde_failed = True
                                            break
                                        if cj.get("done"):
                                            st_resp = await client.get(f"https://stablehorde.net/api/v2/generate/status/{job_id}", headers=headers, timeout=15.0)
                                            gens = (st_resp.json() or {}).get("generations") or []
                                            if gens and gens[0].get("img"):
                                                img_url = gens[0]["img"]
                                            break
                                else:
                                    horde_failed = True
                            else:
                                horde_failed = True
                        except Exception:
                            horde_failed = True

                        if img_url and not horde_failed:
                            if img_url.startswith("http"):
                                dl = await client.get(img_url, follow_redirects=True, timeout=25.0)
                                img_bytes = dl.content
                                ctype = (dl.headers.get("content-type") or "").lower()
                                img_mime = ctype.split(";")[0].strip() if "image/" in ctype else "image/webp"
                            else:
                                img_bytes = base64.b64decode(img_url)
                                img_mime = "image/webp"
                            caption = f"Đã tạo ảnh miễn phí qua AI Horde ({chosen_model})."
                        else:
                            # Seamless fast fallback to Pollinations AI so user never waits endlessly on AI Horde queue
                            img_bytes, img_mime, used_m = await _call_pollinations(client, prompt, "flux", aspect_ratio)
                            caption = f"AI Horde đang đông hàng đợi nên đã tự chuyển sang Pollinations ({used_m}) miễn phí để tạo nhanh cho bạn."

                    else:
                        raise RuntimeError(
                            f"Provider '{provider}' chưa hỗ trợ tạo ảnh trực tiếp. Hãy chọn Pollinations AI, AI Horde (Miễn phí không cần Key) hoặc Gemini, OpenAI, OpenRouter, Cloudflare trong Cài đặt, Model, Tạo ảnh."
                        )

                    if not img_bytes:
                        model_note = f" Model phản hồi: “{caption.strip()[:160]}”" if caption.strip() else ""
                        raise RuntimeError(
                            f"Model {provider}/{model} không trả về dữ liệu ảnh.{model_note} Hãy thử diễn đạt lại mô tả hoặc chọn model tạo ảnh chuyên dụng (ví dụ: gemini-2.5-flash-image, imagen-4.0-generate-001 hoặc gpt-image-1)."
                        )

                    ext = "jpg" if "jpeg" in img_mime else ("webp" if "webp" in img_mime else "png")
                    fname = f"glass_img_{int(time.time())}_{uuid.uuid4().hex[:6]}.{ext}"
                    fpath = out_dir / fname
                    fpath.write_bytes(img_bytes)
                    data_url = f"data:{img_mime};base64,{base64.b64encode(img_bytes).decode('ascii')}"
                    latency_ms = int((time.perf_counter() - started) * 1000)
                    self.store.update_api_key(provider, key_id, status="ok", last_latency_ms=latency_ms, last_error="")
                    self.store.record_api_usage(provider, key_id, model, kind="image_gen")
                    return (
                        {
                            "data_url": data_url,
                            "file_path": str(fpath),
                            "file_name": fname,
                            "mime_type": img_mime,
                            "aspect_ratio": aspect_ratio,
                            "caption": caption.strip(),
                        },
                        {
                            "provider": provider,
                            "model": model,
                            "key_id": key_id,
                            "latency_ms": latency_ms,
                        },
                    )
                except QuotaLimitError as qerr:
                    if provider not in model_quota.AUTO:  # các hãng này: hết lượt vẽ thì key vẫn trò chuyện được
                        self.store.update_api_key(provider, key_id, status="quota_exceeded", last_error=str(qerr)[:200])
                    last_err = qerr
                    continue
                except Exception as exc:
                    last_err = exc
                    continue

        if last_err:
            raise last_err
        raise RuntimeError(f"Không thể tạo ảnh bằng {provider}/{model}.")

