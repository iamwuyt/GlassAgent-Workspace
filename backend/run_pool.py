"""Chạy song song nhiều phiên: mỗi phiên một AgentEngine riêng, chung cấu hình, key và MCP.

Chuột, bàn phím và màn hình chỉ có một, nên mỗi lúc chỉ một phiên được chạy chế độ Agent.
Trò chuyện, tạo ảnh, Dựng Web và Viết Code thì chạy cùng nhau được.
"""
from __future__ import annotations

from typing import Any, Awaitable, Callable, Dict, List, Optional

from agent_engine import AgentEngine

EmitFn = Callable[[Dict[str, Any]], Awaitable[None]]
MAX_PARALLEL = 4


class RunPool:
    def __init__(self, new_engine: Callable[[], AgentEngine]) -> None:
        self._new_engine = new_engine
        self._runs: Dict[str, AgentEngine] = {}
        self._modes: Dict[str, str] = {}
        self._desktop: Optional[AgentEngine] = None  # dùng lại giữa các lượt để giữ cửa sổ Chrome đang mở

    # ---------- xem ----------
    def _active(self) -> Dict[str, AgentEngine]:
        return {sid: e for sid, e in self._runs.items() if e.status != "idle"}

    def _desktop_run(self) -> Optional[AgentEngine]:
        """Phiên đang điều khiển máy tính, nếu có."""
        return next((e for sid, e in self._active().items() if self._modes.get(sid) == "agent"), None)

    def _pick(self, session_id: Optional[str], status: str) -> Optional[AgentEngine]:
        """Phiên được chỉ định; không chỉ định thì phiên đang ở đúng trạng thái cần xử lý."""
        if session_id:
            return self._runs.get(session_id)
        return next((e for e in self._active().values() if e.status == status), None)

    def busy_reason(self, session_id: Optional[str], chat_mode: str = "agent") -> str:
        active = self._active()
        if session_id in active:
            return "Cuộc trò chuyện này đang chạy dở. Hãy dừng trước khi gửi câu mới."
        if chat_mode == "agent" and self._desktop_run():
            return "Agent đang điều khiển máy tính cho một việc khác. Bạn vẫn trò chuyện, tạo ảnh hay viết code được trong lúc chờ."
        if len(active) >= MAX_PARALLEL:
            return f"Đang có {MAX_PARALLEL} việc chạy cùng lúc. Hãy chờ một việc xong rồi gửi tiếp."
        return ""

    def was_stopped(self, session_id: str) -> bool:
        engine = self._runs.get(session_id)
        return bool(engine and engine.was_stopped)

    def get_state(self) -> Dict[str, Any]:
        """Trạng thái chung (ưu tiên phiên điều khiển máy tính), kèm từng phiên đang chạy ở `runs`."""
        active = self._active()
        runs: List[Dict[str, Any]] = [{**e.get_state(), "session_id": sid, "chat_mode": self._modes.get(sid, "agent")} for sid, e in active.items()]
        main = self._desktop_run() or next(iter(active.values()), None)
        if main is None:
            return {"status": "idle", "running": False, "paused": False, "session_id": None, "remaining_sec": 0, "time_limit_sec": 0, "problem": None, "runs": []}
        return {**main.get_state(), "runs": runs}

    # ---------- chạy ----------
    async def start_run(self, session_id: str, user_prompt: str, emit: EmitFn, chat_mode: str = "agent", **options: Any) -> bool:
        reason = self.busy_reason(session_id, chat_mode)
        if reason:
            await emit({"type": "error", "busy": True, "session_id": session_id, "message": reason})
            return False
        self._runs = self._active()
        if chat_mode == "agent":
            engine = self._desktop = self._desktop or self._new_engine()
        else:
            engine = self._new_engine()
        self._runs[session_id] = engine
        self._modes[session_id] = chat_mode
        await engine.settled()

        async def tagged(evt: Dict[str, Any]) -> None:
            await emit({"session_id": session_id, **evt})

        await engine.start_run(session_id=session_id, user_prompt=user_prompt, emit=tagged, chat_mode=chat_mode, **options)
        return True

    async def stop(self, reason: str, session_id: Optional[str] = None) -> None:
        """Dừng một phiên; không chỉ định thì dừng tất cả (phím tắt dừng khẩn cấp)."""
        for sid, engine in self._active().items():
            if session_id in (None, sid):
                await engine.stop(reason)

    def _tag(self, engine: AgentEngine, emit: EmitFn) -> EmitFn:
        sid = next(s for s, e in self._runs.items() if e is engine)

        async def tagged(evt: Dict[str, Any]) -> None:
            await emit({"session_id": sid, **evt})
        return tagged

    async def pause(self, emit: EmitFn, session_id: Optional[str] = None) -> bool:
        engine = self._runs.get(session_id) if session_id else self._desktop_run()
        return bool(engine) and await engine.pause(self._tag(engine, emit))

    async def resume(self, emit: EmitFn, session_id: Optional[str] = None) -> None:
        """Tiếp tục phiên người dùng tạm dừng. Nếu không có, cho mọi phiên đang chờ nguồn AI thử lại, vì chúng dùng chung key."""
        engine = self._pick(session_id, "paused_user")
        if engine and engine.status == "paused_user":
            await engine.resume_user(self._tag(engine, emit))
            return
        for waiting in self._active().values():
            if waiting.status == "paused_quota":
                waiting.resume_after_quota()

    def resolve_approval(self, decision: str, session_id: Optional[str] = None) -> None:
        engine = self._pick(session_id, "awaiting_approval")
        if engine:
            engine.resolve_approval(decision)
