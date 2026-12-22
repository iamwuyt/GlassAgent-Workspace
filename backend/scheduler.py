from __future__ import annotations

import asyncio
import datetime
from pathlib import Path
import time
from typing import Any, Callable, Coroutine, Dict, Optional, Set

from config_store import ConfigStore

EmitFn = Callable[[Dict[str, Any]], Coroutine[Any, Any, None]]
TEMP_EXTS = {".tmp", ".crdownload", ".part", ".download"}


class AgentScheduler:
    """Background cron, interval, and folder-watch trigger runner."""

    def __init__(self, store: ConfigStore, engine: Any, broadcast: EmitFn) -> None:
        self.store = store
        self.engine = engine
        self.broadcast = broadcast
        self._task: Optional[asyncio.Task] = None
        self._stop_event = asyncio.Event()
        self._seen_files: Dict[str, Set[str]] = {}
        self._daily_ran_date: Dict[str, str] = {}

    def start(self) -> None:
        if self._task and not self._task.done():
            return
        self._stop_event.clear()
        self._snapshot_existing_watch_folders()
        self._task = asyncio.create_task(self._loop())

    async def stop(self) -> None:
        self._stop_event.set()
        if self._task and not self._task.done():
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass

    def snapshot_schedule(self, sch: Dict[str, Any]) -> None:
        if sch.get("trigger_type") == "folder_watch":
            wp = Path(sch.get("watch_path") or (Path.home() / "Downloads"))
            if wp.exists() and wp.is_dir():
                self._seen_files[sch["id"]] = {
                    p.name
                    for p in wp.iterdir()
                    if p.is_file() and p.suffix.lower() not in TEMP_EXTS
                }

    def _snapshot_existing_watch_folders(self) -> None:
        for sch in self.store.list_schedules():
            self.snapshot_schedule(sch)

    def _is_engine_busy(self) -> bool:
        st = self.engine.get_state() or {}
        return st.get("status", "idle") != "idle" or bool(st.get("running"))

    async def _execute_schedule(self, sch: Dict[str, Any], extra_context: str = "") -> bool:
        if self._is_engine_busy():
            return False
        sid = sch["id"]
        prompt = sch.get("prompt", "").strip()
        if extra_context:
            prompt = f"{prompt}\n\n{extra_context}".strip()
        if not prompt:
            return False

        now = time.time()
        self.store.update_schedule(
            sid,
            {
                "last_run_at": now,
                "last_status": "Đang chạy...",
                "next_run_at": now + int(sch.get("interval_minutes", 60)) * 60,
            },
        )
        session = self.store.create_session(f"[Lịch] {sch.get('name', 'Tự động')}")
        await self.broadcast(
            {
                "type": "schedule_triggered",
                "schedule_id": sid,
                "name": sch.get("name", ""),
                "session_id": session["id"],
            }
        )
        effective_autonomy = self.store.config.get("settings", {}).get("autonomy_mode", "approve_each")
        await self.engine.start_run(
            session_id=session["id"],
            user_prompt=prompt,
            emit=self.broadcast,
            autonomy_mode=effective_autonomy,
            unattended=True,
        )
        self.store.update_schedule(sid, {"last_status": "Đã kích hoạt"})
        return True

    async def run_now(self, schedule_id: str) -> str:
        for sch in self.store.list_schedules():
            if sch.get("id") == schedule_id:
                if self._is_engine_busy():
                    return "busy"
                started = await self._execute_schedule(sch)
                return "ok" if started else "busy"
        return "not_found" 

    async def _loop(self) -> None:
        while not self._stop_event.is_set():
            try:
                await asyncio.sleep(3.0)
                if self._stop_event.is_set():
                    break
                if self._is_engine_busy():
                    continue

                now = time.time()
                dt_now = datetime.datetime.now()
                today_str = dt_now.strftime("%Y-%m-%d")
                hhmm_now = dt_now.strftime("%H:%M")

                for sch in self.store.list_schedules():
                    if not sch.get("enabled"):
                        continue
                    sid = sch["id"]
                    ttype = sch.get("trigger_type", "interval")

                    if ttype == "interval":
                        next_at = float(sch.get("next_run_at") or 0)
                        if next_at == 0:
                            iv = max(1, int(sch.get("interval_minutes", 60)))
                            self.store.update_schedule(sid, {"next_run_at": now + iv * 60})
                        elif now >= next_at:
                            await self._execute_schedule(sch)
                            break

                    elif ttype == "daily":
                        target_hhmm = str(sch.get("daily_time", "08:00")).strip()
                        if hhmm_now == target_hhmm and self._daily_ran_date.get(sid) != today_str:
                            self._daily_ran_date[sid] = today_str
                            await self._execute_schedule(sch)
                            break

                    elif ttype == "folder_watch":
                        wp = Path(sch.get("watch_path") or (Path.home() / "Downloads"))
                        if not wp.exists() or not wp.is_dir():
                            continue
                        current_files = {
                            p.name
                            for p in wp.iterdir()
                            if p.is_file() and p.suffix.lower() not in TEMP_EXTS
                        }
                        if sid not in self._seen_files:
                            self._seen_files[sid] = current_files
                            continue
                        new_files = sorted(current_files - self._seen_files[sid])
                        if new_files:
                            paths_str = ", ".join(str(wp / fn) for fn in new_files[:3])
                            started = await self._execute_schedule(
                                sch,
                                extra_context=f"[Tệp mới phát hiện trong {wp}]: {paths_str}",
                            )
                            if started:
                                self._seen_files[sid] = current_files
                            break
                        else:
                            self._seen_files[sid] = current_files
            except asyncio.CancelledError:
                break
            except Exception:
                await asyncio.sleep(5.0)
