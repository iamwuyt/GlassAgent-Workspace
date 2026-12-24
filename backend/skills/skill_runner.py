"""Chạy lại Kĩ Năng mà không cần AI: tìm đúng nút theo tên rồi bấm.

Không thấy nút (ứng dụng vừa đổi giao diện) thì hỏi AI đúng một lần để tìm chỗ mới của nút đó, nhớ lại cho lần sau.
Mọi bước vẫn đi qua Tầng Đỏ, Tầng Cam, Smart Stop, nút Dừng và nhật ký như khi AI làm.
"""
from __future__ import annotations

import asyncio
import time
from typing import TYPE_CHECKING, Any, Awaitable, Callable, Dict, List, Optional, Tuple

import context_packer
import safety
import ui_tree
from computer_use import capture_screen_base64, describe_action, execute_action, forget_pointer, get_screen_size, mark_pointer
from context_packer import AGENT_SAFETY, LUMI_CORE, Section

from . import skill_compiler

if TYPE_CHECKING:
    from agent_engine import AgentEngine

FIND_SEC = 8.0  # chờ trang hoặc cửa sổ hiện nút trước khi coi là đã đổi giao diện
POLL_SEC = 0.4
MAX_SCROLLS = 5
MAX_HEALS = 3

HEAL_PROMPT = LUMI_CORE + "\n\n" + AGENT_SAFETY + """

VAI TRÒ LẦN NÀY: Lumi đang tự chạy lại một việc đã học. Có một bước không tìm thấy nút cũ vì giao diện vừa đổi.
Hãy tìm trên màn hình hiện tại đúng nút hoặc ô thay cho nút cũ. Chỉ chọn khi chắc chắn cùng công dụng.

LUÔN trả về ĐÚNG MỘT khối JSON hợp lệ:
{"found": true hoặc false, "element_id": số trong danh sách, "x": 0, "y": 0, "reason": "1 câu tiếng Việt"}
Chỉ điền x, y (thang 0 đến 1000 trên ảnh) khi thứ cần bấm không có trong danh sách. Không thấy thì "found": false.
"""
HEAL_EXAMPLE = '{"found":true,"element_id":12,"reason":"Nút Lưu nay đổi tên thành Lưu thay đổi."}'


class Lost(Exception):
    """Không tìm ra nút, kể cả sau khi hỏi AI."""


class SkillRunner:
    def __init__(self, engine: "AgentEngine", skill: Dict[str, Any], values: Dict[str, str], *, session_id: str, prompt: str,
                 autonomy_mode: str, emit: Callable[[Dict[str, Any]], Awaitable[None]]) -> None:
        self.engine, self.skill, self.session_id, self.prompt, self.emit = engine, skill, session_id, prompt, emit
        self.autonomy_mode = autonomy_mode
        self.steps = [skill_compiler.fill(s, values) for s in skill["steps"]]
        self.values = values
        self.page: Optional[Dict[str, Any]] = None
        self.history: List[str] = []
        self.healed: Dict[int, Dict[str, Any]] = {}
        self.heals = 0

    async def run(self) -> Dict[str, Any]:
        """"done": xong hoặc người dùng dừng; "failed": bị khóa; "fallback": cần AI làm nốt từ bước đang dở."""
        engine, answer = self.engine, ""
        forget_pointer()
        for i, step in enumerate(self.steps):
            n, web = i + 1, step["type"].startswith("cdp_")
            await engine._wait_if_paused(self.emit)
            if engine._stop_event.is_set():
                return self._stopped(i)
            if engine._out_of_time():
                return {"status": "done", "summary": f"Đã hết giới hạn thời gian tại bước {i}."}
            if not await engine._smart_stop(self.emit, self.page if web else None) or not (web or await engine._yield_mouse(self.emit)):
                return self._stopped(i)
            await self.emit({"type": "status", "status": "running", "message": f"Bước {n}: {describe_action(step)}"})
            try:
                action, view, target, healed = await self._aim(i, step)
            except Lost as lost:
                return self._stopped(i) if engine._stop_event.is_set() else {"status": "fallback", "from": i, "reason": str(lost)}

            locked = await engine._red_lock(self.emit, n, action, str(step.get("label") or ""), self.history, self.page, view=view, target=target)
            if locked is not None:
                if not locked:
                    return engine._locked_outcome(n)
                self.page = await engine._reread(None, self.page)
                continue
            # Bước cũ đã được duyệt lúc học. Tầng Cam thì lần nào cũng hỏi, nút vừa tìm lại thì theo cách hỏi đang chọn.
            verdict = await engine._request_approval_if_needed(
                autonomy_mode=self.autonomy_mode if healed else "full_auto", step_idx=n, thought=str(step.get("label") or ""), action=action,
                atype=action["type"], action_desc=describe_action(action), emit=self.emit, page=self.page, view=view, target=target, strict=True,
            )
            if verdict != "auto":
                forget_pointer()
            if verdict == "stop":
                return self._stopped(i)
            if verdict == "deny":
                await engine._log_step(self.emit, "orange", "denied", action=action)
                return {"status": "failed", "summary": f"Bạn không cho phép bước {n} ({describe_action(action)}) nên mình dừng ở đây."}
            started = time.monotonic()
            error = ""
            try:
                result = await self._do(action, view)
            except Exception as err:
                result = error = str(err)
            await engine._log_step(self.emit, "green" if verdict == "auto" else "orange", "error" if error else "ok",
                                   action=action, result=result, ms=int((time.monotonic() - started) * 1000))
            if error:
                return self._stopped(i) if engine._stop_event.is_set() else {"status": "fallback", "from": i, "reason": error}
            self.history.append(f"Bước {n}: {describe_action(action)}. Đã xong.")
            answer = result if action["type"] in ("mcp_call", "run_command") else ""
        return {"status": "done", "finished": True, "summary": answer}

    def _stopped(self, done: int) -> Dict[str, Any]:
        return {"status": "done", "summary": f"Đã dừng an toàn tại bước {done}."}

    def rest(self, start: int) -> List[str]:
        """Các bước chưa làm, viết thành lời cho AI làm nốt."""
        return [describe_action(s) for s in self.steps[start:]]

    # ---------------- tìm nút ----------------

    async def _aim(self, i: int, step: Dict[str, Any]) -> Tuple[Dict[str, Any], Optional[Dict[str, Any]], Optional[Dict[str, Any]], bool]:
        """Thao tác đã nhắm đúng chỗ: (thao tác, cửa sổ, phần tử, có phải vừa nhờ AI tìm lại không)."""
        action = {k: v for k, v in step.items() if k in skill_compiler.KEEP}
        if step["type"].startswith("cdp_"):
            if step["type"] not in ("cdp_click", "cdp_type"):
                return action, None, None, False
            found = await self._web(step)
            healed = found is None
            if found is None:
                found = await self._heal_web(i, step)
            return {**action, "element_id": found["id"]}, None, None, healed
        if step["type"] not in safety.TOUCH | {"scroll"}:
            return action, None, None, False
        view, target = await self._window(step)
        if step.get("mark"):
            if target:
                return ui_tree.aimed(action, target, get_screen_size()), view, target, False
        elif step.get("rel"):
            if not step.get("program") or (view and view["program"] == step["program"]):
                return self._by_place(action, step["rel"], view if step.get("program") else None), view, None, False
        elif not step.get("program") or (view and view["program"] == step["program"]):  # phím tắt, cuộn
            return action, view, ui_tree.focused(view), False
        return (*await self._heal_window(i, step, action), True)

    @staticmethod
    def _by_place(action: Dict[str, Any], rel: List[float], view: Optional[Dict[str, Any]]) -> Dict[str, Any]:
        screen = get_screen_size()
        left, top, width, height = view["rect"] if view else (0, 0, *screen)
        px = [round(left + rel[0] * width), round(top + rel[1] * height)]
        return {**action, "x": round(px[0] / screen[0] * 1000), "y": round(px[1] / screen[1] * 1000), "px": px}

    async def _pause(self) -> None:
        """Chờ một nhịp; bấm Dừng thì thôi ngay."""
        try:
            await asyncio.wait_for(self.engine._stop_event.wait(), POLL_SEC)
        except asyncio.TimeoutError:
            return
        raise Lost("Đã dừng.")

    async def _web(self, step: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """Phần tử trên trang: chờ trang hiện ra, rồi cuộn xuống tìm."""
        cdp, until, scrolls = self.engine.cdp, time.monotonic() + FIND_SEC, 0
        if self.page is None:
            self.page = await cdp.get_snapshot()
        while True:
            found = skill_compiler.find_web(self.page, step.get("mark") or {})
            if found:
                return found
            if time.monotonic() < until - FIND_SEC * 0.6:
                await self._pause()
                self.page = await cdp.get_snapshot()
            elif scrolls < MAX_SCROLLS and time.monotonic() < until:
                scrolls += 1
                self.page = await cdp.scroll("down", 750)
            else:
                return None

    async def _window(self, step: Dict[str, Any]) -> Tuple[Optional[Dict[str, Any]], Optional[Dict[str, Any]]]:
        """Cửa sổ và phần tử cần bấm: chờ ứng dụng mở xong, đang bị che thì đưa lên trên."""
        until, raised = time.monotonic() + FIND_SEC, False
        while True:
            view = await asyncio.to_thread(ui_tree.read_window)
            here = view is not None and (not step.get("program") or view["program"].lower() == step["program"].lower())
            target = ui_tree.find(view, step["mark"]) if here and step.get("mark") else None
            if target or (here and not step.get("mark")) or time.monotonic() >= until or (view is None and not step.get("program")):
                return view, target
            if not here and not raised and time.monotonic() > until - FIND_SEC * 0.8:
                raised = await asyncio.to_thread(ui_tree.bring_front, step["program"])
            await self._pause()

    # ---------------- nhờ AI tìm lại đúng một lần ----------------

    async def _ask(self, step: Dict[str, Any], section: Section, image: Optional[str] = None) -> Dict[str, Any]:
        self.heals += 1
        if self.heals > MAX_HEALS:
            raise Lost("Giao diện đã đổi quá nhiều chỗ.")
        await self.emit({"type": "status", "status": "running", "message": f"Nút {self._what(step)} đã đổi chỗ, đang tìm lại..."})
        res = await self.engine._ask_json(
            role="vision" if image else "coordinator", system_prompt=HEAL_PROMPT, emit=self.emit, image_base64=image, example=HEAL_EXAMPLE,
            sections=[
                Section("Việc đang chạy lại:", self.prompt, limit=300, floor=100, rank=1),
                Section("Bước đang kẹt:", describe_action(step), floor=60, rank=0),
                Section("Nút cũ:", self._what(step), floor=40, rank=0),
                section,
            ],
        )
        data = (res or {}).get("data") or {}
        if not data.get("found"):
            raise Lost(f"Không tìm thấy {self._what(step)}.")
        return data

    @staticmethod
    def _what(step: Dict[str, Any]) -> str:
        mark = step.get("mark") or {}
        name = mark.get("name") or mark.get("text") or step.get("label") or mark.get("auto_id") or ""
        return f"“{name[:80]}”" if name else "nút ở bước này"

    async def _heal_web(self, i: int, step: Dict[str, Any]) -> Dict[str, Any]:
        page = self.page
        data = await self._ask(step, Section(
            "TRANG HIỆN TẠI:", limit=3000, floor=1500, rank=3, render=lambda size: context_packer.page_block(page, size, self._what(step))))
        found = safety.element_of(page, data)
        if not found:
            raise Lost(f"Không tìm thấy {self._what(step)}.")
        self.healed[i] = {"mark": skill_compiler.web_mark(page or {}, found), "label": str(found.get("text") or "")[:60]}
        return found

    async def _heal_window(self, i: int, step: Dict[str, Any], action: Dict[str, Any]) -> Tuple[Dict[str, Any], Optional[Dict[str, Any]], Optional[Dict[str, Any]]]:
        (image, *screen), view = await asyncio.gather(asyncio.to_thread(capture_screen_base64), asyncio.to_thread(ui_tree.read_window))
        data = await self._ask(step, Section(
            "PHẦN TỬ TRÊN CỬA SỔ:", limit=1300, floor=500, rank=3, render=lambda size: context_packer.window_block(view, size, self._what(step))), image)
        try:
            action, target = ui_tree.aim({**action, **{k: data[k] for k in ("element_id", "x", "y") if data.get(k) is not None}}, view, (screen[0], screen[1]))
        except LookupError as err:
            raise Lost(str(err)) from err
        if target is None and action.get("x") is None:
            raise Lost(f"Không tìm thấy {self._what(step)}.")
        fresh = skill_compiler.note(action, view=view, target=target, screen=screen)
        self.healed[i] = {k: fresh[k] for k in ("mark", "rel", "program", "window") if k in fresh}
        if target and target["name"]:
            action["label"] = self.healed[i]["label"] = target["name"]
        return action, view, target

    # ---------------- làm ----------------

    async def _do(self, action: Dict[str, Any], view: Optional[Dict[str, Any]]) -> str:
        engine, kind = self.engine, action["type"]
        if kind.startswith("cdp_") or kind == "mcp_call":
            result, page = await engine._execute_cdp_or_local_action(action)
            self.page = page or self.page
            return result
        if kind in ("type_text", "press_key", "hotkey") and not action.get("px"):
            await asyncio.to_thread(ui_tree.give_focus, view)
        result = await asyncio.to_thread(execute_action, action, engine._cancel_actions)
        mark_pointer()
        await asyncio.sleep(float(engine.store.config["settings"].get("step_delay_ms", 500)) / 1000.0)
        return result

    def lessons(self) -> Dict[int, Dict[str, Any]]:
        """Nút vừa tìm lại, viết theo dạng lưu trong Kĩ Năng (chỗ thay đổi vẫn là {{tên}})."""
        slots = skill_compiler.known_slots(self.values)
        return {i: skill_compiler.masked(fresh, slots) for i, fresh in self.healed.items()}
