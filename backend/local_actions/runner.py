"""Nối bộ nhận diện với phiên trò chuyện: hỏi duyệt việc Tầng Cam, chạy tác vụ, ghi nhật ký, báo giao diện."""
from __future__ import annotations

import asyncio
import logging
import subprocess
import threading
import time
import uuid
from typing import Any, Awaitable, Callable, Coroutine, Dict, Optional, Set

import run_log

from . import registry, router
from .clipboard import History

log = logging.getLogger(__name__)
LABEL = "Cục bộ · 0 token"
EmitFn = Callable[[Dict[str, Any]], Awaitable[None]]
CHANGES_SETTINGS = ("08", "10", "80", "91", "96", "97", "100", "158", "193", "194", "330", "415", "460", "494", "495", "499", "500")


class LocalAsk:
    """Một việc Tầng Cam đang chờ người dùng duyệt. Đứng chung danh sách với AgentEngine nên có cùng các hàm RunPool cần."""

    def __init__(self, session_id: str, name: str, description: str) -> None:
        self.session_id, self.status, self.was_stopped, self.stopping = session_id, "awaiting_approval", False, threading.Event()
        self.asking = {"step": 1, "action": {"type": "local", "name": name}, "description": description, "can_always": False}
        self._answer: asyncio.Future[bool] = asyncio.get_running_loop().create_future()

    async def allowed(self) -> bool:
        try:
            return await self._answer
        finally:
            self.status = "running"

    def resolve_approval(self, decision: str) -> None:
        if not self._answer.done():
            self._answer.set_result(decision in ("allow_once", "allow_always"))

    async def stop(self, _reason: str = "") -> None:
        self.was_stopped = True
        self.stopping.set()
        self.resolve_approval("deny")

    async def pause(self, _emit: Any = None) -> bool:
        return False

    async def settled(self) -> None:
        pass

    def get_state(self) -> Dict[str, Any]:
        return {
            "status": self.status, "running": True, "paused": False, "session_id": self.session_id, "remaining_sec": None, "time_limit_sec": 0,
            "problem": None, "approval": self.asking if self.status == "awaiting_approval" else None, "guard": None,
        }


class LocalRunner:
    def __init__(self, store: Any, timers: Any, bridge: Callable[[], Any] = lambda: None) -> None:
        self.ctx = registry.Context(store, timers, History(), bridge)
        self._tasks: Set[asyncio.Task] = set()

    @staticmethod
    def match(prompt: str) -> Optional[router.Match]:
        return router.match(prompt, registry.PLATFORM)

    async def _attempt(self, work: Callable[..., Any], *args: Any) -> tuple[Any, bool]:
        try:
            return await asyncio.to_thread(work, *args), True
        except registry.HandOver:
            raise
        except (RuntimeError, OSError, subprocess.SubprocessError) as exc:
            return registry.Reply(str(exc) or "Windows không cho làm việc này lúc này."), False
        except Exception:
            log.exception("Tác vụ tại máy bị lỗi")
            return registry.Reply("Mình gặp lỗi lạ khi làm việc này nên đã dừng lại. Bạn gửi báo lỗi trong Cài đặt giúp mình nhé."), False

    async def run(self, found: router.Match, session_id: str, prompt: str, emit: EmitFn, chat_mode: str,
                  hold: Callable[[LocalAsk], None] = lambda _ask: None) -> bool:
        """Chạy tác vụ. False: máy này không làm được theo cách có sẵn, hãy để AI xử lý (chưa ghi gì vào phiên).

        `hold` nhận việc đang chờ duyệt; lúc đó hàm trả về ngay, phần còn lại chạy nền khi có câu trả lời.
        """
        store, started = self.ctx.store, time.time()
        self.ctx.loop = asyncio.get_running_loop()
        plan, waiting = None, registry.SLOW.get(found.act, "")
        try:
            if waiting:
                pass
            elif found.act in registry.PLANS:
                plan, ok = await self._attempt(registry.PLANS[found.act], found, self.ctx)
                if ok and not (plan.ask and store.config["settings"].get("orange_ask", True)):
                    plan, ok = await self._attempt(registry.call, self.ctx, found.name, plan.do)
            else:
                plan, ok = await self._attempt(registry.run, found, self.ctx)
        except registry.HandOver:
            return False
        store.set_session_mode(session_id, chat_mode)
        store.append_message(session_id, {"role": "user", "content": prompt, "ts": started})
        if waiting:
            job = LocalAsk(session_id, found.name, "")
            job.status = "running"
            hold(job)
            await emit({"type": "status", "session_id": session_id, "status": "running", "message": waiting})
            self._later(self._work(job, found, prompt, emit))
            return True
        if isinstance(plan, registry.Reply):
            await self._report(found, session_id, prompt, emit, plan, ok, started)
            return True
        ask = LocalAsk(session_id, found.name, plan.ask)
        hold(ask)
        await emit({"type": "approval_required", "session_id": session_id, "request_id": uuid.uuid4().hex[:8], "thought": "", "action_type": "local",
                    "action_desc": plan.ask, "screenshot": None, **ask.asking})
        self._later(self._after(ask, plan, found, prompt, emit))
        return True

    def _later(self, work: Coroutine[Any, Any, None]) -> None:
        task = asyncio.create_task(work)
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    async def _work(self, job: LocalAsk, found: router.Match, prompt: str, emit: EmitFn) -> None:
        started = time.time()
        registry.STOP.set(job.stopping)  # mỗi asyncio.Task có bản riêng, luồng phụ nhận theo
        try:
            reply, ok = await self._attempt(registry.run, found, self.ctx)
        finally:
            job.status = "idle"
        await self._report(found, job.session_id, prompt, emit, reply, ok, started)

    async def _after(self, ask: LocalAsk, plan: registry.Plan, found: router.Match, prompt: str, emit: EmitFn) -> None:
        try:
            if await ask.allowed():
                started = time.time()
                reply, ok = await self._attempt(registry.call, self.ctx, found.name, plan.do)
            else:
                started, reply, ok = time.time(), registry.Reply("Bạn không cho phép nên mình chưa làm gì cả."), False
        finally:
            ask.status = "idle"
        await self._report(found, ask.session_id, prompt, emit, reply, ok, started)

    async def _report(self, found: router.Match, session_id: str, prompt: str, emit: EmitFn, reply: registry.Reply, ok: bool, started: float) -> None:
        store = self.ctx.store
        message = {
            "role": "assistant", "agent": "local", "agentName": "Cục bộ", "target": "", "model": "0 token", "indent": False,
            "content": reply.text, "ts": time.time(), "local": True, **({"screenshot": reply.image} if reply.image else {}),
        }
        store.append_message(session_id, message)
        entries = []
        try:
            log = run_log.RunLog(session_id, prompt)
            entries += log.step(found.tier, "ok" if ok else "error", title=f"{found.name} · {LABEL}", ms=int((time.time() - started) * 1000), result=reply.text)
            entries += log.end("done" if ok else "failed")
        except OSError:  # ổ đĩa đầy: việc đã làm xong rồi, chỉ thiếu dòng nhật ký
            pass
        await emit({"type": "agent_message", "session_id": session_id, **message})
        await emit({"type": "log_added", "session_id": session_id, "entries": entries})
        if found.act in CHANGES_SETTINGS and ok:
            await emit({"type": "settings_changed", "config": store.get_public_config()})
        await self.ctx.timers.flush()
        await emit({"type": "run_finished", "session_id": session_id, "status": "idle", "local": found.id, "ok": ok, "pill": reply.pill, "show": reply.show if ok else {}})
