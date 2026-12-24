"""Nhóm 20: quản lý chính GlassAgent."""
from __future__ import annotations

import json
import re
import shutil
import time
from pathlib import Path
from typing import Any, Callable, Dict, List, Tuple

import run_log

from . import files, video, windows
from .registry import Context, LocalError, Reply, action
from .router import Match

TIMBRES = {"glass": "Thủy tinh", "water": "Giọt nước", "minimal": "Tối giản"}
MAX_IMPORT = 5 * 1024 ** 2
FIELDS = ("title", "keywords", "preferred_mode", "steps", "fallback_notes", "prompt_template")


@action("191")
def mini_bar(m: Match, _ctx: Context) -> Reply:
    small = m.op == "small"
    return Reply("Đã thu về Mini-Bar." if small else "Đã mở lại cửa sổ đầy đủ.", show={"what": "minibar", "kind": m.op})


@action("192")
def orb(m: Match, _ctx: Context) -> Reply:
    return Reply("Đã chuyển sang bong bóng nổi." if m.op == "orb" else "Đã chuyển sang Mini-Bar.", show={"what": "minibar", "kind": m.op})


def _setting(ctx: Context, label: str, key: str, value: Any) -> None:
    before = ctx.store.config["settings"].get(key)
    ctx.store.update_settings({key: value})
    ctx.on_undo(label, lambda: ctx.store.update_settings({key: before}))


@action("193")
def sounds(m: Match, ctx: Context) -> str:
    _setting(ctx, "Tắt hoặc bật tiếng Lumi", "glass_sound", m.op == "on")
    return "Đã bật lại tiếng của Lumi." if m.op == "on" else "Đã tắt mọi tiếng của Lumi. Chuông hẹn giờ vẫn kêu."


@action("194")
def timbre(m: Match, ctx: Context) -> Reply:
    _setting(ctx, "Đổi chất âm Lumi", "sound_timbre", m.op)
    return Reply(f"Lumi dùng chất âm {TIMBRES[m.op]}.", show={"what": "sfx", "name": "done"})


@action("195")
def face(m: Match, _ctx: Context) -> Reply:
    return Reply("Lumi vừa đổi nét mặt." if m.op == "random" else "Lumi đã về nhịp thở bình thường.", show={"what": "face", "kind": m.op})


# ---------- sao lưu ----------
@action("196")
def backup(_m: Match, ctx: Context) -> str:
    data = ctx.store.export_backup(include_keys=False, include_sessions=False)
    for server in data["config"].get("mcp_servers") or []:  # nhiều máy chủ MCP cất mã truy cập ở đây
        for secret in ("env", "headers"):
            if isinstance(server, dict) and server.get(secret):
                server[secret] = {key: "" for key in server[secret]}
    path = files.free_name(files.home() / f"Sao lưu GlassAgent {files.stamp()}.json")
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    ctx.on_undo("Sao lưu GlassAgent", lambda: files.discard(path))
    return f"Đã lưu quy trình, trí nhớ, lịch và cài đặt vào {path}. Tệp không có API key và không có nội dung trò chuyện."


def _playbooks(data: Any) -> List[Dict[str, Any]]:
    """Các quy trình trong tệp: bản sao lưu GlassAgent, Kĩ Năng điện thoại, một quy trình hoặc một danh sách."""
    import skill_sync

    if isinstance(data, dict) and isinstance(data.get("skill"), dict) and isinstance(data["skill"].get("steps"), list):
        return [skill_sync.skill_to_playbook(data["skill"])]
    found = data.get("playbooks", [data]) if isinstance(data, dict) else data
    out = []
    for item in found if isinstance(found, list) else []:
        if not isinstance(item, dict) or not str(item.get("title") or "").strip() or not isinstance(item.get("steps"), list):
            continue
        if isinstance(item.get("android_skill"), dict) and isinstance(item["android_skill"].get("steps"), list):
            out.append(skill_sync.skill_to_playbook(item["android_skill"]))
            continue
        # Chỉ nhận những ô cần cho một quy trình, mã mới để không đè lên quy trình đang có.
        clean = {key: item[key] for key in FIELDS if key in item}
        clean["steps"] = [str(step)[:1000] for step in item["steps"][:60]]
        clean["title"] = str(item["title"]).strip()[:80]
        out.append({**clean, "id": f"nhap_{time.time_ns()}_{len(out)}", "source": "imported", "updated_at": time.time()})
    return out


def _file_to_import() -> Path:
    try:
        chosen = [p for p in files.explorer()[1] if p.is_file() and p.suffix.lower() == ".json"]
    except LocalError:
        chosen = []
    if len(chosen) > 1:
        raise LocalError("Bạn chọn một tệp .json thôi nhé.")
    if chosen:
        return chosen[0]
    raise LocalError("Bạn chọn tệp quy trình .json trong File Explorer rồi ra lệnh lại nhé.")


@action("197")
def bring_in(_m: Match, ctx: Context) -> str:
    path = _file_to_import()
    if path.stat().st_size > MAX_IMPORT:
        raise LocalError(f"\"{path.name}\" nặng quá, không giống tệp quy trình.")
    try:
        found = _playbooks(json.loads(path.read_text(encoding="utf-8-sig")))
    except (ValueError, RecursionError, TypeError) as exc:
        raise LocalError(f"\"{path.name}\" không phải tệp quy trình của GlassAgent.") from exc
    if not found:
        raise LocalError(f"Không thấy quy trình nào trong \"{path.name}\".")
    have = {re.sub(r"\s+", " ", str(p.get("title") or "")).strip().lower() for p in ctx.store.list_playbooks()}
    fresh = [p for p in found if p["title"].strip().lower() not in have][:40]
    for playbook in fresh:
        ctx.store.upsert_playbook(playbook)
    if not fresh:
        return "Các quy trình trong tệp này bạn đều có rồi."
    ctx.on_undo("Nhập quy trình", lambda: [ctx.store.delete_playbook(p["id"]) for p in fresh])
    skipped = f" Bỏ qua {len(found) - len(fresh)} quy trình trùng tên." if len(found) > len(fresh) else ""
    return (f"Đã nhập {len(fresh)} quy trình: " + ", ".join(p["title"] for p in fresh[:5]) + (" và các quy trình khác" if len(fresh) > 5 else "")
            + f".{skipped} Mình chỉ lấy quy trình, cài đặt trong tệp để nguyên. Bạn đọc qua các bước trước khi chạy nhé.")


# ---------- nhật ký ----------
def last_log() -> Tuple[str, List[Dict[str, Any]]]:
    """Nhật ký của phiên Agent chạy gần nhất; chưa từng chạy Agent thì lấy phiên có lệnh tại máy gần nhất."""
    from .runner import LABEL

    folder = run_log._path("x").parent
    newest = sorted(folder.glob("*.jsonl"), key=lambda p: -p.stat().st_mtime)[:50]
    logs = [(p.stem, run_log.read(p.stem)) for p in newest]
    for sid, entries in logs:
        if any(e.get("kind") == "step" and not str(e.get("title", "")).endswith(LABEL) for e in entries):
            return sid, entries
    found = next(((sid, entries) for sid, entries in logs if entries), None)
    if not found:
        raise LocalError("Chưa có nhật ký nào.")
    return found


@action("198")
def open_log(_m: Match, _ctx: Context) -> Reply:
    return Reply("Đã mở nhật ký gần nhất.", show={"what": "log", "session": last_log()[0]})


@action("199")
def save_log(_m: Match, ctx: Context) -> str:
    sid, entries = last_log()
    path = files.free_name(files.home() / f"Nhật ký {files.stamp()}.json")
    path.write_text(json.dumps({"app": "GlassAgent", "session": sid, "entries": entries}, ensure_ascii=False, indent=2), encoding="utf-8")
    ctx.on_undo("Xuất nhật ký", lambda: files.discard(path))
    return f"Đã lưu {len(entries)} dòng nhật ký vào {path}. Chữ Agent gõ hộ không được ghi lại, nhưng bạn vẫn nên đọc qua trước khi gửi."


# ---------- tự kiểm tra ----------
def _can(job: Callable[[], Any]) -> bool:
    try:
        job()
        return True
    except (OSError, RuntimeError):
        return False


def _device(kind: Callable[[], Any]) -> Callable[[], None]:
    def job() -> None:
        with kind():
            pass
    return job


@action("200")
def self_check(_m: Match, ctx: Context) -> str:
    import lan_doctor

    bridge, folder = ctx.bridge(), Path(ctx.store.data_dir)
    keys = sum(len([k for k in (p.get("keys") or []) if k.get("enabled", True)]) for p in (ctx.store.config.get("providers") or {}).values() if isinstance(p, dict))
    if bridge and bridge.running:
        found = lan_doctor.check(bridge.port, bridge.pairing()["host"])
        blocked = found.get("firewall") == "blocked"
        lan = (not blocked, f"Cổng LAN {bridge.port}: " + ("Tường lửa đang chặn, vào Cài đặt, Thiết bị bấm Mở cổng" if blocked else f"đang mở, {len(bridge.clients)} máy đang nối"))
    else:
        lan = (False, "Nối điện thoại: đang tắt")
    rows = [
        (_can(_device(windows.Speaker)), "Loa"), (_can(_device(windows.Microphone)), "Micro"),
        (_can(windows.app_windows), "Xem và sắp xếp cửa sổ"), (_can(windows.read_clipboard), "Clipboard"),
        lan, (keys > 0, f"API key: {keys} key đang bật" if keys else "API key: chưa có, Agent và Trò chuyện chưa chạy được"),
        (_can(video.find), "FFmpeg cho các lệnh video"), (shutil.disk_usage(folder).free > 1024 ** 3, f"Ổ đĩa còn trống {files.size(shutil.disk_usage(folder).free)}"),
    ]
    bad = sum(not ok for ok, _ in rows)
    return ("Mọi thứ đều ổn:" if not bad else f"Có {bad} mục cần xem lại:") + "\n" + "\n".join(f"{'Được' if ok else 'Chưa'}: {name}" for ok, name in sorted(rows, key=lambda r: r[0]))
