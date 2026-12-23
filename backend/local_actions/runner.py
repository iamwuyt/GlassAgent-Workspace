"""Nối bộ nhận diện với phiên trò chuyện: chạy tác vụ, ghi nhật ký, báo giao diện."""
from __future__ import annotations

import asyncio
import subprocess
import time
from typing import Any, Awaitable, Callable, Dict, Optional

import run_log

from . import registry, router

LABEL = "Cục bộ · 0 token"
EmitFn = Callable[[Dict[str, Any]], Awaitable[None]]


class LocalRunner:
    def __init__(self, store: Any, timers: Any) -> None:
        self.ctx = registry.Context(store, timers)

    @staticmethod
    def match(prompt: str) -> Optional[router.Match]:
        return router.match(prompt, registry.PLATFORM)

    async def run(self, found: router.Match, session_id: str, prompt: str, emit: EmitFn, chat_mode: str) -> bool:
        """Chạy tác vụ. False: máy này không làm được theo cách có sẵn, hãy để AI xử lý (chưa ghi gì vào phiên)."""
        store, started = self.ctx.store, time.time()
        try:
            text, ok = await asyncio.to_thread(registry.run, found, self.ctx), True
        except registry.HandOver:
            return False
        except (RuntimeError, OSError, subprocess.SubprocessError) as exc:
            text, ok = str(exc) or "Windows không cho làm việc này lúc này.", False
        store.set_session_mode(session_id, chat_mode)
        store.append_message(session_id, {"role": "user", "content": prompt, "ts": started})
        message = {
            "role": "assistant", "agent": "local", "agentName": "Cục bộ", "target": "", "model": "0 token", "indent": False,
            "content": text, "ts": time.time(), "local": True,
        }
        store.append_message(session_id, message)
        entries = []
        try:
            log = run_log.RunLog(session_id, prompt)
            entries += log.step(found.tier, "ok" if ok else "error", title=f"{found.name} · {LABEL}", ms=int((time.time() - started) * 1000), result=text)
            entries += log.end("done" if ok else "failed")
        except OSError:  # ổ đĩa đầy: việc đã làm xong rồi, chỉ thiếu dòng nhật ký
            pass
        await emit({"type": "agent_message", "session_id": session_id, **message})
        await emit({"type": "log_added", "session_id": session_id, "entries": entries})
        if found.id in ("08", "10") and ok:
            await emit({"type": "settings_changed", "config": store.get_public_config()})
        await self.ctx.timers.flush()
        await emit({"type": "run_finished", "session_id": session_id, "status": "idle", "local": found.id, "ok": ok})
        return True
