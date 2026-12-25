from __future__ import annotations

import json
from datetime import datetime, timedelta
import os
import time
import uuid
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

import model_quota
import secret_box


def get_data_dir() -> Path:
    appdata = os.environ.get("APPDATA")
    if appdata:
        base = Path(appdata) / "GlassAgent"
    else:
        base = Path.home() / ".glass-agent"
    base.mkdir(parents=True, exist_ok=True)
    return base


def _atomic_write_json(path: Path, payload: Any) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, path)


# Quá số này thì mục cũ nhất bị bỏ; đủ lớn để không ai mất quy trình hay ghi nhớ mà không biết.
MAX_ITEMS = 1000


def _with_keys(cfg: Dict[str, Any], change: Callable[[str], str]) -> Dict[str, Any]:
    """Bản sao cấu hình, mỗi API key được đổi qua `change` (khóa trước khi ghi, mở sau khi đọc)."""
    providers = {}
    for name, data in (cfg.get("providers") or {}).items():
        if isinstance(data, dict) and isinstance(data.get("keys"), list):
            data = {**data, "keys": [{**k, "key": change(str(k["key"]))} if isinstance(k, dict) and k.get("key") else k for k in data["keys"]]}
        providers[name] = data
    return {**cfg, "providers": providers}


# (provider, retired model id) -> current replacement
DEPRECATED_MODEL_MAP: Dict[tuple, str] = {
    ("groq", "qwen-qwq-32b"): "openai/gpt-oss-120b",
    ("groq", "deepseek-r1-distill-llama-70b"): "openai/gpt-oss-120b",
    ("groq", "gemma2-9b-it"): "openai/gpt-oss-20b",
    ("groq", "llama3-70b-8192"): "openai/gpt-oss-120b",
    ("groq", "llama3-8b-8192"): "openai/gpt-oss-20b",
    ("groq", "llama-3.3-70b-versatile"): "openai/gpt-oss-120b",
    ("groq", "llama-3.1-8b-instant"): "openai/gpt-oss-20b",
    ("groq", "meta-llama/llama-4-scout-17b-16e-instruct"): "qwen/qwen3.8-27b",
    ("anthropic", "claude-3-5-haiku-20241022"): "claude-haiku-5-5",
    ("anthropic", "claude-3-5-haiku-latest"): "claude-haiku-5-5",
    ("anthropic", "claude-sonnet-4-20250514"): "claude-sonnet-5-6",
    ("anthropic", "claude-sonnet-4-0"): "claude-sonnet-5-6",
    ("anthropic", "claude-sonnet-4-5"): "claude-sonnet-5-6",
    ("anthropic", "claude-opus-4-1"): "claude-opus-5-6",
    ("deepseek", "deepseek-chat"): "deepseek-flash",
    ("deepseek", "deepseek-reasoner"): "deepseek-flash",
    ("gemini", "gemini-2.0-flash"): "gemini-2.5-flash",
    ("gemini", "gemini-2.0-flash-exp-image-generation"): "gemini-2.5-flash-image",
    ("gemini", "gemini-2.0-flash-preview-image-generation"): "gemini-2.5-flash-image",
    ("gemini", "gemini-2.5-flash-image-preview"): "gemini-2.5-flash-image",
    ("gemini", "imagen-3.0-generate-002"): "imagen-4.0-generate-001",
}

FREE_MODELS = {p: [m.id for m in model_quota.models_of(p)] for p in model_quota.AUTO}

DEFAULT_CONFIG: Dict[str, Any] = {
    "providers": {
        "gemini": {
            "label": "Google Gemini",
            "keys": [],
            "cached_models": [*FREE_MODELS["gemini"], "gemini-2.5-flash-image", "imagen-4.0-generate-001"],
            "free_models": list(FREE_MODELS["gemini"]),
        },
        "groq": {
            "label": "Groq",
            "keys": [],
            "cached_models": list(FREE_MODELS["groq"]),
            "free_models": list(FREE_MODELS["groq"]),
        },
        "anthropic": {
            "label": "Anthropic Claude",
            "keys": [],
            "cached_models": [
                "claude-sonnet-5-6",
                "claude-haiku-5-5",
                "claude-opus-5-6",
            ],
        },
        "openai": {
            "label": "OpenAI",
            "keys": [],
            "cached_models": [
                "gpt-4.1",
                "gpt-4o",
                "gpt-4o-mini",
                "gpt-image-1",
                "dall-e-3",
            ],
        },
        "deepseek": {
            "label": "DeepSeek",
            "keys": [],
            "cached_models": [
                "deepseek-flash",
                "deepseek-v4-pro",
            ],
        },
        "mistral": {
            "label": "Mistral Studio",
            "keys": [],
            "cached_models": [
                "mistral-small-latest",
                "mistral-large-latest",
                "pixtral-large-latest",
                "codestral-latest",
            ],
            "free_models": [
                "mistral-small-latest",
                "codestral-latest",
            ],
        },
        "openrouter": {
            "label": "OpenRouter",
            "keys": [],
            "cached_models": [
                *FREE_MODELS["openrouter"],
                "google/gemini-2.5-flash",
                "anthropic/claude-sonnet-4",
                "openai/gpt-4o-mini",
            ],
            "free_models": list(FREE_MODELS["openrouter"]),
        },
        "cloudflare": {
            "label": "Cloudflare Workers AI",
            "keys": [],
            "cached_models": [
                "@cf/meta/llama-3.3-70b-instruct-fp8-fast",
                "@cf/meta/llama-3.2-11b-vision-instruct",
                "@cf/qwen/qwen2.5-coder-32b-instruct",
                "@cf/deepseek-ai/deepseek-r1-distill-qwen-32b",
                "@cf/black-forest-labs/flux-1-schnell",
            ],
            "free_models": [
                "@cf/meta/llama-3.3-70b-instruct-fp8-fast",
                "@cf/meta/llama-3.2-11b-vision-instruct",
                "@cf/qwen/qwen2.5-coder-32b-instruct",
                "@cf/deepseek-ai/deepseek-r1-distill-qwen-32b",
            ],
        },
        "pollinations": {
            "label": "Pollinations AI (Miễn phí · Không cần Key)",
            "no_key_required": True,
            "keys": [],
            "cached_models": [
                "flux",
                "turbo",
                "flux-realism",
                "flux-anime",
                "flux-3d",
            ],
            "free_models": [
                "flux",
                "turbo",
                "flux-realism",
                "flux-anime",
                "flux-3d",
            ],
        },
        "aihorde": {
            "label": "AI Horde (Miễn phí · Không cần Key)",
            "no_key_required": True,
            "keys": [],
            "cached_models": [
                "Deliberate",
                "DreamShaper",
                "majicMIX realistic",
            ],
            "free_models": [
                "Deliberate",
                "DreamShaper",
                "majicMIX realistic",
            ],
        },
    },
    "model_roles": {
        "chat": {
            "provider": "groq",
            "model": "groq-auto",
        },
        "search": {
            "provider": "gemini",
            "model": "gemini-auto",
        },
        "thinking": {
            "provider": "gemini",
            "model": "gemini-auto",
        },
        "coder": {
            "provider": "gemini",
            "model": "gemini-auto",
        },
        "coordinator": {
            "provider": "groq",
            "model": "groq-auto",
        },
        "vision": {
            "provider": "gemini",
            "model": "gemini-auto",
        },
        "image_gen": {
            "provider": "gemini",
            "model": "gemini-2.5-flash-image",
        },
    },
    "settings": {
        "default_time_limit_sec": 300,
        "autonomy_mode": "approve_each",  # "approve_each" | "full_auto"
        # Tầng Cam (gửi, đăng, xóa, đặt mua, chạy lệnh): hỏi trước cả khi đang để Tự động
        "orange_ask": True,
        # Lumi hỏi lại trước khi chạy lệnh nhanh: "auto" (khi dễ nhầm) | "always" | "off" (chỉ hỏi việc Tầng Cam)
        "local_confirm": "auto",
        "auto_pause_on_quota": True,
        "auto_rotate_until_done": True,
        "auto_minimize_to_pill": True,
        "kill_switch_hotkey": "Ctrl+Alt+K",
        "step_delay_ms": 500,
        "max_steps": 60,
        # Smart Stop: Agent tự tạm dừng khi pin dưới 20%, mất mạng, gặp Captcha; đủ số bước thì hỏi trước khi dừng hẳn
        "smart_stop_battery": True,
        "smart_stop_network": True,
        "smart_stop_captcha": True,
        "smart_stop_target": False,
        "smart_stop_mouse": True,  # người dùng di chuột lúc Agent đang điều khiển máy thì nhường ngay
        "computer_use_priority": "pure_computer_use",
        "app_mode": "basic",
        "ai_profile": "thorough",
        "user_name": "",
        "theme_pack": "lumi",  # chỉ còn Lumi; giao diện cũ lưu ở nhánh archive/classic-ui
        "lumi_look": "light",  # "light" | "liquid" | "dark"
        "lumi_wallpaper": "white",
        "lumi_wallpaper_auto": "off",  # "off" | "time" (4 khung giờ) | "mode" (theo chế độ làm việc)
        "lumi_eyes": "auto",  # "auto" | "white" | "black"
        "lumi_gaze": True,  # mắt nhìn theo con trỏ chuột
        "lumi_saver": False,  # Lumi vẽ 24 hình mỗi giây để đỡ tốn pin
        # Địa chỉ để chỉ đường, chỉ nằm trên máy này
        "home_address": "",
        "work_address": "",
        "app_lock": False,  # hỏi Windows Hello trước khi hiện nội dung
        "shot_format": "png",  # "png" | "jpg", ảnh chụp màn hình bằng lệnh tại máy
        "mini_note": "",  # dòng chữ ghim trên Mini-Bar
        "work_app": "",  # app mở cùng lệnh "bắt đầu ngày mới"
        "notify_done": True,
        "glass_opacity": 100,
        "glass_blur": 14,
        "glass_prismatic_rim": True,
        "glass_always_on_top": False,
        "glass_sound": True,
        "sound_timbre": "glass",  # "glass" | "water" | "minimal"
        "sound_volume": 75,
        "music_volume": 62,
        "intro_on_open": True,
        "tour_done": False,
        "key_roles_enabled": False,
        "coordinator_key": "",
        # Số lần gọi mỗi phút, 0 = không giới hạn. subagents: 5 ô {key, model, rpm}, key rỗng = tự động
        "coordinator_rpm": 0,
        "reserve_rpm": 0,
        "subagents": [],
    },
    "always_allowed_actions": [],
    "mcp_servers": [],
}


class ConfigStore:
    def __init__(self) -> None:
        self.data_dir = get_data_dir()
        self.config_path = self.data_dir / "config.json"
        self.sessions_path = self.data_dir / "sessions.json"
        self.playbooks_path = self.data_dir / "playbooks.json"
        self.memories_path = self.data_dir / "memories.json"
        self.schedules_path = self.data_dir / "schedules.json"
        self.usage_path = self.data_dir / "usage_stats.json"
        self._config = self._load_config()
        self._sessions = self._load_sessions()

    def _deep_merge(self, base: Dict[str, Any], override: Dict[str, Any]) -> Dict[str, Any]:
        result = dict(base)
        for k, v in override.items():
            if isinstance(v, dict) and isinstance(result.get(k), dict):
                result[k] = self._deep_merge(result[k], v)
            else:
                result[k] = v
        return result

    def _load_config(self) -> Dict[str, Any]:
        if self.config_path.exists():
            try:
                raw = json.loads(self.config_path.read_text(encoding="utf-8"))
                merged = self._deep_merge(DEFAULT_CONFIG, _with_keys(raw, secret_box.unlock))
                if self._migrate_config(merged) or self._has_open_key(raw):
                    try:
                        _atomic_write_json(self.config_path, _with_keys(merged, secret_box.lock))
                    except Exception:
                        pass
                return merged
            except Exception:
                # keep a copy of the unreadable file instead of silently losing the user's keys
                try:
                    backup = self.config_path.with_suffix(f".broken-{int(time.time())}.json")
                    os.replace(self.config_path, backup)
                except Exception:
                    pass
        cfg = json.loads(json.dumps(DEFAULT_CONFIG))
        _atomic_write_json(self.config_path, cfg)
        return cfg

    @staticmethod
    def _has_open_key(raw: Dict[str, Any]) -> bool:
        """Tệp của bản cũ còn API key chữ thường, cần ghi lại ngay cho kín."""
        found: List[str] = []
        _with_keys(raw, lambda key: found.append(key) or key)  # type: ignore[func-returns-value]
        return secret_box.available() and any(not secret_box.locked(key) for key in found)

    @staticmethod
    def _migrate_config(cfg: Dict[str, Any]) -> bool:
        """Replace model ids that providers have shut down so old configs keep working."""
        changed = False
        for role_name, role in (cfg.get("model_roles") or {}).items():
            if not isinstance(role, dict):
                continue
            key = (role.get("provider"), role.get("model"))
            if key in DEPRECATED_MODEL_MAP:
                role["model"] = DEPRECATED_MODEL_MAP[key]
                changed = True
            # Bản cũ ghim sẵn một model và model vừa thử key; người dùng chưa tự chọn thì để Lumi xoay model.
            auto = model_quota.AUTO.get(str(role.get("provider")))
            if auto and not role.get("user_overridden") and role_name != "image_gen" and role.get("model") != auto:
                role["model"] = auto
                changed = True
        for prov in model_quota.AUTO:
            pdata = (cfg.get("providers") or {}).get(prov) or {}
            for item in pdata.get("keys") or []:
                # Bản cũ khóa cả key khi chỉ một model hết lượt.
                if item.get("status") == "quota_exceeded" and not item.get("quota_until"):
                    item["status"] = "untested"
                    changed = True
            if prov == "openrouter" and pdata.get("free_models") == ["meta-llama/llama-3.3-70b-instruct:free"]:
                pdata["free_models"] = list(FREE_MODELS[prov])  # danh sách cài sẵn của bản cũ, chưa tải từ hãng
                changed = True
        for prov, pdata in (cfg.get("providers") or {}).items():
            if not isinstance(pdata, dict):
                continue
            tested = DEPRECATED_MODEL_MAP.get((prov, pdata.get("tested_model")))
            if tested:
                pdata["tested_model"] = tested
                changed = True
            for field in ("cached_models", "free_models"):
                lst = pdata.get(field)
                if isinstance(lst, list):
                    new_lst = []
                    for m in lst:
                        rep_m = DEPRECATED_MODEL_MAP.get((prov, m), m)
                        if rep_m not in new_lst:
                            new_lst.append(rep_m)
                    if new_lst != lst:
                        pdata[field] = new_lst
                        changed = True
        settings = cfg.get("settings") or {}
        for slot in settings.get("subagents") or []:
            if isinstance(slot, dict):
                renamed = DEPRECATED_MODEL_MAP.get((str(slot.get("key") or "").split(":")[0], slot.get("model")))
                if renamed:
                    slot["model"] = renamed
                    changed = True
        if settings.get("autonomy_mode") not in ("full_auto", "approve_each"):
            settings["autonomy_mode"] = "approve_each"
            changed = True
        # Giao diện Cổ điển và Studio đã gỡ khỏi bản chính, cấu hình cũ chuyển sang Lumi
        if settings.get("theme_pack") != "lumi":
            settings["theme_pack"] = "lumi"
            changed = True
        return changed

    def save(self) -> None:
        _atomic_write_json(self.config_path, _with_keys(self._config, secret_box.lock))

    @property
    def config(self) -> Dict[str, Any]:
        return self._config

    def get_public_config(self) -> Dict[str, Any]:
        cfg = json.loads(json.dumps(self._config))
        for prov_data in cfg["providers"].values():
            for item in prov_data.get("keys", []):
                raw_key = item.get("key", "")
                if len(raw_key) > 10:
                    item["masked_key"] = f"{raw_key[:6]}...{raw_key[-4:]}"
                elif raw_key:
                    item["masked_key"] = "***"
                else:
                    item["masked_key"] = ""
                item.pop("key", None)
        return cfg

    # --- API Key management ---
    def add_api_key(self, provider: str, label: str, api_key: str) -> Dict[str, Any]:
        if provider not in self._config["providers"]:
            raise ValueError(f"Unsupported provider: {provider}")
        cleaned_key = api_key.strip()
        if not cleaned_key:
            raise ValueError("API key không được để trống.")
        entry = {
            "id": str(uuid.uuid4())[:8],
            "label": label.strip() or f"{provider.upper()} Key",
            "key": cleaned_key,
            "enabled": True,
            "status": "untested",
            "billing_tier": "auto",
            "last_latency_ms": None,
            "last_error": None,
            "created_at": int(time.time()),
        }
        self._config["providers"][provider]["keys"].append(entry)
        self.save()
        return entry

    def update_api_key(
        self,
        provider: str,
        key_id: str,
        *,
        enabled: Optional[bool] = None,
        label: Optional[str] = None,
        api_key: Optional[str] = None,
        status: Optional[str] = None,
        billing_tier: Optional[str] = None,
        last_latency_ms: Optional[int] = None,
        last_error: Optional[str] = None,
        quota_until: Optional[float] = None,
    ) -> Optional[Dict[str, Any]]:
        keys = self._config["providers"].get(provider, {}).get("keys", [])
        for item in keys:
            if item["id"] == key_id:
                if enabled is not None:
                    item["enabled"] = enabled
                if label is not None:
                    item["label"] = label
                if api_key is not None and api_key.strip():
                    item["key"] = api_key.strip()
                    item["status"] = "untested"
                    item["last_error"] = ""
                if status is not None:
                    item["status"] = status
                if billing_tier in ("auto", "free", "paid"):
                    item["billing_tier"] = billing_tier
                if last_latency_ms is not None:
                    item["last_latency_ms"] = last_latency_ms
                if last_error is not None:
                    item["last_error"] = last_error
                if quota_until is not None:
                    item["quota_until"] = quota_until
                self.save()
                return item
        return None

    def delete_api_key(self, provider: str, key_id: str) -> bool:
        keys = self._config["providers"].get(provider, {}).get("keys", [])
        new_keys = [k for k in keys if k["id"] != key_id]
        if len(new_keys) != len(keys):
            self._config["providers"][provider]["keys"] = new_keys
            self.save()
            return True
        return False

    def get_active_keys(self, provider: str) -> List[Dict[str, Any]]:
        keys = self._config["providers"].get(provider, {}).get("keys", [])
        active = [k for k in keys if k.get("enabled") and k.get("key")]
        # Prefer healthy/untested keys before previously quota-exhausted keys
        return sorted(active, key=lambda k: 1 if k.get("status") == "quota_exceeded" else 0)

    def get_enabled_keys(self, provider: str) -> List[Dict[str, Any]]:
        return self.get_active_keys(provider)

    def reset_quota_statuses(self) -> None:
        changed = False
        for prov_data in self._config["providers"].values():
            for item in prov_data.get("keys", []):
                if item.get("status") == "quota_exceeded":
                    item["status"] = "untested"
                    item["last_error"] = ""
                    changed = True
        if changed:
            self.save()

    def get_key_by_id(self, provider: str, key_id: str) -> Optional[Dict[str, Any]]:
        keys = self._config["providers"].get(provider, {}).get("keys", [])
        for k in keys:
            if k["id"] == key_id:
                return k
        return None

    def set_cached_models(
        self,
        provider: str,
        models: List[str],
        free_models: Optional[List[str]] = None,
    ) -> None:
        if provider in self._config["providers"] and models:
            self._config["providers"][provider]["cached_models"] = models
            if free_models is not None:
                self._config["providers"][provider]["free_models"] = free_models
            self.save()

    def set_tested_model(self, provider: str, model: str) -> List[str]:
        """Save the verified tested model for a provider and sync it to all non-overridden roles using that provider."""
        clean_model = (model or "").strip()
        if not clean_model or provider not in self._config["providers"]:
            return []
        self._config["providers"][provider]["tested_model"] = clean_model
        is_image_model = any(tok in clean_model.lower() for tok in ("image", "imagen", "flux", "sdxl", "diffusion", "dall-e"))
        is_text_model = not is_image_model and not any(
            tok in clean_model.lower() for tok in ("tts", "audio", "embed", "whisper", "veo")
        )
        synced: List[str] = []
        for role_name, role_cfg in self._config.get("model_roles", {}).items():
            if not isinstance(role_cfg, dict):
                continue
            if role_name == "image_gen" and not is_image_model:
                continue
            if role_name != "image_gen" and not is_text_model:
                continue
            # text-only providers (Groq, DeepSeek, Mistral…) cannot be handed screenshots
            if role_name == "vision" and provider not in ("gemini", "openai", "anthropic"):
                continue
            if provider in model_quota.AUTO and role_name != "image_gen":
                continue  # các hãng này tự xoay model, không ghim vào model vừa thử
            if role_cfg.get("provider") == provider and not role_cfg.get("user_overridden"):
                role_cfg["model"] = clean_model
                synced.append(role_name)
        self.save()
        return synced

    def update_model_roles(self, roles: Dict[str, Any], mark_user_overridden: bool = True) -> None:
        patched: Dict[str, Any] = {}
        for role_name, role_val in (roles or {}).items():
            if isinstance(role_val, dict):
                item = dict(role_val)
                if mark_user_overridden:
                    item["user_overridden"] = True
                patched[role_name] = item
            else:
                patched[role_name] = role_val
        self._config["model_roles"] = self._deep_merge(self._config["model_roles"], patched)
        self.save()

    def update_settings(self, settings: Dict[str, Any]) -> None:
        self._config["settings"] = self._deep_merge(self._config["settings"], settings)
        self.save()

    def add_always_allowed(self, action_type: str) -> None:
        allowed = self._config.setdefault("always_allowed_actions", [])
        if action_type not in allowed:
            allowed.append(action_type)
            self.save()

    def remove_always_allowed(self, action_type: str) -> None:
        allowed = self._config.setdefault("always_allowed_actions", [])
        if action_type in allowed:
            allowed.remove(action_type)
            self.save()

    def set_mcp_servers(self, servers: List[Dict[str, Any]]) -> None:
        self._config["mcp_servers"] = servers
        self.save()

    # --- Chat Sessions ---
    def _load_sessions(self) -> List[Dict[str, Any]]:
        if self.sessions_path.exists():
            try:
                data = json.loads(self.sessions_path.read_text(encoding="utf-8"))
                if isinstance(data, list):
                    if self._shrink_session_images(data):
                        try:
                            _atomic_write_json(self.sessions_path, data)
                        except Exception:
                            pass
                    return data
            except Exception:
                try:
                    backup = self.sessions_path.with_suffix(f".broken-{int(time.time())}.json")
                    os.replace(self.sessions_path, backup)
                except Exception:
                    pass
        return []

    def _shrink_session_images(self, sessions: List[Dict[str, Any]]) -> bool:
        """Older versions stored every generated image as base64 inside sessions.json (MBs per image).
        Replace it with a gallery URL when the image file still exists -> much faster saves/loads."""
        gallery = self.data_dir / "generated_images"
        changed = False
        for sess in sessions:
            for msg in sess.get("messages") or []:
                gi = msg.get("generated_image") if isinstance(msg, dict) else None
                if not isinstance(gi, dict) or not gi.get("data_url"):
                    continue
                fname = gi.get("file_name") or ""
                if fname and (gallery / fname).is_file():
                    gi.pop("data_url", None)
                    gi["url"] = f"/api/gallery/file/{fname}"
                    changed = True
        return changed

    def _save_sessions(self) -> None:
        _atomic_write_json(self.sessions_path, self._sessions)

    def list_sessions(self) -> List[Dict[str, Any]]:
        return sorted(
            self._sessions,
            key=lambda s: (1 if s.get("pinned") else 0, s.get("updated_at", 0)),
            reverse=True,
        )

    def create_session(self, title: str = "Phiên mới", temp: bool = False) -> Dict[str, Any]:
        """`temp`: phiên tạm, bị xóa lúc đóng app và không nằm trong bản sao lưu."""
        now = int(time.time())
        session = {
            "id": str(uuid.uuid4())[:10],
            "title": title,
            "created_at": now,
            "updated_at": now,
            "messages": [],
            **({"temp": True} if temp else {}),
        }
        self._sessions.append(session)
        self._save_sessions()
        return session

    def get_session(self, session_id: str) -> Optional[Dict[str, Any]]:
        for s in self._sessions:
            if s["id"] == session_id:
                return s
        return None

    def append_message(self, session_id: str, message: Dict[str, Any]) -> None:
        session = self.get_session(session_id)
        if not session:
            session = self.create_session()
        clean_msg = dict(message)
        gen_img = clean_msg.get("generated_image")
        if isinstance(gen_img, dict) and gen_img.get("url"):
            trimmed = {k: v for k, v in gen_img.items() if k not in ("data_url", "base64", "b64", "image_base64")}
            clean_msg["generated_image"] = trimmed
        session["messages"].append(clean_msg)
        session["updated_at"] = int(time.time())
        if session["title"] in ("Phiên mới", "Phiên làm việc mới") and message.get("role") == "user":
            text = (message.get("content") or "").strip()
            if text:
                session["title"] = text[:42] + ("..." if len(text) > 42 else "")
        self._save_sessions()

    def take_back(self, session_id: str, text: str) -> None:
        """Rút lại câu vừa ghi của người dùng, khi việc được chuyển cho phần khác tự ghi lại."""
        session = self.get_session(session_id)
        if session and session["messages"] and (session["messages"][-1].get("role"), session["messages"][-1].get("content")) == ("user", text):
            session["messages"].pop()

    def set_session_mode(self, session_id: str, mode: str) -> None:
        """Chế độ của lượt chạy gần nhất, để lọc danh sách phiên. Lưu xuống đĩa cùng tin nhắn kế tiếp."""
        session = self.get_session(session_id)
        if session:
            session["mode"] = mode

    def set_session_memo(self, session_id: str, memo: str, until: float) -> None:
        """Tóm tắt phần trò chuyện cũ, tới hết tin gửi lúc `until`. Lưu xuống đĩa cùng tin nhắn kế tiếp."""
        session = self.get_session(session_id)
        if session:
            session.update(memo=memo, memo_until=until)

    def update_session(
        self,
        session_id: str,
        *,
        title: Optional[str] = None,
        pinned: Optional[bool] = None,
    ) -> Optional[Dict[str, Any]]:
        session = self.get_session(session_id)
        if not session:
            return None
        if title is not None:
            clean_title = str(title).strip()
            if clean_title:
                session["title"] = clean_title[:80]
        if pinned is not None:
            session["pinned"] = bool(pinned)
        session["updated_at"] = int(time.time())
        self._save_sessions()
        return session

    def compact_session_messages(
        self,
        session_id: str,
        summary_text: str,
        keep_recent: int = 4,
    ) -> Optional[Dict[str, Any]]:
        session = self.get_session(session_id)
        if not session:
            return None
        msgs = session.get("messages") or []
        before_count = len(msgs)
        if before_count <= keep_recent:
            return {
                "compacted": False,
                "before_count": before_count,
                "after_count": before_count,
                "summary": "",
            }
        kept = msgs[-keep_recent:] if keep_recent > 0 else []
        summary_msg = {
            "role": "assistant",
            "agentName": "Nén ngữ cảnh",
            "content": f"[Tóm tắt ngữ cảnh các lượt trước — đã nén {before_count - len(kept)} tin nhắn]\n{summary_text.strip()}",
            "ts": time.time(),
            "is_compact_summary": True,
        }
        session["messages"] = [summary_msg] + kept
        session["updated_at"] = int(time.time())
        self._save_sessions()
        return {
            "compacted": True,
            "before_count": before_count,
            "after_count": len(session["messages"]),
            "summary": summary_text.strip(),
        }

    def delete_session(self, session_id: str) -> bool:
        before = len(self._sessions)
        self._sessions = [s for s in self._sessions if s["id"] != session_id]
        if len(self._sessions) != before:
            self._save_sessions()
            return True
        return False

    def drop_temp_sessions(self) -> List[str]:
        """Xóa các phiên tạm, trả về mã của chúng để xóa nốt nhật ký."""
        gone = [s["id"] for s in self._sessions if s.get("temp")]
        if gone:
            self._sessions = [s for s in self._sessions if not s.get("temp")]
            self._save_sessions()
        return gone

    # ---- Adaptive Playbooks (AI-authored reusable workflows) ----
    def _load_playbooks(self) -> List[Dict[str, Any]]:
        if self.playbooks_path.exists():
            try:
                data = json.loads(self.playbooks_path.read_text(encoding="utf-8"))
                if isinstance(data, list):
                    return data
            except Exception:
                pass
        return []

    def _save_playbooks(self, items: List[Dict[str, Any]]) -> None:
        _atomic_write_json(self.playbooks_path, items[:MAX_ITEMS])

    def list_playbooks(self) -> List[Dict[str, Any]]:
        return self._load_playbooks()

    def find_relevant_playbooks(self, query: str, limit: int = 3) -> List[Dict[str, Any]]:
        q_words = {w.lower() for w in query.split() if len(w) >= 2}
        if not q_words:
            return []
        scored = []
        for pb in self._load_playbooks():
            if pb.get("platform") == "android":
                continue  # Kĩ Năng điện thoại: Agent PC không tự chạy được
            haystack = " ".join([
                str(pb.get("title", "")),
                " ".join(pb.get("keywords", [])),
                " ".join(pb.get("steps", [])),
            ]).lower()
            score = sum(1 for w in q_words if w in haystack)
            if score > 0:
                scored.append((score, pb))
        scored.sort(key=lambda x: x[0], reverse=True)
        return [item[1] for item in scored[:limit]]

    def save_playbook(
        self,
        title: str,
        keywords: List[str],
        preferred_mode: str,
        steps: List[str],
        fallback_notes: str = "",
        prompt_template: str = "",
        source: str = "learned",
    ) -> Dict[str, Any]:
        items = self._load_playbooks()
        clean_title = title.strip()[:80] or "Quy trình tự động"
        # Update existing playbook with same title if present
        for pb in items:
            if pb.get("title", "").lower() == clean_title.lower():
                pb["keywords"] = keywords[:10]
                pb["preferred_mode"] = preferred_mode
                pb["steps"] = steps[:8]
                pb["fallback_notes"] = fallback_notes[:400]
                if prompt_template:
                    pb["prompt_template"] = prompt_template[:1200]
                pb["source"] = source
                pb["updated_at"] = time.time()
                self._save_playbooks(items)
                return pb
        new_pb = {
            "id": str(uuid.uuid4())[:8],
            "title": clean_title,
            "keywords": keywords[:10],
            "preferred_mode": preferred_mode,
            "steps": steps[:8],
            "fallback_notes": fallback_notes[:400],
            "prompt_template": prompt_template[:1200],
            "source": source,
            "created_at": time.time(),
            "updated_at": time.time(),
        }
        items.insert(0, new_pb)
        self._save_playbooks(items)
        return new_pb

    def upsert_playbook(self, pb: Dict[str, Any]) -> Dict[str, Any]:
        """Ghi playbook nguyên khối theo id (dùng cho đồng bộ Kĩ Năng Android)."""
        items = self._load_playbooks()
        for i, cur in enumerate(items):
            if cur.get("id") == pb.get("id"):
                merged = {**cur, **pb}
                items[i] = merged
                self._save_playbooks(items)
                return merged
        new_pb = {"created_at": time.time(), **pb}
        items.insert(0, new_pb)
        self._save_playbooks(items)
        return new_pb

    def delete_playbook(self, playbook_id: str) -> bool:
        items = self._load_playbooks()
        next_items = [pb for pb in items if pb.get("id") != playbook_id]
        if len(next_items) != len(items):
            self._save_playbooks(next_items)
            return True
        return False


    # ---- Persistent Agent Memory ----
    def _load_memories(self) -> List[Dict[str, Any]]:
        if self.memories_path.exists():
            try:
                data = json.loads(self.memories_path.read_text(encoding="utf-8"))
                if isinstance(data, list):
                    return data
            except Exception:
                pass
        return []

    def _save_memories(self, items: List[Dict[str, Any]]) -> None:
        _atomic_write_json(self.memories_path, items[:MAX_ITEMS])

    def list_memories(self) -> List[Dict[str, Any]]:
        return self._load_memories()

    def add_memory(self, category: str, content: str, source: str = "manual") -> Dict[str, Any]:
        clean = content.strip()
        if not clean:
            raise ValueError("Nội dung bộ nhớ không được để trống.")
        items = self._load_memories()
        for existing in items:
            if existing.get("content", "").strip().lower() == clean.lower():
                existing["category"] = category or existing.get("category", "preference")
                existing["updated_at"] = time.time()
                self._save_memories(items)
                return existing
        entry = {
            "id": str(uuid.uuid4())[:8],
            "category": category if category in ("preference", "site_note", "fact") else "preference",
            "content": clean,
            "source": source,
            "created_at": time.time(),
            "updated_at": time.time(),
        }
        items.insert(0, entry)
        self._save_memories(items)
        return entry

    def delete_memory(self, memory_id: str) -> bool:
        items = self._load_memories()
        new_items = [m for m in items if m.get("id") != memory_id]
        if len(new_items) != len(items):
            self._save_memories(new_items)
            return True
        return False

    def find_relevant_memories(self, query: str, limit: int = 6) -> List[Dict[str, Any]]:
        items = self._load_memories()
        if not items:
            return []
        prefs = [m for m in items if m.get("category") == "preference"]
        others = [m for m in items if m.get("category") != "preference"]
        q_words = {w.lower() for w in query.split() if len(w) >= 2}
        scored = []
        for m in others:
            text_l = m.get("content", "").lower()
            score = sum(1 for w in q_words if w in text_l)
            if score > 0:
                scored.append((score, m))
        scored.sort(key=lambda x: x[0], reverse=True)
        combined = prefs[:3] + [s[1] for s in scored]
        seen = set()
        out = []
        for m in combined:
            mid = m.get("id")
            if mid not in seen:
                seen.add(mid)
                out.append(m)
            if len(out) >= limit:
                break
        return out

    # ---- Scheduler & Triggers ----
    def _load_schedules(self) -> List[Dict[str, Any]]:
        if self.schedules_path.exists():
            try:
                data = json.loads(self.schedules_path.read_text(encoding="utf-8"))
                if isinstance(data, list):
                    return data
            except Exception:
                pass
        return []

    def _save_schedules(self, items: List[Dict[str, Any]]) -> None:
        _atomic_write_json(self.schedules_path, items[:50])

    def list_schedules(self) -> List[Dict[str, Any]]:
        return self._load_schedules()

    def save_schedule(
        self,
        name: str,
        prompt: str,
        trigger_type: str = "interval",
        interval_minutes: int = 60,
        daily_time: str = "08:00",
        watch_path: str = "",
        enabled: bool = True,
        schedule_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        items = self._load_schedules()
        now = time.time()
        tt = trigger_type if trigger_type in ("interval", "daily", "folder_watch") else "interval"
        iv = max(1, int(interval_minutes or 60))
        entry: Optional[Dict[str, Any]] = None
        if schedule_id:
            for item in items:
                if item.get("id") == schedule_id:
                    entry = item
                    break
        if entry is None:
            entry = {
                "id": str(uuid.uuid4())[:8],
                "created_at": now,
                "last_run_at": 0,
                "last_status": "Chưa chạy",
            }
            items.insert(0, entry)
        entry["name"] = name.strip() or "Lịch tự động"
        entry["prompt"] = prompt.strip()
        entry["trigger_type"] = tt
        entry["interval_minutes"] = iv
        entry["daily_time"] = daily_time.strip() or "08:00"
        entry["watch_path"] = watch_path.strip() or str(Path.home() / "Downloads")
        entry["enabled"] = bool(enabled)
        entry["armed_at"] = now
        if tt == "interval" and not entry.get("next_run_at"):
            entry["next_run_at"] = now + iv * 60
        self._save_schedules(items)
        return entry

    def update_schedule(self, schedule_id: str, patch: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        items = self._load_schedules()
        for item in items:
            if item.get("id") == schedule_id:
                item.update(patch)
                if {"enabled", "daily_time", "trigger_type"} & patch.keys():
                    item["armed_at"] = time.time()  # vừa bật hoặc đổi giờ: không chạy bù cho giờ đã qua
                self._save_schedules(items)
                return item
        return None

    def delete_schedule(self, schedule_id: str) -> bool:
        items = self._load_schedules()
        new_items = [s for s in items if s.get("id") != schedule_id]
        if len(new_items) != len(items):
            self._save_schedules(new_items)
            return True
        return False


    # ---- Usage & Quota Tracking (Free vs Paid, Daily, Per-Key, Per-Model) ----
    def is_model_free(self, provider: str, model: str) -> bool:
        prov_cfg = self._config.get("providers", {}).get(provider, {})
        free_list = prov_cfg.get("free_models") or []
        if model in free_list:
            return True
        ml = str(model or "").lower()
        if provider == "openrouter" and (":free" in ml or ml.endswith("/free")):
            return True
        return False

    def _load_usage(self) -> Dict[str, Any]:
        if self.usage_path.exists():
            try:
                data = json.loads(self.usage_path.read_text(encoding="utf-8"))
                if isinstance(data, dict):
                    return data
            except Exception:
                pass
        return {"totals": {"total": 0, "free": 0, "paid": 0}, "daily": {}, "keys": {}}

    def _save_usage(self, data: Dict[str, Any]) -> None:
        _atomic_write_json(self.usage_path, data)

    def record_api_usage(
        self,
        provider: str,
        key_id: str,
        model: str,
        kind: str = "chat",
    ) -> None:
        if not provider or not key_id or not model:
            return
        today = datetime.now().strftime("%Y-%m-%d")
        now_ts = int(time.time())
        key_entry = self.get_key_by_id(provider, key_id) or {}
        key_tier = key_entry.get("billing_tier", "auto")
        if key_tier == "free":
            is_free = True
        elif key_tier == "paid":
            is_free = False
        else:
            is_free = self.is_model_free(provider, model)

        tier_key = "free" if is_free else "paid"
        data = self._load_usage()
        totals = data.setdefault("totals", {"total": 0, "free": 0, "paid": 0})
        totals["total"] = int(totals.get("total", 0)) + 1
        totals[tier_key] = int(totals.get(tier_key, 0)) + 1

        daily = data.setdefault("daily", {})
        day_bucket = daily.setdefault(today, {"total": 0, "free": 0, "paid": 0})
        day_bucket["total"] = int(day_bucket.get("total", 0)) + 1
        day_bucket[tier_key] = int(day_bucket.get(tier_key, 0)) + 1

        # Keep only last 30 days in daily history
        if len(daily) > 30:
            for old_d in sorted(daily.keys())[:-30]:
                daily.pop(old_d, None)

        keys_map = data.setdefault("keys", {})
        k_uid = f"{provider}:{key_id}"
        k_rec = keys_map.setdefault(k_uid, {"total": 0, "free": 0, "paid": 0, "daily": {}, "models": {}})
        k_rec["total"] = int(k_rec.get("total", 0)) + 1
        k_rec[tier_key] = int(k_rec.get(tier_key, 0)) + 1

        k_daily = k_rec.setdefault("daily", {})
        kd = k_daily.setdefault(today, {"total": 0, "free": 0, "paid": 0})
        kd["total"] = int(kd.get("total", 0)) + 1
        kd[tier_key] = int(kd.get(tier_key, 0)) + 1
        if len(k_daily) > 30:
            for old_d in sorted(k_daily.keys())[:-30]:
                k_daily.pop(old_d, None)

        k_models = k_rec.setdefault("models", {})
        m_rec = k_models.setdefault(model, {"total": 0, "free": 0, "paid": 0, "daily": {}, "last_used_at": 0, "last_kind": kind})
        m_rec["total"] = int(m_rec.get("total", 0)) + 1
        m_rec[tier_key] = int(m_rec.get(tier_key, 0)) + 1
        m_rec["last_used_at"] = now_ts
        m_rec["last_kind"] = kind
        m_daily = m_rec.setdefault("daily", {})
        md = m_daily.setdefault(today, {"total": 0, "free": 0, "paid": 0})
        md["total"] = int(md.get("total", 0)) + 1
        md[tier_key] = int(md.get(tier_key, 0)) + 1
        if len(m_daily) > 30:
            for old_d in sorted(m_daily.keys())[:-30]:
                m_daily.pop(old_d, None)

        self._save_usage(data)

    def reset_usage_stats(self) -> None:
        self._save_usage({"totals": {"total": 0, "free": 0, "paid": 0}, "daily": {}, "keys": {}})

    def get_usage_summary(self) -> Dict[str, Any]:
        today = datetime.now().strftime("%Y-%m-%d")
        data = self._load_usage()
        keys_map = data.get("keys", {})
        daily_map = data.get("daily", {})

        total_all_keys = 0
        total_free_all_keys = 0
        total_paid_all_keys = 0
        today_all_keys = 0
        today_free_all_keys = 0
        today_paid_all_keys = 0
        active_keys_count = 0
        total_keys_count = 0
        quota_exceeded_count = 0

        keys_out: List[Dict[str, Any]] = []
        model_agg: Dict[str, Dict[str, Any]] = {}

        for prov_id, prov_data in self._config.get("providers", {}).items():
            prov_label = prov_data.get("label", prov_id.upper())
            cached_models = list(prov_data.get("cached_models") or [])
            prov_keys = list(prov_data.get("keys", []))
            if prov_data.get("no_key_required") and not prov_keys:
                prov_keys = [{
                    "id": "no_key_free",
                    "label": f"{prov_id.upper()} (Không cần Key)",
                    "key": "",
                    "enabled": True,
                    "status": "ok",
                    "billing_tier": "free",
                }]
            for item in prov_keys:
                total_keys_count += 1
                if item.get("enabled"):
                    active_keys_count += 1
                if item.get("status") == "quota_exceeded":
                    quota_exceeded_count += 1

                kid = item.get("id", "")
                raw_key = item.get("key", "")
                masked = "Miễn phí · No Key" if kid == "no_key_free" else (f"{raw_key[:6]}...{raw_key[-4:]}" if len(raw_key) > 10 else ("***" if raw_key else ""))
                billing_tier = item.get("billing_tier", "auto")

                k_uid = f"{prov_id}:{kid}"
                k_rec = keys_map.get(k_uid, {})
                k_total = int(k_rec.get("total", 0))
                k_free = int(k_rec.get("free", 0))
                k_paid = int(k_rec.get("paid", 0))
                k_today_rec = (k_rec.get("daily") or {}).get(today, {})
                k_today_total = int(k_today_rec.get("total", 0))
                k_today_free = int(k_today_rec.get("free", 0))
                k_today_paid = int(k_today_rec.get("paid", 0))

                total_all_keys += k_total
                total_free_all_keys += k_free
                total_paid_all_keys += k_paid
                today_all_keys += k_today_total
                today_free_all_keys += k_today_free
                today_paid_all_keys += k_today_paid

                recorded_models = k_rec.get("models") or {}
                all_model_names = list(dict.fromkeys(list(recorded_models.keys()) + cached_models))
                key_models_out: List[Dict[str, Any]] = []
                for m_name in all_model_names:
                    m_rec = recorded_models.get(m_name, {})
                    m_total = int(m_rec.get("total", 0))
                    m_free = int(m_rec.get("free", 0))
                    m_paid = int(m_rec.get("paid", 0))
                    m_td = (m_rec.get("daily") or {}).get(today, {})
                    m_td_total = int(m_td.get("total", 0))
                    m_td_free = int(m_td.get("free", 0))
                    m_td_paid = int(m_td.get("paid", 0))

                    if billing_tier == "free":
                        is_free = True
                    elif billing_tier == "paid":
                        is_free = False
                    else:
                        is_free = self.is_model_free(prov_id, m_name)

                    key_models_out.append({
                        "model": m_name,
                        "is_free": is_free,
                        "total": m_total,
                        "free": m_free,
                        "paid": m_paid,
                        "today_total": m_td_total,
                        "today_free": m_td_free,
                        "today_paid": m_td_paid,
                        "last_used_at": int(m_rec.get("last_used_at", 0)),
                    })

                    agg_key = f"{prov_id}/{m_name}"
                    agg = model_agg.setdefault(agg_key, {
                        "provider": prov_id,
                        "provider_label": prov_label,
                        "model": m_name,
                        "is_free": self.is_model_free(prov_id, m_name),
                        "total": 0,
                        "free": 0,
                        "paid": 0,
                        "today_total": 0,
                        "today_free": 0,
                        "today_paid": 0,
                        "last_used_at": 0,
                    })
                    agg["total"] += m_total
                    agg["free"] += m_free
                    agg["paid"] += m_paid
                    agg["today_total"] += m_td_total
                    agg["today_free"] += m_td_free
                    agg["today_paid"] += m_td_paid
                    agg["last_used_at"] = max(agg["last_used_at"], int(m_rec.get("last_used_at", 0)))

                key_models_out.sort(key=lambda x: (-x["total"], -x["today_total"], not x["is_free"], x["model"]))

                keys_out.append({
                    "provider": prov_id,
                    "provider_label": prov_label,
                    "key_id": kid,
                    "label": item.get("label", kid),
                    "masked_key": masked,
                    "enabled": bool(item.get("enabled")),
                    "status": item.get("status", "untested"),
                    "billing_tier": billing_tier,
                    "total": k_total,
                    "free": k_free,
                    "paid": k_paid,
                    "today_total": k_today_total,
                    "today_free": k_today_free,
                    "today_paid": k_today_paid,
                    "models_count": len(all_model_names),
                    "models": key_models_out,
                })

        keys_out.sort(key=lambda x: (-x["total"], -x["today_total"], x["provider"]))
        models_out = sorted(model_agg.values(), key=lambda x: (-x["total"], -x["today_total"], not x["is_free"], x["model"]))

        last_7_days = []
        now_dt = datetime.now()
        for offset in range(6, -1, -1):
            d_str = (now_dt - timedelta(days=offset)).strftime("%Y-%m-%d")
            d_rec = daily_map.get(d_str, {})
            last_7_days.append({
                "date": d_str,
                "label": (now_dt - timedelta(days=offset)).strftime("%d/%m"),
                "total": int(d_rec.get("total", 0)),
                "free": int(d_rec.get("free", 0)),
                "paid": int(d_rec.get("paid", 0)),
            })

        today_global = daily_map.get(today, {})
        return {
            "ok": True,
            "today_date": today,
            "summary": {
                "total_keys": total_keys_count,
                "active_keys": active_keys_count,
                "quota_exceeded_keys": quota_exceeded_count,
                "total_calls_all_keys": total_all_keys,
                "total_free_all_keys": total_free_all_keys,
                "total_paid_all_keys": total_paid_all_keys,
                "today_calls_all_keys": today_all_keys,
                "today_free_all_keys": today_free_all_keys,
                "today_paid_all_keys": today_paid_all_keys,
                "global_today_free": int(today_global.get("free", 0)),
                "global_today_paid": int(today_global.get("paid", 0)),
                "global_today_total": int(today_global.get("total", 0)),
                "global_total": int((data.get("totals") or {}).get("total", 0)),
                "global_free": int((data.get("totals") or {}).get("free", 0)),
                "global_paid": int((data.get("totals") or {}).get("paid", 0)),
            },
            "last_7_days": last_7_days,
            "keys": keys_out,
            "models": models_out,
        }

    # ---- Backup & Restore (Export / Import JSON) ----
    def export_backup(self, include_keys: bool = False, include_sessions: bool = True) -> Dict[str, Any]:
        cfg = json.loads(json.dumps(self._config))
        exported_provider_keys: Dict[str, List[Dict[str, Any]]] = {}
        if include_keys:
            for prov, pdata in (cfg.get("providers") or {}).items():
                if isinstance(pdata, dict):
                    keys = pdata.get("keys") or []
                    if keys:
                        exported_provider_keys[prov] = keys

        return {
            "app": "GlassAgent",
            "backup_version": 2,
            "exported_at": int(time.time()),
            "includes_keys": bool(include_keys),
            "includes_sessions": bool(include_sessions),
            "config": {
                "settings": cfg.get("settings", {}),
                "model_roles": cfg.get("model_roles", {}),
                "always_allowed_actions": cfg.get("always_allowed_actions", []),
                "provider_keys": exported_provider_keys if include_keys else {},
            },
            "memories": self.list_memories(),
            "playbooks": self.list_playbooks(),
            "schedules": self.list_schedules(),
            "sessions": [s for s in self.list_sessions() if not s.get("temp")] if include_sessions else [],
        }

    def import_backup(
        self,
        payload: Dict[str, Any],
        merge: bool = True,
        include_dangerous: bool = False,
    ) -> Dict[str, Any]:
        if not isinstance(payload, dict):
            raise ValueError("Dữ liệu sao lưu không hợp lệ.")
        cfg_in = payload.get("config") or {}
        summary = {
            "settings": False,
            "memories": 0,
            "playbooks": 0,
            "schedules": 0,
            "keys": 0,
            "sessions": 0,
            "skipped_dangerous": False,
        }

        if isinstance(cfg_in.get("settings"), dict):
            self._config["settings"] = self._deep_merge(
                self._config.get("settings", {}), cfg_in["settings"]
            )
            summary["settings"] = True
        if isinstance(cfg_in.get("model_roles"), dict):
            self._config["model_roles"] = self._deep_merge(
                self._config.get("model_roles", {}), cfg_in["model_roles"]
            )
        self._migrate_config(self._config)  # bản sao lưu cũ có thể còn giao diện hoặc model đã ngừng

        # Security: skip always_allowed_actions and mcp_servers unless explicitly opted in
        has_dangerous = bool(cfg_in.get("always_allowed_actions")) or bool(cfg_in.get("mcp_servers"))
        if include_dangerous:
            if isinstance(cfg_in.get("always_allowed_actions"), list):
                if merge:
                    merged = list(dict.fromkeys((self._config.get("always_allowed_actions") or []) + cfg_in["always_allowed_actions"]))
                    self._config["always_allowed_actions"] = merged
                else:
                    self._config["always_allowed_actions"] = list(cfg_in["always_allowed_actions"])
        elif has_dangerous:
            summary["skipped_dangerous"] = True

        # Restore keys into providers[prov]["keys"] (supports both v2 provider_keys and legacy api_keys)
        keys_map = cfg_in.get("provider_keys") or cfg_in.get("api_keys") or {}
        if isinstance(keys_map, dict) and keys_map:
            providers_cfg = self._config.setdefault("providers", {})
            for prov, entries in keys_map.items():
                if not isinstance(entries, list):
                    continue
                p_obj = providers_cfg.setdefault(prov, {"keys": [], "cached_models": []})
                cur = p_obj.setdefault("keys", [])
                existing_raw = {k.get("key") or k.get("api_key") for k in cur if isinstance(k, dict)}
                for item in entries:
                    if not isinstance(item, dict):
                        continue
                    raw = item.get("key") or item.get("api_key") or ""
                    if raw and raw not in existing_raw:
                        cur.append(item)
                        existing_raw.add(raw)
                        summary["keys"] += 1
        self.save()

        if isinstance(payload.get("memories"), list):
            existing = self.list_memories() if merge else []
            seen = {m.get("content", "").strip().lower() for m in existing if isinstance(m, dict)}
            for m in payload["memories"]:
                if isinstance(m, dict) and m.get("content", "").strip().lower() not in seen:
                    existing.append(m)
                    seen.add(m.get("content", "").strip().lower())
                    summary["memories"] += 1
            self._save_memories(existing)

        if isinstance(payload.get("playbooks"), list):
            existing = self.list_playbooks() if merge else []
            seen = {p.get("id") or p.get("title") for p in existing if isinstance(p, dict)}
            for p in payload["playbooks"]:
                if isinstance(p, dict) and (p.get("id") or p.get("title")) not in seen:
                    existing.append(p)
                    seen.add(p.get("id") or p.get("title"))
                    summary["playbooks"] += 1
            self._save_playbooks(existing)

        if isinstance(payload.get("schedules"), list):
            existing = self.list_schedules() if merge else []
            seen = {s.get("id") or s.get("name") for s in existing if isinstance(s, dict)}
            for s in payload["schedules"]:
                if isinstance(s, dict) and (s.get("id") or s.get("name")) not in seen:
                    existing.append(s)
                    seen.add(s.get("id") or s.get("name"))
                    summary["schedules"] += 1
            self._save_schedules(existing)

        if isinstance(payload.get("sessions"), list) and payload["sessions"]:
            existing_s = list(self._sessions) if merge else []
            seen_ids = {s.get("id") for s in existing_s if isinstance(s, dict)}
            for s in payload["sessions"]:
                if isinstance(s, dict) and s.get("id") and s["id"] not in seen_ids:
                    existing_s.append(s)
                    seen_ids.add(s["id"])
                    summary["sessions"] += 1
            self._sessions = existing_s
            self._save_sessions()

        return summary
