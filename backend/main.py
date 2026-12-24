from __future__ import annotations

import asyncio
import base64
import os
import secrets
import shutil
import subprocess
import sys
import tempfile
import time
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, Awaitable, Callable, Dict, List, Literal, Optional, Set

from fastapi import FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
import mimetypes
import urllib.request
from fastapi.responses import FileResponse, JSONResponse, Response
from pydantic import BaseModel, Field

from agent_engine import AgentEngine
from run_pool import RunPool
from bug_report import BugReportError, BugReports
from local_actions import files, registry as local_registry, windows
from local_actions.common import run_later
from local_actions.runner import LocalRunner
from local_actions.timers import TimerCenter
from computer_use import capture_screen_base64, describe_action
from folder_agent import export_result_file, inspect_folder
from config_store import ConfigStore
import daily_playbooks
import key_roles
from llm_providers import MultiProviderLLM, NoApiKeyError, fetch_provider_models_detailed, test_api_connection
from mcp.client import McpError
from mcp.registry import McpRegistry, parse_config
from skills.skill_store import SkillStore, example_ask
import key_sync
import lan_doctor
import run_log
import ai_problems
import voice_input
from mobile_bridge import OUTBOUND_TYPES, MobileBridge, StatusFn
from mobile_hub import FINAL_STATES
from scheduler import AgentScheduler
import skill_sync

# Child processes of the windowless backend.exe would each flash a black console on Windows
_NO_WINDOW: Dict[str, Any] = {"creationflags": 0x08000000} if os.name == "nt" else {}

store = ConfigStore()
llm = MultiProviderLLM(store)
mcp_servers = McpRegistry(store)
skills = SkillStore()
active_sockets: Set[WebSocket] = set()
scheduler: Optional[AgentScheduler] = None
mobile_bridge: Optional[MobileBridge] = None


async def broadcast(payload: Dict[str, Any]) -> None:
    dead: List[WebSocket] = []
    for ws in list(active_sockets):
        try:
            await ws.send_json(payload)
        except Exception:
            dead.append(ws)
    for ws in dead:
        active_sockets.discard(ws)


timers = TimerCenter(store.data_dir / "timers.json", broadcast)
bug_reports = BugReports(store.data_dir / "bao-loi")
local_runner = LocalRunner(store, timers, lambda: mobile_bridge)
engine = RunPool(lambda: AgentEngine(store, llm, mcp_servers), local_runner)
local_runner.ctx.runs, local_runner.ctx.emit = engine, broadcast
timers.on_then = lambda phrase: run_later(phrase, local_runner.ctx)
MAX_PICTURE = 8 * 1024 * 1024

THEME_MEDIA_MANIFEST: Dict[str, Dict[str, str]] = {
    "classic": {
        "filename": "classic.mp4",
        "url": "https://d8j0ntlcm91z4.cloudfront.net/user_38xzZboKViGWJOttwIXH07lWA1P/hf_20260826_124724_bc041163-d651-425f-aea3-2acc1efc2c96.mp4",
    },
    "terranova": {
        "filename": "terranova.mp4",
        "url": "https://d8j0ntlcm91z4.cloudfront.net/user_38xzZboKViGWJOttwIXH07lWA1P/hf_20260816_125506_3a597378-ec85-4ebd-bd22-03b45508ac62.mp4",
    },
    "consentinel": {
        "filename": "consentinel.mp4",
        "url": "https://d8j0ntlcm91z4.cloudfront.net/user_38xzZboKViGWJOttwIXH07lWA1P/hf_20260912_105953_21ad8049-9088-4a00-bad3-aee6b5575a2b.mp4",
    },
    "lumen": {
        "filename": "lumen.mp4",
        "url": "https://d8j0ntlcm91z4.cloudfront.net/user_38xzZboKViGWJOttwIXH07lWA1P/hf_20260813_115057_94c3699b-0fd1-4124-bcf3-3626bb8c1f77.mp4",
    },
    "equilibrium": {
        "filename": "equilibrium.mp4",
        "url": "https://d8j0ntlcm91z4.cloudfront.net/user_38xzZboKViGWJOttwIXH07lWA1P/hf_20260511_230229_7c9bc431-46cf-489a-948d-e8144d8eb5d4.mp4",
    },
}
THEME_MEDIA_BY_FILENAME = {v["filename"]: k for k, v in THEME_MEDIA_MANIFEST.items()}
_media_cache_task: Optional[asyncio.Task] = None


def _media_dir() -> Path:
    d = store.data_dir / "media"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _gallery_dir() -> Path:
    d = store.data_dir / "generated_images"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _download_single_media(url: str, dest: Path) -> bool:
    if dest.exists() and dest.stat().st_size > 8192:
        return True
    part = dest.with_suffix(dest.suffix + ".part")
    try:
        req = urllib.request.Request(
            url,
            headers={"User-Agent": "GlassAgent/1.3.7-beta (+https://localhost)"},
        )
        with urllib.request.urlopen(req, timeout=45) as resp, open(part, "wb") as out:
            while True:
                chunk = resp.read(65536)
                if not chunk:
                    break
                out.write(chunk)
        if part.exists() and part.stat().st_size > 8192:
            os.replace(part, dest)
            return True
    except Exception:
        try:
            if part.exists():
                part.unlink()
        except Exception:
            pass
    return False


async def _cache_theme_media_bg() -> None:
    mdir = _media_dir()
    for key, meta in THEME_MEDIA_MANIFEST.items():
        dest = mdir / meta["filename"]
        if dest.exists() and dest.stat().st_size > 8192:
            continue
        ok = await asyncio.to_thread(_download_single_media, meta["url"], dest)
        if ok:
            try:
                await broadcast({
                    "type": "theme_media_cached",
                    "key": key,
                    "local_path": f"/api/media/themes/{meta['filename']}",
                })
            except Exception:
                pass


def _drop_temp_sessions() -> None:
    for session_id in store.drop_temp_sessions():
        run_log.delete(session_id)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    _drop_temp_sessions()  # lần trước app bị tắt ngang thì phiên tạm vẫn còn
    global scheduler, _media_cache_task
    scheduler = AgentScheduler(store, engine, broadcast)
    scheduler.start()
    timers.start()
    bug_reports.start()
    mcp_servers.warm()
    local_runner.ctx.clips.start(lambda chips: broadcast({"type": "copied", "chips": chips}))
    _media_cache_task = asyncio.create_task(_cache_theme_media_bg())
    global mobile_bridge
    mobile_bridge = MobileBridge(
        store.data_dir,
        broadcast,
        _start_agent_from_mobile,
        _apply_mobile_skill,
        _mobile_hello_frames,
        key_export=lambda: key_sync.export_keys(store),
        key_import=lambda keys, device: key_sync.import_keys(store, keys, device),
        playbook_prompt=_mobile_playbook_prompt,
        control_agent=_control_mobile_run,
        bug_reports=bug_reports,
        mcp=mcp_servers,
        knows_local=lambda prompt: engine.local_match(prompt) is not None,
    )
    try:
        await mobile_bridge.start()
    except Exception as exc:
        mobile_bridge.error = f"Không khởi động được cầu nối điện thoại: {exc}"
    yield
    if mobile_bridge:
        await mobile_bridge.stop()
    if _media_cache_task and not _media_cache_task.done():
        _media_cache_task.cancel()
    if scheduler:
        await scheduler.stop()
    await timers.stop()
    bug_reports.stop()
    local_runner.ctx.clips.stop()
    await engine.stop("Backend đang tắt.")
    _drop_temp_sessions()
    await mcp_servers.shutdown_all()


app = FastAPI(title="GlassAgent Backend", version="1.3.7-beta", lifespan=lifespan)

def _load_or_create_auth_token() -> str:
    env_tok = os.environ.get("GLASS_AUTH_TOKEN", "").strip()
    token_file = store.data_dir / ".auth_token"
    if env_tok:
        try:
            token_file.write_text(env_tok, encoding="utf-8")
        except Exception:
            pass
        return env_tok
    if token_file.exists():
        saved = token_file.read_text(encoding="utf-8").strip()
        if len(saved) >= 16:
            return saved
    tok = secrets.token_hex(32)
    try:
        token_file.write_text(tok, encoding="utf-8")
    except Exception:
        pass
    return tok


AUTH_TOKEN = _load_or_create_auth_token()
ALLOWED_ORIGINS = {
    "http://127.0.0.1:5173",
    "http://localhost:5173",
    "http://127.0.0.1:8765",
    "http://localhost:8765",
    "null",
}

app.add_middleware(
    CORSMiddleware,
    allow_origins=list(ALLOWED_ORIGINS),
    allow_credentials=False,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type", "X-Glass-Token"],
)


@app.middleware("http")
async def verify_local_auth(request: Request, call_next):
    if request.method == "OPTIONS" or request.url.path == "/api/health":
        return await call_next(request)
    if request.url.path.startswith("/api/"):
        tok = request.headers.get("X-Glass-Token", "").strip()
        if not tok and request.method == "GET" and (
            request.url.path.startswith("/api/media/themes/")
            or request.url.path.startswith("/api/gallery/file/")
            or request.url.path.startswith("/api/mobile/files/thumb/")
        ):
            tok = (request.query_params.get("token") or "").strip()
        if not tok or not secrets.compare_digest(tok, AUTH_TOKEN):
            return JSONResponse(status_code=401, content={"detail": "Unauthorized local API request."})
    return await call_next(request)


class AddKeyBody(BaseModel):
    provider: str
    label: str = ""
    api_key: str


class UpdateKeyBody(BaseModel):
    enabled: Optional[bool] = None
    label: Optional[str] = None
    api_key: Optional[str] = None
    billing_tier: Optional[str] = None


class FetchModelsBody(BaseModel):
    provider: str
    key_id: Optional[str] = None
    api_key: Optional[str] = None


class TestConnectionBody(BaseModel):
    provider: str
    key_id: Optional[str] = None
    api_key: Optional[str] = None
    model: Optional[str] = None


class RolesBody(BaseModel):
    chat: Optional[Dict[str, Any]] = None
    search: Optional[Dict[str, Any]] = None
    thinking: Optional[Dict[str, Any]] = None
    coder: Optional[Dict[str, Any]] = None
    coordinator: Optional[Dict[str, Any]] = None
    vision: Optional[Dict[str, Any]] = None
    image_gen: Optional[Dict[str, Any]] = None


class SettingsBody(BaseModel):
    default_time_limit_sec: Optional[int] = None
    autonomy_mode: Optional[str] = None
    auto_pause_on_quota: Optional[bool] = None
    auto_rotate_until_done: Optional[bool] = None
    auto_minimize_to_pill: Optional[bool] = None
    kill_switch_hotkey: Optional[str] = None
    step_delay_ms: Optional[int] = None
    max_steps: Optional[int] = None
    smart_stop_battery: Optional[bool] = None
    smart_stop_network: Optional[bool] = None
    smart_stop_captcha: Optional[bool] = None
    orange_ask: Optional[bool] = None
    local_confirm: Optional[Literal["auto", "always", "off"]] = None
    smart_stop_target: Optional[bool] = None
    smart_stop_mouse: Optional[bool] = None
    computer_use_priority: Optional[str] = None
    app_mode: Optional[str] = None
    ai_profile: Optional[str] = None
    user_name: Optional[str] = None
    lumi_look: Optional[str] = None
    lumi_wallpaper: Optional[str] = None
    lumi_wallpaper_auto: Optional[str] = None
    lumi_eyes: Optional[str] = None
    lumi_gaze: Optional[bool] = None
    lumi_saver: Optional[bool] = None
    shot_format: Optional[str] = None
    home_address: Optional[str] = None
    work_address: Optional[str] = None
    mini_note: Optional[str] = None
    work_app: Optional[str] = None
    notify_done: Optional[bool] = None
    glass_opacity: Optional[int] = None
    glass_blur: Optional[int] = None
    glass_prismatic_rim: Optional[bool] = None
    glass_always_on_top: Optional[bool] = None
    glass_sound: Optional[bool] = None
    sound_timbre: Optional[str] = None
    sound_volume: Optional[int] = None
    music_volume: Optional[int] = None
    intro_on_open: Optional[bool] = None
    tour_done: Optional[bool] = None
    key_roles_enabled: Optional[bool] = None
    coordinator_key: Optional[str] = None
    coordinator_rpm: Optional[int] = None
    reserve_rpm: Optional[int] = None
    subagents: Optional[List[Dict[str, Any]]] = None


class ApprovalBody(BaseModel):
    decision: str
    session_id: Optional[str] = None


class McpAddBody(BaseModel):
    config: str  # JSON chép từ tài liệu MCP


class McpUpdateBody(BaseModel):
    enabled: Optional[bool] = None
    tool: str = ""
    ask: Optional[bool] = None


class MemoryBody(BaseModel):
    category: str = "preference"
    content: str


class ScheduleBody(BaseModel):
    name: str
    prompt: str
    trigger_type: str = "interval"
    interval_minutes: int = 60
    daily_time: str = "08:00"
    watch_path: str = ""
    enabled: bool = True


class SchedulePatchBody(BaseModel):
    enabled: Optional[bool] = None
    name: Optional[str] = None
    prompt: Optional[str] = None


class CodeRunBody(BaseModel):
    language: str = "python"
    code: str
    stdin: str = ""


class FolderScanBody(BaseModel):
    folder_path: str


class FolderExportBody(BaseModel):
    folder_path: Optional[str] = None
    filename: str = "Bao_cao_GlassAgent"
    format: str = "docx"
    content: str
    title: str = "Báo cáo tổng hợp - GlassAgent"


class CreateSessionBody(BaseModel):
    title: str = "Phiên mới"
    temp: bool = False


@app.get("/api/health")
async def health() -> Dict[str, Any]:
    return {"ok": True}


@app.get("/api/media/themes")
async def api_get_theme_media() -> Dict[str, Any]:
    mdir = _media_dir()
    items: Dict[str, Dict[str, Any]] = {}
    cached_count = 0
    for key, meta in THEME_MEDIA_MANIFEST.items():
        fpath = mdir / meta["filename"]
        is_cached = fpath.exists() and fpath.stat().st_size > 8192
        if is_cached:
            cached_count += 1
        items[key] = {
            "filename": meta["filename"],
            "cached": is_cached,
            "local_path": f"/api/media/themes/{meta['filename']}",
            "remote_url": meta["url"],
            "size": fpath.stat().st_size if is_cached else 0,
        }
    return {
        "ok": True,
        "media_dir": str(mdir),
        "cached_count": cached_count,
        "total_count": len(THEME_MEDIA_MANIFEST),
        "items": items,
    }


@app.get("/api/media/themes/{filename}")
async def api_serve_theme_media(filename: str):
    if filename not in THEME_MEDIA_BY_FILENAME:
        raise HTTPException(status_code=404, detail="Media file not found.")
    fpath = _media_dir() / filename
    if not fpath.exists() or fpath.stat().st_size <= 8192:
        raise HTTPException(status_code=404, detail="Media file not cached yet.")
    mime, _ = mimetypes.guess_type(str(fpath))
    return FileResponse(
        path=str(fpath),
        media_type=mime or "application/octet-stream",
        headers={"Cache-Control": "public, max-age=31536000"},
    )


@app.get("/api/gallery/images")
async def api_list_gallery_images() -> Dict[str, Any]:
    gdir = _gallery_dir()
    allowed_exts = {".png", ".jpg", ".jpeg", ".webp", ".gif"}
    items: List[Dict[str, Any]] = []
    for entry in gdir.iterdir():
        if not entry.is_file() or entry.suffix.lower() not in allowed_exts:
            continue
        try:
            st = entry.stat()
        except OSError:
            continue
        mime, _ = mimetypes.guess_type(str(entry))
        items.append({
            "filename": entry.name,
            "path": str(entry),
            "size": st.st_size,
            "created_at": int(st.st_mtime * 1000),
            "mime_type": mime or "image/png",
            "url": f"/api/gallery/file/{entry.name}",
        })
    items.sort(key=lambda x: x["created_at"], reverse=True)
    return {"ok": True, "dir": str(gdir), "images": items}


def _resolve_safe_gallery_file(filename: str) -> Path:
    if not filename or Path(filename).name != filename or ".." in filename:
        raise HTTPException(status_code=400, detail="Tên tệp không hợp lệ.")
    gdir = _gallery_dir().resolve()
    target = (gdir / filename).resolve()
    if target.parent != gdir or not target.is_file():
        raise HTTPException(status_code=404, detail="Không tìm thấy ảnh.")
    return target


@app.get("/api/gallery/file/{filename}")
async def api_serve_gallery_image(filename: str):
    target = _resolve_safe_gallery_file(filename)
    mime, _ = mimetypes.guess_type(str(target))
    return FileResponse(
        path=str(target),
        media_type=mime or "image/png",
        headers={"Cache-Control": "public, max-age=86400"},
    )


@app.delete("/api/gallery/file/{filename}")
async def api_delete_gallery_image(filename: str) -> Dict[str, Any]:
    target = _resolve_safe_gallery_file(filename)
    try:
        target.unlink()
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Không xóa được ảnh: {exc}")
    return {"ok": True, "filename": filename}


@app.post("/api/screen/capture")
async def api_capture_screen() -> Dict[str, Any]:
    """Capture current desktop screen to a temp JPEG for Glass Lens."""
    def _cap() -> Dict[str, Any]:
        import base64
        cap = capture_screen_base64(max_width=1600, quality=82)
        b64 = cap[0] if isinstance(cap, tuple) else cap
        out_dir = Path(tempfile.gettempdir()) / "GlassAgent_Lens"
        out_dir.mkdir(parents=True, exist_ok=True)
        fname = f"glass_lens_{int(time.time() * 1000)}.jpg"
        fpath = out_dir / fname
        fpath.write_bytes(base64.b64decode(b64))
        return {"ok": True, "path": str(fpath), "name": fname}
    try:
        return await asyncio.to_thread(_cap)
    except Exception as exc:
        return {"ok": False, "error": f"Không chụp được màn hình: {exc}"}


@app.post("/api/folder/scan")
async def api_folder_scan(body: FolderScanBody) -> Dict[str, Any]:
    return await asyncio.to_thread(inspect_folder, body.folder_path)


@app.post("/api/folder/export")
async def api_folder_export(body: FolderExportBody) -> Dict[str, Any]:
    return await asyncio.to_thread(
        export_result_file,
        body.folder_path,
        body.filename,
        body.format,
        body.content,
        body.title,
    )


@app.get("/api/config")
async def get_config() -> Dict[str, Any]:
    return store.get_public_config()


@app.get("/api/usage")
async def get_usage() -> Dict[str, Any]:
    return store.get_usage_summary()


@app.post("/api/usage/reset")
async def reset_usage() -> Dict[str, Any]:
    store.reset_usage_stats()
    return store.get_usage_summary()


@app.post("/api/keys")
async def add_key(body: AddKeyBody) -> Dict[str, Any]:
    try:
        entry = store.add_api_key(body.provider, body.label, body.api_key)
        return {"ok": True, "key_id": entry["id"], "config": store.get_public_config()}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.patch("/api/keys/{provider}/{key_id}")
async def patch_key(provider: str, key_id: str, body: UpdateKeyBody) -> Dict[str, Any]:
    updated = store.update_api_key(
        provider,
        key_id,
        enabled=body.enabled,
        label=body.label,
        api_key=body.api_key,
        billing_tier=body.billing_tier,
    )
    if not updated:
        raise HTTPException(status_code=404, detail="Không tìm thấy API key.")
    return {"ok": True, "config": store.get_public_config()}


@app.delete("/api/keys/{provider}/{key_id}")
async def delete_key(provider: str, key_id: str) -> Dict[str, Any]:
    ok = store.delete_api_key(provider, key_id)
    if not ok:
        raise HTTPException(status_code=404, detail="Không tìm thấy API key.")
    return {"ok": True, "config": store.get_public_config()}


def _resolve_raw_key(provider: str, key_id: Optional[str], api_key: Optional[str]) -> str:
    if api_key and api_key.strip():
        return api_key.strip()
    if key_id:
        entry = store.get_key_by_id(provider, key_id)
        if entry and entry.get("key"):
            return entry["key"]
    active = store.get_active_keys(provider)
    if active:
        return active[0]["key"]
    if provider == "pollinations":
        return ""
    if provider == "aihorde":
        return "0000000000"
    raise HTTPException(status_code=400, detail=f"Chưa có API key nào cho {provider}.")


@app.post("/api/models/fetch")
async def api_fetch_models(body: FetchModelsBody) -> Dict[str, Any]:
    raw_key = _resolve_raw_key(body.provider, body.key_id, body.api_key)
    try:
        models, free_models = await fetch_provider_models_detailed(body.provider, raw_key)
        store.set_cached_models(body.provider, models, free_models=free_models)
        return {
            "ok": True,
            "provider": body.provider,
            "models": models,
            "free_models": free_models,
            "count": len(models),
            "free_count": len(free_models),
        }
    except Exception as exc:
        return {"ok": False, "provider": body.provider, "error": str(exc), "models": [], "free_models": []}


@app.post("/api/test-connection")
async def api_test_connection(body: TestConnectionBody) -> Dict[str, Any]:
    raw_key = _resolve_raw_key(body.provider, body.key_id, body.api_key)
    result = await test_api_connection(body.provider, raw_key, body.model)
    if body.key_id:
        llm.note_request(body.provider, body.key_id)  # lượt kiểm tra cũng tính vào giới hạn mỗi phút
        store.update_api_key(
            body.provider,
            body.key_id,
            status="ok" if result.get("ok") else result.get("status_hint", "invalid"),
            last_latency_ms=result.get("latency_ms"),
            last_error="" if result.get("ok") else result.get("error", ""),
        )
    if result.get("ok"):
        if result.get("models"):
            store.set_cached_models(body.provider, result["models"], free_models=result.get("free_models"))
        tested_model = (result.get("model_tested") or result.get("model") or body.model or "").strip()
        if tested_model:
            result["synced_roles"] = store.set_tested_model(body.provider, tested_model)
            result["config"] = store.get_public_config()
    return result


@app.put("/api/roles")
async def update_roles(body: RolesBody) -> Dict[str, Any]:
    payload = {k: v for k, v in body.model_dump().items() if v is not None}
    store.update_model_roles(payload)
    return {"ok": True, "config": store.get_public_config()}


@app.put("/api/settings")
async def update_settings(body: SettingsBody) -> Dict[str, Any]:
    payload = {k: v for k, v in body.model_dump().items() if v is not None}
    for field in ("coordinator_rpm", "reserve_rpm"):
        if field in payload:
            payload[field] = key_roles.clean_rpm(payload[field])
    if "subagents" in payload:
        payload["subagents"] = key_roles.normalize_slots(payload["subagents"])
    store.update_settings(payload)
    return {"ok": True, "config": store.get_public_config()}


@app.get("/api/key-roles")
async def get_key_roles() -> Dict[str, Any]:
    """Tóm tắt Phân vai theo API key: key Điều phối và danh sách key Sub-Agent."""
    return key_roles.describe(store.config)


@app.delete("/api/always-allowed/{action_type}")
async def revoke_always_allowed(action_type: str) -> Dict[str, Any]:
    store.remove_always_allowed(action_type)
    return {"ok": True, "config": store.get_public_config()}


def _mcp_state() -> Dict[str, Any]:
    return {"ok": True, "servers": mcp_servers.public(), "problem": mcp_servers.problem}


@app.get("/api/mcp")
async def list_mcp() -> Dict[str, Any]:
    return _mcp_state()


@app.post("/api/mcp")
async def add_mcp(body: McpAddBody) -> Dict[str, Any]:
    try:
        mcp_servers.add(parse_config(body.config))
    except McpError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return _mcp_state()


@app.patch("/api/mcp/{name}")
async def update_mcp(name: str, body: McpUpdateBody) -> Dict[str, Any]:
    try:
        await mcp_servers.update(name, enabled=body.enabled, tool=body.tool, ask=body.ask)
    except McpError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return _mcp_state()


@app.delete("/api/mcp/{name}")
async def remove_mcp(name: str) -> Dict[str, Any]:
    try:
        await mcp_servers.remove(name)
    except McpError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return _mcp_state()


@app.post("/api/mcp/{name}/test")
async def test_mcp(name: str) -> Dict[str, Any]:
    try:
        await mcp_servers.test(name)
    except McpError as exc:
        return {**_mcp_state(), "ok": False, "error": str(exc)}
    return _mcp_state()


def _skill_view(skill: Dict[str, Any]) -> Dict[str, Any]:
    keys = ("id", "name", "phrase", "params", "enabled", "runs", "tokens_saved")
    return {**{k: skill[k] for k in keys}, "draft": bool(skill.get("draft")), "ask": example_ask(skill), "steps": [describe_action(s) for s in skill["steps"]]}


async def _skills_state() -> Dict[str, Any]:
    await _mobile_refresh_playbooks()  # điện thoại đang nối cũng thấy danh sách mới
    return {"skills": [_skill_view(s) for s in skills.list()]}


class SkillBody(BaseModel):
    name: Optional[str] = None
    phrase: Optional[str] = None
    enabled: Optional[bool] = None
    keep: bool = False  # đồng ý lưu bản Lumi vừa đề nghị


@app.get("/api/skills")
async def list_skills() -> Dict[str, Any]:
    return {"skills": [_skill_view(s) for s in skills.list()]}


@app.get("/api/skills/{skill_id}")
async def get_skill(skill_id: str) -> Dict[str, Any]:
    """Cả bản nháp đang chờ người dùng quyết định; không còn nữa thì `skill` là None."""
    skill = skills.get(skill_id)
    return {"skill": _skill_view(skill) if skill else None}


@app.patch("/api/skills/{skill_id}")
async def update_skill(skill_id: str, body: SkillBody) -> Dict[str, Any]:
    try:
        skills.update(skill_id, name=body.name, phrase=body.phrase, enabled=body.enabled, keep=body.keep)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="Kĩ Năng này không còn nữa.") from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return await _skills_state()


@app.delete("/api/skills/{skill_id}")
async def delete_skill(skill_id: str) -> Dict[str, Any]:
    skills.delete(skill_id)
    return await _skills_state()


@app.post("/api/skills/{skill_id}/restore")
async def restore_skill(skill_id: str) -> Dict[str, Any]:
    skills.restore(skill_id)
    return await _skills_state()


class PlaybookBody(BaseModel):
    title: str
    keywords: List[str] = []
    preferred_mode: str = "browser_cdp"
    steps: List[str] = []
    fallback_notes: str = ""
    prompt_template: str = ""
    source: str = "imported"


@app.get("/api/daily-playbooks")
async def list_daily_playbooks() -> Dict[str, Any]:
    """100 quy trình có sẵn, chia nhóm (tab Quy trình có sẵn)."""
    return {"groups": daily_playbooks.list_groups()}


@app.get("/api/playbooks")
async def list_playbooks() -> Dict[str, Any]:
    return {"playbooks": store.list_playbooks()}


@app.post("/api/playbooks")
async def save_playbook(body: PlaybookBody) -> Dict[str, Any]:
    pb = store.save_playbook(
        title=body.title,
        keywords=body.keywords,
        preferred_mode=body.preferred_mode if body.preferred_mode in ("browser_cdp", "desktop_vision") else "browser_cdp",
        steps=body.steps,
        fallback_notes=body.fallback_notes,
        prompt_template=body.prompt_template,
        source=body.source or "imported",
    )
    await _mobile_refresh_playbooks()
    return {"ok": True, "playbook": pb, "playbooks": store.list_playbooks()}


@app.get("/api/playbooks/{playbook_id}/android-skill")
async def playbook_as_android_skill(playbook_id: str) -> Dict[str, Any]:
    """Xuất lại Kĩ Năng điện thoại đã lưu trên PC thành tệp .json (khôi phục)."""
    for pb in store.list_playbooks():
        if pb.get("id") == playbook_id:
            try:
                return skill_sync.export_skill_json(pb)
            except ValueError as exc:
                raise HTTPException(status_code=400, detail=str(exc))
    raise HTTPException(status_code=404, detail="Không tìm thấy playbook")


@app.post("/api/playbooks/import-android-skill")
async def import_android_skill(payload: Dict[str, Any]) -> Dict[str, Any]:
    """Nhập tệp Kĩ Năng .json xuất từ điện thoại (có hoặc không có lớp bọc)."""
    try:
        pb = skill_sync.apply_incoming_skill(store, payload)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {"ok": True, "playbook": pb, "playbooks": store.list_playbooks()}


@app.delete("/api/playbooks/{playbook_id}")
async def delete_playbook(playbook_id: str) -> Dict[str, Any]:
    store.delete_playbook(playbook_id)
    await _mobile_refresh_playbooks()
    return {"ok": True, "playbooks": store.list_playbooks()}


@app.get("/api/memories")
async def list_memories() -> Dict[str, Any]:
    return {"memories": store.list_memories()}


@app.post("/api/memories")
async def add_memory(body: MemoryBody) -> Dict[str, Any]:
    try:
        mem = store.add_memory(body.category, body.content, source="manual")
        return {"ok": True, "memory": mem, "memories": store.list_memories()}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.delete("/api/memories/{memory_id}")
async def delete_memory(memory_id: str) -> Dict[str, Any]:
    store.delete_memory(memory_id)
    return {"ok": True, "memories": store.list_memories()}


@app.get("/api/schedules")
async def list_schedules() -> Dict[str, Any]:
    return {"schedules": store.list_schedules()}


@app.post("/api/schedules")
async def create_schedule(body: ScheduleBody) -> Dict[str, Any]:
    sch = store.save_schedule(
        name=body.name,
        prompt=body.prompt,
        trigger_type=body.trigger_type,
        interval_minutes=body.interval_minutes,
        daily_time=body.daily_time,
        watch_path=body.watch_path,
        enabled=body.enabled,
    )
    if scheduler and sch:
        scheduler.snapshot_schedule(sch)
    return {"ok": True, "schedule": sch, "schedules": store.list_schedules()}


@app.patch("/api/schedules/{schedule_id}")
async def update_schedule(schedule_id: str, body: SchedulePatchBody) -> Dict[str, Any]:
    patch = {k: v for k, v in body.model_dump().items() if v is not None}
    updated = store.update_schedule(schedule_id, patch)
    if not updated:
        raise HTTPException(status_code=404, detail="Không tìm thấy lịch.")
    return {"ok": True, "schedule": updated, "schedules": store.list_schedules()}


@app.delete("/api/schedules/{schedule_id}")
async def delete_schedule(schedule_id: str) -> Dict[str, Any]:
    store.delete_schedule(schedule_id)
    return {"ok": True, "schedules": store.list_schedules()}


@app.post("/api/schedules/{schedule_id}/run")
async def run_schedule_now(schedule_id: str) -> Dict[str, Any]:
    if not scheduler:
        raise HTTPException(status_code=503, detail="Scheduler chưa sẵn sàng.")
    status = await scheduler.run_now(schedule_id)
    if status == "not_found":
        raise HTTPException(status_code=404, detail="Không tìm thấy lịch.")
    if status == "busy":
        raise HTTPException(status_code=409, detail="Agent đang bận chạy tác vụ khác, hãy đợi hoàn tất rồi thử lại.")
    return {"ok": True, "schedules": store.list_schedules()}


class BugAccountBody(BaseModel):
    token: str
    repo: str = ""


class BugReportBody(BaseModel):
    kind: str = "bug"
    text: str
    images: List[str] = []  # base64
    version: str = ""
    session_id: str = ""  # kèm nhật ký của phiên này


@app.get("/api/bug-report")
async def bug_report_state() -> Dict[str, Any]:
    return bug_reports.state()


@app.post("/api/bug-report/account")
async def connect_bug_report(body: BugAccountBody) -> Dict[str, Any]:
    try:
        await bug_reports.connect(body.token, body.repo)
    except BugReportError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    await bug_reports.flush()
    return bug_reports.state()


@app.delete("/api/bug-report/account")
async def disconnect_bug_report() -> Dict[str, Any]:
    bug_reports.disconnect()
    return bug_reports.state()


@app.post("/api/bug-report")
async def send_bug_report(body: BugReportBody) -> Dict[str, Any]:
    """Cất rồi gửi ngay. Chưa gửi được thì báo lỗi nằm lại ở `waiting` kèm lý do."""
    try:
        images = [base64.b64decode(i.split(",", 1)[-1], validate=True) for i in body.images]
        log = "\n".join(f"{e.get('status', '')} {e.get('title') or e.get('prompt') or ''} {e.get('result') or ''}".strip()
                        for e in run_log.read(body.session_id)) if body.session_id else ""
        key = await asyncio.to_thread(bug_reports.add, body.kind, body.text, images, body.version, log)
    except ValueError:
        raise HTTPException(status_code=400, detail="Ảnh gửi lên bị hỏng.")
    except BugReportError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    await bug_reports.flush()
    return {"id": key, **bug_reports.state()}


@app.post("/api/bug-report/retry")
async def retry_bug_reports() -> Dict[str, Any]:
    await bug_reports.flush()
    return bug_reports.state()


@app.delete("/api/bug-report/{key}")
async def discard_bug_report(key: str) -> Dict[str, Any]:
    bug_reports.discard(key)
    return bug_reports.state()


@app.get("/api/local-actions")
async def list_local_actions() -> Dict[str, Any]:
    """Các tác vụ PC tự làm tại máy, không tốn token AI."""
    return {"actions": local_registry.catalog(), "chips": local_registry.RULES["chips"][local_registry.PLATFORM]}


class HabitBody(BaseModel):
    said: str = Field(min_length=1, max_length=2000)
    to: str = ""
    op: str = ""
    say: str = ""
    count: int = 1
    last: float = 0.0


def _habits() -> Dict[str, Any]:
    return {"habits": local_runner.habits.rows()}


@app.get("/api/habits")
async def list_habits() -> Dict[str, Any]:
    """Thói quen câu lệnh Lumi đã học, chỉ nằm trong máy này."""
    return _habits()


@app.delete("/api/habits")
async def clear_habits() -> Dict[str, Any]:
    local_runner.habits.clear()
    return _habits()


@app.post("/api/habits/forget")
async def forget_habit(body: HabitBody) -> Dict[str, Any]:
    local_runner.habits.forget(body.said)
    return _habits()


@app.post("/api/habits/restore")
async def restore_habit(body: HabitBody) -> Dict[str, Any]:
    """Hoàn tác một lần xóa: nhận lại nguyên dòng vừa xóa."""
    if not local_runner.habits.restore(body.model_dump()):
        raise HTTPException(status_code=400, detail="Không trả lại được thói quen này.")
    return _habits()


@app.post("/api/unlock")
async def unlock_app() -> Dict[str, Any]:
    """Mở màn khóa của app. Máy đã gỡ Windows Hello thì cho qua, vì muốn gỡ cũng phải có mật khẩu Windows."""
    def ask() -> bool:
        return not windows.hello_ready() or windows.hello("Mở khóa GlassAgent")
    try:
        return {"ok": await asyncio.to_thread(ask)}
    except (OSError, RuntimeError) as exc:
        raise HTTPException(status_code=502, detail=f"Chưa gọi được Windows Hello: {str(exc)[:160]}")


@app.post("/api/lumi-picture")
async def save_lumi_picture(request: Request) -> Dict[str, Any]:
    """Cất ảnh Lumi do giao diện vẽ vào thư mục Ảnh. Thân yêu cầu là tệp PNG."""
    png = await request.body()
    if len(png) > MAX_PICTURE or not png.startswith(b"\x89PNG\r\n\x1a\n"):
        raise HTTPException(status_code=400, detail="Ảnh Lumi không đọc được.")

    def save() -> str:
        folder = windows.folder("pictures") / "GlassAgent"
        folder.mkdir(parents=True, exist_ok=True)
        path = files.free_name(folder / "Lumi 1000.png")
        path.write_bytes(png)
        return str(path)
    try:
        return {"path": await asyncio.to_thread(save)}
    except OSError as exc:
        raise HTTPException(status_code=500, detail=f"Chưa lưu được ảnh: {exc}")


@app.delete("/api/timers/{timer_id}")
async def cancel_timer(timer_id: str) -> Dict[str, Any]:
    """Bỏ một hẹn giờ hoặc tắt chuông của nó. `stopwatch` là đồng hồ bấm giờ."""
    if timer_id == "stopwatch":
        timers.stop_stopwatch()
    else:
        timers.cancel(item_id=timer_id)
    await timers.flush()
    return {"ok": True, "timers": timers.state()}


@app.post("/api/code/run")
async def run_code_snippet(body: CodeRunBody) -> Dict[str, Any]:
    lang = (body.language or "python").strip().lower()
    code = body.code or ""
    if not code.strip():
        return {"ok": False, "stdout": "", "stderr": "Mã nguồn đang trống.", "exit_code": 1, "elapsed_ms": 0}

    def _exec_sync() -> Dict[str, Any]:
        started = time.perf_counter()
        with tempfile.TemporaryDirectory(prefix="glass_code_") as tmpdir:
            tmp = Path(tmpdir)
            cmd: List[str] = []
            if lang in ("python", "py"):
                if getattr(sys, "frozen", False):
                    py_exe = shutil.which("python") or shutil.which("python3") or shutil.which("py")
                    if not py_exe:
                        return {"ok": False, "stdout": "", "stderr": "Bản .exe cần cài sẵn Python trên Windows để chạy mã Python trong Code Studio.", "exit_code": 1, "elapsed_ms": 0}
                else:
                    py_exe = sys.executable
                src = tmp / "main.py"
                src.write_text(code, encoding="utf-8")
                cmd = [py_exe, str(src)]
            elif lang in ("javascript", "js", "node"):
                node = shutil.which("node")
                if not node:
                    return {"ok": False, "stdout": "", "stderr": "Chưa cài Node.js để chạy JavaScript.", "exit_code": 1, "elapsed_ms": 0}
                src = tmp / "main.js"
                src.write_text(code, encoding="utf-8")
                cmd = [node, str(src)]
            elif lang in ("powershell", "ps1"):
                ps = shutil.which("pwsh") or shutil.which("powershell")
                if not ps:
                    return {"ok": False, "stdout": "", "stderr": "Không tìm thấy PowerShell trên máy.", "exit_code": 1, "elapsed_ms": 0}
                src = tmp / "script.ps1"
                src.write_text(code, encoding="utf-8")
                cmd = [ps, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(src)]
            elif lang in ("bash", "sh"):
                sh = shutil.which("bash") or shutil.which("sh")
                if not sh:
                    return {"ok": False, "stdout": "", "stderr": "Không tìm thấy bash trên máy.", "exit_code": 1, "elapsed_ms": 0}
                src = tmp / "script.sh"
                src.write_text(code, encoding="utf-8")
                cmd = [sh, str(src)]
            elif lang in ("c", "cpp", "c++"):
                comp = shutil.which("g++" if lang != "c" else "gcc")
                if not comp:
                    return {"ok": False, "stdout": "", "stderr": "Máy chưa cài trình biên dịch gcc/g++ để chạy C/C++.", "exit_code": 1, "elapsed_ms": 0}
                ext = "c" if lang == "c" else "cpp"
                src = tmp / f"main.{ext}"
                out_bin = tmp / ("main.exe" if sys.platform == "win32" else "main")
                src.write_text(code, encoding="utf-8")
                c_res = subprocess.run([comp, str(src), "-o", str(out_bin)], capture_output=True, text=True, timeout=15, **_NO_WINDOW)
                if c_res.returncode != 0:
                    ms = int((time.perf_counter() - started) * 1000)
                    return {"ok": False, "stdout": c_res.stdout, "stderr": c_res.stderr, "exit_code": c_res.returncode, "elapsed_ms": ms}
                cmd = [str(out_bin)]
            else:
                return {"ok": False, "stdout": "", "stderr": f"Ngôn ngữ '{lang}' chỉ hỗ trợ xem/chỉnh sửa hoặc xem trước HTML.", "exit_code": 1, "elapsed_ms": 0}

            try:
                run_env = dict(os.environ)
                run_env["PYTHONIOENCODING"] = "utf-8"
                proc = subprocess.run(
                    cmd,
                    input=body.stdin or "",
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    env=run_env,
                    timeout=15,
                    cwd=tmpdir,
                    **_NO_WINDOW,
                )
                ms = int((time.perf_counter() - started) * 1000)
                return {
                    "ok": proc.returncode == 0,
                    "stdout": proc.stdout[:12000],
                    "stderr": proc.stderr[:6000],
                    "exit_code": proc.returncode,
                    "elapsed_ms": ms,
                }
            except subprocess.TimeoutExpired:
                ms = int((time.perf_counter() - started) * 1000)
                return {"ok": False, "stdout": "", "stderr": "Quá thời gian thực thi (giới hạn 15 giây).", "exit_code": 124, "elapsed_ms": ms}
            except Exception as exc:
                ms = int((time.perf_counter() - started) * 1000)
                return {"ok": False, "stdout": "", "stderr": str(exc), "exit_code": 1, "elapsed_ms": ms}

    return await asyncio.to_thread(_exec_sync)


@app.get("/api/sessions")
async def list_sessions() -> Dict[str, Any]:
    return {"sessions": store.list_sessions()}


@app.post("/api/sessions")
async def create_session(body: CreateSessionBody) -> Dict[str, Any]:
    session = store.create_session(body.title, body.temp)
    return {"session": session}


class UpdateSessionBody(BaseModel):
    title: Optional[str] = None
    pinned: Optional[bool] = None


class BackupImportBody(BaseModel):
    data: Dict[str, Any]
    merge: bool = True
    include_dangerous: bool = False


@app.patch("/api/sessions/{session_id}")
async def update_session(session_id: str, body: UpdateSessionBody) -> Dict[str, Any]:
    updated = store.update_session(session_id, title=body.title, pinned=body.pinned)
    if not updated:
        raise HTTPException(status_code=404, detail="Không tìm thấy cuộc trò chuyện.")
    return {"ok": True, "session": updated, "sessions": store.list_sessions()}


@app.post("/api/sessions/{session_id}/compact")
async def compact_session(session_id: str) -> Dict[str, Any]:
    result = await AgentEngine(store, llm, mcp_servers).compact_session(session_id, keep_recent=4)
    return {"ok": True, "result": result, "sessions": store.list_sessions()}


@app.get("/api/sessions/{session_id}/log")
async def session_log(session_id: str) -> Dict[str, Any]:
    return {"entries": run_log.read(session_id)}


@app.delete("/api/sessions/{session_id}")
async def delete_session(session_id: str) -> Dict[str, Any]:
    store.delete_session(session_id)
    run_log.delete(session_id)
    return {"ok": True, "sessions": store.list_sessions()}


@app.get("/api/fs/quick-pick")
async def api_fs_quick_pick(
    q: str = "",
    base_dir: Optional[str] = None,
    limit: int = 12,
) -> Dict[str, Any]:
    query = (q or "").strip().lower()
    max_items = max(1, min(25, int(limit or 12)))

    def _scan() -> List[Dict[str, Any]]:
        roots: List[Path] = []
        if base_dir:
            p = Path(base_dir)
            if p.exists() and p.is_dir():
                roots.append(p)
        if not roots:
            home = Path.home()
            for sub in ("Desktop", "Documents", "Downloads"):
                cand = home / sub
                if cand.exists() and cand.is_dir():
                    roots.append(cand)
            if not roots and home.exists():
                roots.append(home)

        items: List[Dict[str, Any]] = []
        seen_paths: set[str] = set()
        for root in roots:
            try:
                entries = sorted(
                    root.iterdir(),
                    key=lambda x: (0 if x.is_dir() else 1, -x.stat().st_mtime if x.exists() else 0),
                )
            except Exception:
                continue
            for entry in entries:
                name = entry.name
                if name.startswith(".") or name in ("node_modules", "__pycache__", ".venv", "desktop.ini"):
                    continue
                if query and query not in name.lower():
                    continue
                full_str = str(entry)
                if full_str in seen_paths:
                    continue
                seen_paths.add(full_str)
                try:
                    is_dir = entry.is_dir()
                    size_kb = 0 if is_dir else round(entry.stat().st_size / 1024.0, 1)
                except Exception:
                    is_dir = False
                    size_kb = 0
                items.append({
                    "name": name,
                    "path": full_str,
                    "parent": root.name,
                    "is_dir": is_dir,
                    "size_kb": size_kb,
                })
                if len(items) >= max_items:
                    return items
        return items

    results = await asyncio.to_thread(_scan)
    return {"items": results}


@app.get("/api/backup/export")
async def api_backup_export(include_keys: bool = False, include_sessions: bool = True) -> Dict[str, Any]:
    backup = store.export_backup(include_keys=include_keys, include_sessions=include_sessions)
    backup["skills"] = skills.export()
    backup["config"]["mcp_servers"] = mcp_servers.export(with_secrets=include_keys)
    return {"backup": backup}


@app.post("/api/backup/import")
async def api_backup_import(body: BackupImportBody) -> Dict[str, Any]:
    try:
        summary = store.import_backup(body.data, merge=body.merge, include_dangerous=body.include_dangerous)
        skills.load(body.data.get("skills"))  # lệnh máy tính nằm trong Kĩ Năng thì lần chạy nào cũng hỏi
        if body.include_dangerous:
            mcp_servers.restore((body.data.get("config") or {}).get("mcp_servers") or [])
        return {"ok": True, "summary": summary, "config": store.get_public_config()}
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Không thể nhập sao lưu: {exc}")


@app.post("/api/voice/transcribe")
async def transcribe_voice(request: Request) -> Dict[str, Any]:
    """Giữ nút gửi để nói. Thân yêu cầu là tệp WAV."""
    wav = await request.body()
    if len(wav) > voice_input.MAX_BYTES:
        raise HTTPException(status_code=413, detail="Đoạn ghi âm quá dài, bạn nói ngắn hơn nhé.")
    if not wav.startswith(b"RIFF"):
        raise HTTPException(status_code=400, detail="Đoạn ghi âm không đọc được.")
    try:
        return await voice_input.transcribe(llm, wav)
    except NoApiKeyError:
        raise HTTPException(status_code=400, detail="Muốn nói thay gõ, bạn thêm một key Groq, OpenAI hoặc Gemini trong Cài đặt.")
    except Exception as exc:
        problem = ai_problems.describe(exc, store.config)
        raise HTTPException(status_code=502, detail=f"Chưa đổi được giọng nói thành chữ: {problem['title'] if problem else str(exc)[:200]}.")


@app.post("/api/agent/pause")
async def pause_agent(session_id: Optional[str] = None) -> Dict[str, Any]:
    paused = await engine.pause(broadcast, session_id)
    return {"ok": paused, "state": engine.get_state()}


@app.post("/api/agent/stop")
async def stop_agent(session_id: Optional[str] = None) -> Dict[str, Any]:
    await engine.stop("Đã dừng khẩn cấp qua phím tắt / nút Stop.", session_id)
    return {"ok": True, "state": engine.get_state()}


@app.post("/api/agent/approval")
async def approve_action(body: ApprovalBody) -> Dict[str, Any]:
    if body.decision not in ("allow_once", "allow_always", "deny", "ai", "other_1", "other_2"):
        raise HTTPException(status_code=400, detail="Decision không hợp lệ.")
    engine.resolve_approval(body.decision, body.session_id)
    return {"ok": True}


@app.post("/api/agent/resume")
async def resume_agent(session_id: Optional[str] = None) -> Dict[str, Any]:
    await engine.resume(broadcast, session_id)
    return {"ok": True, "state": engine.get_state()}


async def _start_agent_from_mobile(prompt: str, on_status: Optional[StatusFn] = None, sure: bool = False) -> Dict[str, Any]:
    """Lệnh giọng nói từ điện thoại -> chạy Agent trên PC trong một phiên mới. `sure`: điện thoại đã hỏi lại người dùng rồi."""
    if engine.busy_reason(None) and not engine.local_match(prompt):
        return {"ok": False, "reason": "Agent trên PC đang bận"}
    session = store.create_session("Lệnh giọng nói từ điện thoại")
    emit = _report_run(session["id"], on_status) if on_status else broadcast
    if on_status:
        await on_status("running", "")
    if not await engine.start_run(session_id=session["id"], user_prompt=prompt, emit=emit, sure=sure, near=False):
        return {"ok": False, "reason": "Agent trên PC đang bận"}
    return {"ok": True, "session_id": session["id"]}


def _report_run(session_id: str, on_status: StatusFn) -> Callable[[Dict[str, Any]], Awaitable[None]]:
    """Emit của một lượt chạy: vẫn đẩy lên giao diện PC, đồng thời báo tiến độ cho máy đã ra lệnh."""
    state, answer, failed, picture = "running", "", False, ""
    progress: Dict[str, Any] = {}

    async def emit(evt: Dict[str, Any]) -> None:
        nonlocal state, answer, failed, picture
        await broadcast(evt)
        kind, report, ask, guard = evt.get("type"), None, "", ""
        if kind == "agent_message":
            answer = str(evt.get("content") or "") or answer
            picture = str(evt.get("screenshot") or "") if evt.get("local") else ""
        elif kind == "message_stream_end":
            answer = str((evt.get("message") or {}).get("content") or "") or answer
        elif kind == "error":
            failed, answer = True, str(evt.get("message") or answer)
        elif kind == "approval_required":
            report, ask = ("approval", str(evt.get("description") or "Cần duyệt một thao tác trên PC")), str(evt.get("request_id") or "")
        elif kind == "quota_paused":
            report = ("approval", str((evt.get("problem") or {}).get("title") or "PC hết lượt gọi AI") + ", cần xử lý trên PC")
        elif kind == "log_added":
            step = next((e for e in reversed(evt.get("entries") or []) if e.get("kind") == "step" and e.get("tier") != "smart_stop"), None)
            if step:
                progress.update(step=step["n"], action=step["title"])
                report = ("running", "")
        elif kind == "timer_tick":
            # Nhịp mỗi giây cũng cho biết PC vừa được tạm dừng, chạy tiếp hoặc duyệt ngay tại chỗ.
            now, first = {"running": "running", "paused_user": "paused"}.get(str(evt.get("status"))), "remaining" not in progress
            progress.update(remaining=evt.get("remaining_sec"), limit=max(progress.get("limit", 0), int(evt.get("remaining_sec") or 0)))
            if now and (first or now != state):
                report = (now, "")
        elif kind == "status" and evt.get("guard"):
            report, guard = ("paused", str(evt.get("message") or "")), str(evt["guard"].get("kind") or "")
        elif kind == "status" and evt.get("status") == "running" and state != "running":
            report = ("running", "")
        elif kind == "run_finished":
            if engine.was_stopped(session_id):
                report = ("error", "Đã dừng trên PC." + (f" {answer}" if answer else ""))
            else:
                report = ("error" if failed else "done", answer or "Đã xong")
        if report:
            state = report[0]
            try:
                await on_status(*report, **({"image": picture} if report[0] in FINAL_STATES else {**progress, "ask": ask, "guard": guard}))
            except Exception:
                pass

    return emit


async def _control_mobile_run(session_id: str, action: str) -> bool:
    """Điện thoại điều khiển lệnh nó đã gửi. False nếu phiên không còn ở trạng thái làm được việc đó."""
    status = next((r.get("status") for r in engine.get_state()["runs"] if r["session_id"] == session_id), "idle")
    if action == "pause":
        return await engine.pause(broadcast, session_id)
    if action == "stop" and status != "idle":
        await engine.stop("Đã dừng từ điện thoại.", session_id)
        return True
    if action == "resume" and status == "paused_user":
        await engine.resume(broadcast, session_id)
        return True
    if action in ("allow", "deny") and status == "awaiting_approval":
        engine.resolve_approval("allow_once" if action == "allow" else "deny", session_id)
        return True
    return False


def _mobile_playbook_prompt(playbook_id: str) -> Optional[str]:
    fn = _skill_sync_fn("run_prompt_for")
    return fn(store, playbook_id=playbook_id) if fn else None


def _apply_mobile_skill(payload: Dict[str, Any]) -> Any:
    """Kĩ Năng gửi từ điện thoại. Dùng skill_sync.py nếu bản dựng có module này."""
    try:
        import skill_sync  # type: ignore
    except ImportError:
        return None
    return skill_sync.apply_incoming_skill(store, payload)


def _skill_sync_fn(name: str):
    """Hàm trong skill_sync.py nếu bản dựng có (module do luồng đồng bộ Kĩ Năng thêm)."""
    try:
        import skill_sync  # type: ignore
    except ImportError:
        return None
    return getattr(skill_sync, name, None)


def _mobile_hello_frames() -> List[Dict[str, Any]]:
    """Gửi ngay khi điện thoại ghép nối: danh sách quy trình PC để điện thoại bấm Chạy trên PC."""
    fn = _skill_sync_fn("playbook_list_frame")
    return [fn(store)] if fn else []


async def _mobile_refresh_playbooks() -> None:
    if mobile_bridge is None or not mobile_bridge.clients:
        return
    for frame in _mobile_hello_frames():
        try:
            await mobile_bridge.send(str(frame["type"]), frame.get("payload") or {})
        except Exception:
            pass


def _require_bridge() -> MobileBridge:
    if mobile_bridge is None:
        raise HTTPException(status_code=503, detail="Cầu nối điện thoại chưa sẵn sàng.")
    return mobile_bridge


class MobileSettingsBody(BaseModel):
    enabled: Optional[bool] = None
    port: Optional[int] = None
    host: Optional[str] = None
    pc_name: Optional[str] = None
    sync_clipboard: Optional[bool] = None
    accept_voice_agent: Optional[bool] = None
    receive_files: Optional[bool] = None
    receive_dir: Optional[str] = None
    phone_notices: Optional[bool] = None
    allow_relay: Optional[bool] = None


class MobileSendBody(BaseModel):
    type: str
    payload: Dict[str, Any] = {}
    device_id: Optional[str] = None


@app.get("/api/mobile/status")
async def api_mobile_status() -> Dict[str, Any]:
    return _require_bridge().status()


@app.put("/api/mobile/settings")
async def api_mobile_settings(body: MobileSettingsBody) -> Dict[str, Any]:
    if body.port is not None and not (1024 <= body.port <= 65533):
        raise HTTPException(status_code=400, detail="Cổng phải trong khoảng 1024-65533.")
    if body.port is not None and 8763 <= body.port <= 8765:
        raise HTTPException(status_code=400, detail="Cổng 8763 đến 8765 đã dành cho backend nội bộ (cầu nối dùng cả cổng+1 và cổng+2).")
    if body.receive_dir and not Path(body.receive_dir).is_dir():
        raise HTTPException(status_code=400, detail="Thư mục nhận ảnh, video không tồn tại.")
    return await _require_bridge().update_settings(body.model_dump(exclude_none=True))


@app.post("/api/mobile/token/regenerate")
async def api_mobile_regenerate_token() -> Dict[str, Any]:
    return await _require_bridge().regenerate_token()


@app.post("/api/mobile/pin")
async def api_mobile_pin() -> Dict[str, Any]:
    return _require_bridge().new_pin()


@app.get("/api/mobile/doctor")
async def api_mobile_doctor() -> Dict[str, Any]:
    """Kiểm tra dải mạng, loại mạng và tường lửa Windows cho cổng của cầu nối."""
    bridge = _require_bridge()
    found = await asyncio.to_thread(lan_doctor.check, bridge.port, bridge.pairing()["host"])
    return {**found, "subnet": bridge.subnet()}


@app.post("/api/mobile/doctor/open-port")
async def api_mobile_open_port() -> Dict[str, Any]:
    """Người dùng bấm nút mở cổng: Windows hỏi quyền quản trị rồi mới thêm quy tắc, chỉ cho mạng Riêng."""
    bridge = _require_bridge()
    if sys.platform != "win32":
        raise HTTPException(status_code=400, detail="Chỉ cần mở cổng trên Windows.")
    try:
        await asyncio.to_thread(lan_doctor.open_port, bridge.port)
    except RuntimeError as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    return await api_mobile_doctor()


@app.post("/api/mobile/send")
async def api_mobile_send(body: MobileSendBody) -> Dict[str, Any]:
    bridge = _require_bridge()
    if body.type not in OUTBOUND_TYPES:
        raise HTTPException(status_code=400, detail=f"Loại gói tin không hỗ trợ: {body.type}")
    if not bridge.clients:
        raise HTTPException(status_code=409, detail="Chưa có điện thoại nào kết nối.")
    sent = await bridge.send(body.type, body.payload, body.device_id)
    return {"ok": sent > 0, "sent": sent}


@app.post("/api/mobile/push-playbooks")
async def api_mobile_push_playbooks() -> Dict[str, Any]:
    """Cập nhật danh sách quy trình PC trên điện thoại và gửi trả Kĩ Năng điện thoại đã lưu trên PC."""
    bridge = _require_bridge()
    list_fn = _skill_sync_fn("playbook_list_frame")
    skills_fn = _skill_sync_fn("outgoing_skill_frames")
    if not list_fn and not skills_fn:
        raise HTTPException(status_code=501, detail="Bản này chưa có bộ đồng bộ Skill với điện thoại.")
    if not bridge.clients:
        raise HTTPException(status_code=409, detail="Chưa có điện thoại nào kết nối.")
    frames: List[Dict[str, Any]] = []
    if list_fn:
        frames.append(list_fn(store))
    if skills_fn:
        frames.extend(skills_fn(store))
    playbooks = 0
    skills = 0
    for frame in frames:
        ftype = str(frame.get("type") or "")
        if ftype not in OUTBOUND_TYPES:
            continue
        if await bridge.send(ftype, frame.get("payload") or {}):
            if ftype == "playbook_list":
                playbooks = len((frame.get("payload") or {}).get("playbooks") or [])
            else:
                skills += 1
    return {"ok": True, "playbooks": playbooks, "skills": skills}


@app.post("/api/mobile/run-on-phone/{playbook_id}")
async def api_mobile_run_on_phone(playbook_id: str) -> Dict[str, Any]:
    """Bảo điện thoại chạy Kĩ Năng gốc của một playbook đến từ điện thoại."""
    bridge = _require_bridge()
    fn = _skill_sync_fn("run_on_phone_frame")
    if not fn:
        raise HTTPException(status_code=501, detail="Bản này chưa hỗ trợ ra lệnh điện thoại chạy Kĩ Năng.")
    pb = next((p for p in store.list_playbooks() if p.get("id") == playbook_id), None)
    if not pb:
        raise HTTPException(status_code=404, detail="Không tìm thấy quy trình.")
    try:
        frame = fn(pb)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    if not bridge.clients:
        raise HTTPException(status_code=409, detail="Chưa có điện thoại nào kết nối.")
    sent = await bridge.send(str(frame["type"]), frame.get("payload") or {})
    return {"ok": sent > 0, "sent": sent}


class MobileKeySyncBody(BaseModel):
    device_id: Optional[str] = None


@app.post("/api/mobile/sync-keys")
async def api_mobile_sync_keys(body: MobileKeySyncBody) -> Dict[str, Any]:
    """PC bấm đồng bộ: lấy API key của điện thoại, chỉ thêm key chưa có, key trùng bỏ qua."""
    result = await _require_bridge().request_keys(body.device_id)
    if result.get("ok"):
        result["config"] = store.get_public_config()
    return result


class MobileFilesSendBody(BaseModel):
    paths: List[str]
    device_id: Optional[str] = None


@app.get("/api/mobile/files")
async def api_mobile_files() -> Dict[str, Any]:
    return _require_bridge().files.public()


@app.post("/api/mobile/files/send")
async def api_mobile_files_send(body: MobileFilesSendBody) -> Dict[str, Any]:
    """Gửi ảnh, video trên PC xuống một điện thoại đang kết nối."""
    bridge = _require_bridge()
    if body.device_id:
        client = bridge.clients.get(body.device_id)
    else:
        client = next(iter(bridge.clients.values()), None)
    if client is None:
        raise HTTPException(status_code=409, detail="Chưa có điện thoại nào kết nối.")
    if not body.paths:
        raise HTTPException(status_code=400, detail="Chưa chọn tệp nào.")
    return await bridge.files.send_paths(body.paths, client)


@app.post("/api/mobile/files/clear")
async def api_mobile_files_clear() -> Dict[str, Any]:
    """Xóa danh sách đã xong khỏi giao diện (không xóa tệp trên ổ đĩa)."""
    bridge = _require_bridge()
    bridge.files.clear_finished()
    return bridge.files.public()


@app.post("/api/mobile/files/cancel-all")
async def api_mobile_files_cancel_all() -> Dict[str, Any]:
    return {"ok": True, "canceled": await _require_bridge().files.cancel_all()}


@app.post("/api/mobile/files/open-dir")
async def api_mobile_files_open_dir() -> Dict[str, Any]:
    """Tạo thư mục nhận nếu chưa có, để giao diện mở được ngay."""
    folder = _require_bridge().files.receive_dir()
    try:
        folder.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise HTTPException(status_code=400, detail=f"Không mở được thư mục {folder}: {exc.strerror or exc}")
    return {"ok": True, "path": str(folder)}


@app.post("/api/mobile/files/{transfer_id}/cancel")
async def api_mobile_files_cancel(transfer_id: str) -> Dict[str, Any]:
    return {"ok": await _require_bridge().files.cancel(transfer_id)}


@app.get("/api/mobile/files/thumb/{transfer_id}")
async def api_mobile_files_thumb(transfer_id: str) -> Response:
    data = await asyncio.to_thread(_require_bridge().files.thumbnail, transfer_id)
    if data is None:
        raise HTTPException(status_code=404, detail="Không có ảnh thu nhỏ.")
    return Response(content=data, media_type="image/jpeg", headers={"Cache-Control": "max-age=3600"})


@app.get("/api/mobile/camera/latest")
async def api_mobile_camera_latest() -> Dict[str, Any]:
    cam = _require_bridge().latest_camera
    return {"frame": cam}


@app.websocket("/ws/agent")
async def ws_agent(websocket: WebSocket) -> None:
    origin = (websocket.headers.get("origin") or "").strip()
    if origin and origin not in ALLOWED_ORIGINS and not origin.startswith("file://"):
        await websocket.close(code=4403)
        return
    tok = (websocket.query_params.get("token") or "").strip()
    if not tok or not secrets.compare_digest(tok, AUTH_TOKEN):
        await websocket.close(code=4401)
        return
    await websocket.accept()
    active_sockets.add(websocket)
    try:
        await websocket.send_json({"type": "state_sync", "state": engine.get_state(), "timers": timers.state()})
        while True:
            data = await websocket.receive_json()
            msg_type = data.get("type")
            if msg_type == "start_run":
                prompt = str(data.get("prompt", "")).strip()
                if not prompt:
                    continue
                session_id = data.get("session_id")
                if not session_id or not store.get_session(session_id):
                    session = store.create_session()
                    session_id = session["id"]
                await engine.start_run(
                    session_id=session_id,
                    user_prompt=prompt,
                    emit=broadcast,
                    time_limit_sec=data.get("time_limit_sec"),
                    autonomy_mode=data.get("autonomy_mode"),
                    chat_mode=str(data.get("chat_mode") or "agent"),
                    chat_search=bool(data.get("chat_search", False)),
                    chat_thinking=bool(data.get("chat_thinking", False)),
                    attachment=data.get("attachment"),
                    folder_path=data.get("folder_path"),
                    reference_images=data.get("reference_images"),
                    aspect_ratio=str(data.get("aspect_ratio") or "1:1"),
                )
            elif msg_type == "stop":
                await engine.stop("Người dùng bấm nút Dừng.", data.get("session_id"))
            elif msg_type == "approval":
                engine.resolve_approval(str(data.get("decision", "deny")), data.get("session_id"))
            elif msg_type == "resume_quota":
                await engine.resume(broadcast)
    except WebSocketDisconnect:
        active_sockets.discard(websocket)
    except Exception:
        active_sockets.discard(websocket)


if __name__ == "__main__":
    import uvicorn
    if sys.stdout is None:
        sys.stdout = open(os.devnull, "w", encoding="utf-8")
    if sys.stderr is None:
        sys.stderr = open(os.devnull, "w", encoding="utf-8")
    uvicorn.run(app, host="127.0.0.1", port=8765, log_config=None)
