"""Nối bộ nhận diện với phiên trò chuyện: hỏi duyệt việc Tầng Cam, chạy tác vụ, ghi nhật ký, báo giao diện."""
from __future__ import annotations

import asyncio
import datetime as dt
import logging
import subprocess
import threading
import time
import uuid
from typing import Any, Awaitable, Callable, Coroutine, Dict, List, Optional, Set

import run_log

from . import registry, router
from .clipboard import History
from .habits_store import HabitStore

log = logging.getLogger(__name__)
LABEL = "Cục bộ · 0 token"
EmitFn = Callable[[Dict[str, Any]], Awaitable[None]]
CHANGES_SETTINGS = ("08", "10", "80", "91", "96", "97", "100", "158", "193", "194", "330", "415", "460", "494", "495", "499", "500")


class LocalAsk:
    """Một việc đang chờ người dùng duyệt hoặc chọn. Đứng chung danh sách với AgentEngine nên có cùng các hàm RunPool cần.

    `others` khác None: Lumi hỏi lại vì câu dễ nhầm, kèm tên tối đa hai lệnh gần nghĩa khác.
    """

    def __init__(self, session_id: str, name: str, description: str, others: Optional[List[str]] = None) -> None:
        self.session_id, self.status, self.was_stopped, self.stopping = session_id, "awaiting_approval", False, threading.Event()
        self.asking = {"step": 1, "action": {"type": "local", "name": name}, "description": description, "can_always": False,
                       **({} if others is None else {"others": others})}
        self._choices = {"allow_once": "run", "allow_always": "run", **({} if others is None else {"ai": "ai", **{f"other_{i}": str(i) for i in range(1, len(others) + 1)}})}
        self._answer: asyncio.Future[str] = asyncio.get_running_loop().create_future()

    async def choice(self) -> str:
        """"run": chạy lệnh đang hỏi, "1" hoặc "2": chạy lệnh gần nghĩa, "ai": để AI xử lý, "": không làm."""
        try:
            return await self._answer
        finally:
            self.status = "running"

    def resolve_approval(self, decision: str) -> None:
        if not self._answer.done():
            self._answer.set_result(self._choices.get(decision, ""))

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
        self.habits = HabitStore(store.data_dir / "habits.json", registry.PLATFORM)
        self._tasks: Set[asyncio.Task] = set()

    @staticmethod
    def match(prompt: str) -> Optional[router.Match]:
        return router.match(prompt, registry.PLATFORM)

    def asked(self, session_id: str) -> bool:
        """Lumi vừa hỏi lại trong phiên này, nên câu kế tiếp là lời đáp chứ không phải lệnh tại máy."""
        messages = (self.ctx.store.get_session(session_id) or {}).get("messages") or []
        return bool(messages) and bool(messages[-1].get("asks"))

    def guess(self, prompt: str, sure: bool = False, near: bool = True) -> Optional[router.Guess]:
        """Lệnh đã hiểu. `sure`: người dùng đã xác nhận ở máy kia, hoặc lệnh chạy theo lịch, nên không hỏi lại."""
        if sure:
            found = self.match(prompt)
            return router.Guess(found) if found else None
        return router.guess(prompt, registry.PLATFORM, near=near and self.ctx.store.config["settings"].get("local_confirm", "auto") != "off", habits=self.habits)

    def _learn(self, guess: router.Guess, session_id: str, prompt: str, picked: Optional[router.Match]) -> None:
        """Nhớ lựa chọn trên thẻ hỏi lại. Câu rõ ràng mà bấm "Chạy ngay" thì không có gì để học, phiên tạm thì không ghi lại gì."""
        clear = picked == guess.best and not guess.learned and not guess.must_ask("auto")
        if not clear and not (self.ctx.store.get_session(session_id) or {}).get("temp"):
            self.habits.learn(prompt, picked)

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

    async def confirm(self, guess: router.Guess, session_id: str, prompt: str, emit: EmitFn, chat_mode: str,
                      hold: Callable[[LocalAsk], None], to_ai: Callable[[], Awaitable[Any]]) -> bool:
        """Lumi hỏi lại rồi mới chạy. False: không cần hỏi. Phần còn lại chạy nền khi có câu trả lời."""
        settings = self.ctx.store.config["settings"]
        if not guess.must_ask(settings.get("local_confirm", "auto"), settings.get("orange_ask", True)):
            if guess.learned:
                self.habits.used(prompt)
            return False
        now = dt.datetime.now()
        ask = LocalAsk(session_id, guess.best.name, router.question(guess.best, now), [router.label(m, now) for m in guess.others])
        hold(ask)
        self.ctx.store.set_session_mode(session_id, chat_mode)
        self.ctx.store.append_message(session_id, {"role": "user", "content": prompt, "ts": time.time()})
        await emit({"type": "approval_required", "session_id": session_id, "request_id": uuid.uuid4().hex[:8], "thought": "", "action_type": "local",
                    "action_desc": ask.asking["description"], "screenshot": None, **ask.asking})
        self._later(self._chosen(ask, guess, prompt, emit, chat_mode, hold, to_ai))
        return True

    async def _chosen(self, ask: LocalAsk, guess: router.Guess, prompt: str, emit: EmitFn, chat_mode: str,
                      hold: Callable[[LocalAsk], None], to_ai: Callable[[], Awaitable[Any]]) -> None:
        try:
            choice = await ask.choice()
        finally:
            ask.status = "idle"
        if not choice:
            await self._report(guess.best, ask.session_id, prompt, emit, registry.Reply("Mình dừng ở đây, chưa làm gì cả."), False, time.time())
            return
        found = guess.others[int(choice) - 1] if choice.isdigit() else guess.best
        self._learn(guess, ask.session_id, prompt, None if choice == "ai" else found)
        if choice == "ai" or not await self.run(found, ask.session_id, prompt, emit, chat_mode, hold, told=True):
            self.ctx.store.take_back(ask.session_id, prompt)  # AI tự ghi lại câu này khi bắt đầu
            await to_ai()

    async def run(self, found: router.Match, session_id: str, prompt: str, emit: EmitFn, chat_mode: str,
                  hold: Callable[[LocalAsk], None] = lambda _ask: None, told: bool = False) -> bool:
        """Chạy tác vụ. False: máy này không làm được theo cách có sẵn, hãy để AI xử lý. `told`: câu nói đã ghi vào phiên rồi.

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
        if not told:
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
            if await ask.choice():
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
