from __future__ import annotations

import asyncio
import json
import os
import shutil
import socket
import subprocess
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

import httpx
import websockets

CDP_PORT = 9222
CDP_BASE = f"http://127.0.0.1:{CDP_PORT}"

# JavaScript injected via CDP Runtime.evaluate to extract clean text + numbered interactive elements
EXTRACT_SNAPSHOT_JS = r"""
(() => {
  const MAX_TEXT = 3200;
  const MAX_ELS = 35;
  const vh = window.innerHeight || 900;
  const old = document.querySelectorAll('[data-ga-id]');
  old.forEach(el => el.removeAttribute('data-ga-id'));

  const isVisible = (el) => {
    const r = el.getBoundingClientRect();
    if (r.width < 2 || r.height < 2) return false;
    const st = window.getComputedStyle(el);
    return st.display !== 'none' && st.visibility !== 'hidden' && st.opacity !== '0';
  };

  const inViewport = (el) => {
    const r = el.getBoundingClientRect();
    return r.bottom >= -150 && r.top <= vh + 260;
  };

  const sel = 'a[href], button, input:not([type="hidden"]), textarea, select, [role="button"], [role="link"]';
  const allCandidates = Array.from(document.querySelectorAll(sel)).filter(isVisible);
  const vpCandidates = allCandidates.filter(inViewport);
  const ordered = vpCandidates.length >= 6 ? vpCandidates : vpCandidates.concat(allCandidates.filter(el => !inViewport(el)));

  const els = [];
  let idCounter = 1;
  for (const el of ordered) {
    if (els.length >= MAX_ELS) break;
    const tag = el.tagName.toLowerCase();
    // Mật khẩu trình duyệt điền sẵn không bao giờ được rời khỏi trang.
    const secret = tag === 'input' && el.type === 'password';
    const caption = (tag === 'input' || tag === 'textarea') && el.labels && el.labels[0] ? el.labels[0].innerText : '';
    const text = (el.innerText || caption || el.getAttribute('aria-label') || el.getAttribute('placeholder') || el.getAttribute('title') || (secret ? '' : el.value) || '').replace(/\s+/g, ' ').trim();
    const href = tag === 'a' ? (el.href || '') : '';
    if (!text && tag !== 'input' && tag !== 'textarea') continue;
    el.setAttribute('data-ga-id', String(idCounter));
    const entry = { id: idCounter, tag, text: text.slice(0, 90) };
    if (tag === 'input') entry.inputType = el.type || 'text';
    const kind = (el.getAttribute('autocomplete') || '').toLowerCase().split(/\s+/).pop();
    if (secret) entry.field = 'password';
    else if (kind) entry.field = kind;
    if (href && href.startsWith('http')) entry.href = href.slice(0, 140);
    els.push(entry);
    idCounter++;
  }

  // Extract viewport-visible text first so scrolling reveals lower page sections
  const chunks = [];
  let totalLen = 0;
  if (document.body) {
    const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT, {
      acceptNode(node) {
        const val = (node.nodeValue || '').trim();
        if (!val) return NodeFilter.FILTER_REJECT;
        const p = node.parentElement;
        if (!p) return NodeFilter.FILTER_REJECT;
        const tag = p.tagName ? p.tagName.toLowerCase() : '';
        if (tag === 'script' || tag === 'style' || tag === 'noscript' || tag === 'svg' || tag === 'iframe') {
          return NodeFilter.FILTER_REJECT;
        }
        const r = p.getBoundingClientRect();
        if (r.width < 1 || r.height < 1) return NodeFilter.FILTER_REJECT;
        if (r.bottom < -160 || r.top > vh + 320) return NodeFilter.FILTER_REJECT;
        const st = window.getComputedStyle(p);
        if (st.display === 'none' || st.visibility === 'hidden' || st.opacity === '0') return NodeFilter.FILTER_REJECT;
        return NodeFilter.FILTER_ACCEPT;
      }
    });
    let node;
    while ((node = walker.nextNode())) {
      const txt = node.nodeValue.replace(/\s+/g, ' ').trim();
      if (!txt) continue;
      chunks.push(txt);
      totalLen += txt.length + 1;
      if (totalLen >= MAX_TEXT) break;
    }
  }

  let bodyText = chunks.join(' ').trim();
  if (bodyText.length < 180 && document.body) {
    const clone = document.body.cloneNode(true);
    clone.querySelectorAll('script, style, noscript, svg, iframe').forEach(n => n.remove());
    const full = (clone.innerText || '').replace(/\n{3,}/g, '\n\n').replace(/[ \t]{2,}/g, ' ').trim();
    const sh = Math.max(1, document.documentElement.scrollHeight - vh);
    const ratio = Math.max(0, Math.min(1, (window.scrollY || 0) / sh));
    const startIdx = Math.max(0, Math.floor(Math.max(0, full.length - MAX_TEXT) * ratio));
    bodyText = full.slice(startIdx, startIdx + MAX_TEXT);
  }
  if (bodyText.length > MAX_TEXT) {
    bodyText = bodyText.slice(0, MAX_TEXT) + '\n...(đã rút gọn theo khung nhìn hiện tại)';
  }

  return {
    title: document.title || '',
    url: window.location.href || '',
    scrollY: Math.round(window.scrollY || 0),
    scrollHeight: Math.round(document.documentElement.scrollHeight || 0),
    viewportHeight: Math.round(vh),
    text: bodyText,
    elements: els
  };
})()
"""


def _get_chrome_profile_dir(name: str = "chrome-profile") -> str:
    base = os.environ.get("APPDATA") or str(Path.home() / ".config")
    p = Path(base) / "GlassAgent" / name
    p.mkdir(parents=True, exist_ok=True)
    return str(p)


def _pick_free_port(preferred: List[int]) -> int:
    for port in preferred:
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
                s.bind(("127.0.0.1", port))
                return port
        except OSError:
            continue
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


_LAUNCH_LOCKS: Dict[int, asyncio.Lock] = {}


def _get_launch_lock() -> asyncio.Lock:
    loop_id = id(asyncio.get_running_loop())
    lock = _LAUNCH_LOCKS.get(loop_id)
    if lock is None:
        lock = asyncio.Lock()
        _LAUNCH_LOCKS[loop_id] = lock
    return lock


def _find_browser_exe() -> Optional[str]:
    candidates = [
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
        os.path.expandvars(r"%LOCALAPPDATA%\Google\Chrome\Application\chrome.exe"),
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    ]
    for path in candidates:
        if os.path.exists(path):
            return path
    for cmd in ("chrome", "google-chrome", "msedge", "chromium"):
        found = shutil.which(cmd)
        if found:
            return found
    return None


class ChromeCDPClient:
    """Fast DOM-first Chrome DevTools Protocol controller (zero Playwright binary required)."""

    def __init__(self, port: int = CDP_PORT) -> None:
        self.port = port
        self.base_url = f"http://127.0.0.1:{port}"
        self._msg_id = 0
        self._active_target_id: Optional[str] = None

    async def _list_page_targets(self, port: Optional[int] = None) -> List[Dict[str, Any]]:
        target_port = port or self.port
        try:
            async with httpx.AsyncClient(timeout=2.0, trust_env=False) as client:
                resp = await client.get(f"http://127.0.0.1:{target_port}/json/list")
                if resp.status_code != 200:
                    return []
                items = resp.json()
                return [
                    t
                    for t in items
                    if t.get("type") == "page" and t.get("webSocketDebuggerUrl")
                ]
        except Exception:
            return []

    async def _find_existing_cdp(self) -> List[Dict[str, Any]]:
        candidate_ports = [self.port] + [p for p in (9222, 9223, 9224, 9225) if p != self.port]
        for try_port in candidate_ports:
            existing = await self._list_page_targets(try_port)
            if existing:
                self.port = try_port
                self.base_url = f"http://127.0.0.1:{try_port}"
                return existing
        return []

    async def ensure_browser(self, initial_url: str = "about:blank") -> Dict[str, Any]:
        targets = await self._find_existing_cdp()
        if not targets:
            async with _get_launch_lock():
                # Double-check after acquiring lock so parallel sub-agents never spawn duplicate Chrome windows/tabs
                targets = await self._find_existing_cdp()
                if not targets:
                    exe = _find_browser_exe()
                    if not exe:
                        raise RuntimeError("Không tìm thấy Google Chrome hoặc Microsoft Edge trên máy.")

                    popen_kwargs: Dict[str, Any] = {
                        "stdout": subprocess.DEVNULL,
                        "stderr": subprocess.DEVNULL,
                    }
                    if os.name == "nt":
                        popen_kwargs["creationflags"] = (
                            getattr(subprocess, "DETACHED_PROCESS", 0x00000008)
                            | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0x00000200)
                        )

                    candidate_ports = [self.port] + [p for p in (9222, 9223, 9224, 9225) if p != self.port]
                    chosen_port = _pick_free_port(candidate_ports)

                    # Try primary profile once; if another non-CDP Chrome already owns that profile (causing about:blank tab forwarding),
                    # immediately launch once with an isolated CDP profile instead of looping on the same profile.
                    profile_attempts = [
                        _get_chrome_profile_dir("chrome-profile"),
                        _get_chrome_profile_dir(f"chrome-cdp-{chosen_port}"),
                    ]
                    for attempt_idx, profile_dir in enumerate(profile_attempts):
                        args = [
                            exe,
                            f"--remote-debugging-port={chosen_port}",
                            "--remote-allow-origins=*",
                            f"--user-data-dir={profile_dir}",
                            "--no-first-run",
                            "--no-default-browser-check",
                            "--new-window",
                            initial_url,
                        ]
                        subprocess.Popen(args, **popen_kwargs)
                        wait_ticks = 18 if attempt_idx == 0 else 24
                        for _ in range(wait_ticks):
                            await asyncio.sleep(0.3)
                            targets = await self._list_page_targets(chosen_port)
                            if targets:
                                self.port = chosen_port
                                self.base_url = f"http://127.0.0.1:{chosen_port}"
                                break
                        if targets:
                            break
                        # Before trying fallback profile, pick a fresh free port
                        chosen_port = _pick_free_port([p for p in (9222, 9223, 9224, 9225, 9226) if p != chosen_port])

        if not targets:
            raise RuntimeError(
                "Không kết nối được Chrome CDP. Hãy đóng các cửa sổ Chrome cũ của GlassAgent hoặc thử chuyển sang chế độ desktop_vision."
            )

        if self._active_target_id:
            for t in targets:
                if t.get("id") == self._active_target_id:
                    return t
        self._active_target_id = targets[0]["id"]
        return targets[0]

    async def _cdp_call(
        self,
        ws_url: str,
        method: str,
        params: Optional[Dict[str, Any]] = None,
        timeout: float = 12.0,
    ) -> Dict[str, Any]:
        self._msg_id += 1
        req_id = self._msg_id
        payload = {"id": req_id, "method": method, "params": params or {}}
        async with websockets.connect(ws_url, max_size=16 * 1024 * 1024) as ws:
            await ws.send(json.dumps(payload))
            deadline = time.time() + timeout
            while time.time() < deadline:
                raw = await asyncio.wait_for(ws.recv(), timeout=max(0.5, deadline - time.time()))
                data = json.loads(raw)
                if data.get("id") == req_id:
                    if "error" in data:
                        raise RuntimeError(f"CDP {method} lỗi: {data['error'].get('message', data['error'])}")
                    return data.get("result", {})
        raise TimeoutError(f"Quá thời gian chờ CDP {method}.")

    async def _eval_js(self, ws_url: str, expression: str, await_promise: bool = False) -> Any:
        res = await self._cdp_call(
            ws_url,
            "Runtime.evaluate",
            {
                "expression": expression,
                "returnByValue": True,
                "awaitPromise": await_promise,
            },
        )
        if "exceptionDetails" in res:
            desc = res["exceptionDetails"].get("text", "JS error")
            raise RuntimeError(desc)
        return res.get("result", {}).get("value")

    async def _wait_for_ready(self, ws_url: str, max_wait: float = 7.0) -> None:
        deadline = time.time() + max_wait
        while time.time() < deadline:
            try:
                state = await self._eval_js(ws_url, "document.readyState")
                if state in ("complete", "interactive"):
                    await asyncio.sleep(0.45)
                    return
            except Exception:
                pass
            await asyncio.sleep(0.3)

    async def get_snapshot(self) -> Dict[str, Any]:
        target = await self.ensure_browser()
        snap = await self._eval_js(target["webSocketDebuggerUrl"], EXTRACT_SNAPSHOT_JS)
        if not isinstance(snap, dict):
            return {"title": "", "url": target.get("url", ""), "text": "", "elements": []}
        return snap

    async def goto(self, url: str) -> Dict[str, Any]:
        clean_url = url.strip()
        if not clean_url.startswith(("http://", "https://")):
            clean_url = "https://" + clean_url
        target = await self.ensure_browser(clean_url)
        ws_url = target["webSocketDebuggerUrl"]
        await self._cdp_call(ws_url, "Page.enable")
        await self._cdp_call(ws_url, "Page.navigate", {"url": clean_url})
        await asyncio.sleep(0.6)
        await self._wait_for_ready(ws_url)
        return await self.get_snapshot()

    async def click(self, element_id: int) -> Dict[str, Any]:
        target = await self.ensure_browser()
        ws_url = target["webSocketDebuggerUrl"]
        js = f"""
        (() => {{
          const el = document.querySelector('[data-ga-id="{int(element_id)}"]');
          if (!el) return {{ ok: false, error: 'Không tìm thấy phần tử #{int(element_id)}' }};
          el.scrollIntoView({{ block: 'center', behavior: 'instant' }});
          if (el.tagName.toLowerCase() === 'a' && el.target === '_blank') {{
            el.removeAttribute('target');
          }}
          el.click();
          return {{ ok: true, tag: el.tagName.toLowerCase() }};
        }})()
        """
        res = await self._eval_js(ws_url, js)
        if not res or not res.get("ok"):
            raise RuntimeError((res or {}).get("error", f"Click phần tử #{element_id} thất bại."))
        await asyncio.sleep(0.9)
        await self._wait_for_ready(ws_url, max_wait=5.0)
        return await self.get_snapshot()

    async def type_text(self, element_id: int, text: str, press_enter: bool = True) -> Dict[str, Any]:
        target = await self.ensure_browser()
        ws_url = target["webSocketDebuggerUrl"]
        js_text = json.dumps(str(text))
        js_enter = "true" if press_enter else "false"
        js = f"""
        (() => {{
          const el = document.querySelector('[data-ga-id="{int(element_id)}"]');
          if (!el) return {{ ok: false, error: 'Không tìm thấy ô nhập #{int(element_id)}' }};
          el.scrollIntoView({{ block: 'center', behavior: 'instant' }});
          el.focus();
          const proto = el.tagName.toLowerCase() === 'textarea'
            ? window.HTMLTextAreaElement.prototype
            : window.HTMLInputElement.prototype;
          const setter = Object.getOwnPropertyDescriptor(proto, 'value')?.set;
          if (setter) setter.call(el, {js_text});
          else el.value = {js_text};
          el.dispatchEvent(new Event('input', {{ bubbles: true }}));
          el.dispatchEvent(new Event('change', {{ bubbles: true }}));
          if ({js_enter}) {{
            el.dispatchEvent(new KeyboardEvent('keydown', {{ key: 'Enter', code: 'Enter', keyCode: 13, which: 13, bubbles: true }}));
            el.dispatchEvent(new KeyboardEvent('keyup', {{ key: 'Enter', code: 'Enter', keyCode: 13, which: 13, bubbles: true }}));
            if (el.form) {{
              if (typeof el.form.requestSubmit === 'function') el.form.requestSubmit();
              else el.form.submit();
            }}
          }}
          return {{ ok: true }};
        }})()
        """
        res = await self._eval_js(ws_url, js)
        if not res or not res.get("ok"):
            raise RuntimeError((res or {}).get("error", f"Nhập chữ vào #{element_id} thất bại."))
        await asyncio.sleep(1.0 if press_enter else 0.35)
        if press_enter:
            await self._wait_for_ready(ws_url, max_wait=5.0)
        return await self.get_snapshot()

    async def scroll(self, direction: str = "down", pixels: int = 750) -> Dict[str, Any]:
        target = await self.ensure_browser()
        ws_url = target["webSocketDebuggerUrl"]
        dy = abs(int(pixels)) if direction != "up" else -abs(int(pixels))
        await self._eval_js(ws_url, f"window.scrollBy(0, {dy}); true;")
        await asyncio.sleep(0.35)
        return await self.get_snapshot()

    async def back(self) -> Dict[str, Any]:
        target = await self.ensure_browser()
        ws_url = target["webSocketDebuggerUrl"]
        await self._eval_js(ws_url, "window.history.back(); true;")
        await asyncio.sleep(0.8)
        await self._wait_for_ready(ws_url, max_wait=4.0)
        return await self.get_snapshot()

    async def list_tabs(self) -> List[Dict[str, str]]:
        targets = await self._list_page_targets()
        return [
            {"index": i, "id": t["id"], "title": t.get("title", ""), "url": t.get("url", "")}
            for i, t in enumerate(targets)
        ]

    async def switch_tab(self, index: int) -> Dict[str, Any]:
        targets = await self._list_page_targets()
        if index < 0 or index >= len(targets):
            raise RuntimeError(f"Tab #{index} không tồn tại (chỉ có {len(targets)} tab).")
        self._active_target_id = targets[index]["id"]
        return await self.get_snapshot()


    async def open_new_tab(self, initial_url: str = "about:blank") -> str:
        """Open a dedicated Chrome tab and return its target id for parallel sub-agents."""
        base_target = await self.ensure_browser()
        res = await self._cdp_call(
            base_target["webSocketDebuggerUrl"],
            "Target.createTarget",
            {"url": initial_url},
        )
        tid = res.get("targetId")
        if not tid:
            raise RuntimeError("Không thể mở tab mới qua CDP.")
        await asyncio.sleep(0.5)
        return tid

    async def close_tab(self, target_id: str) -> None:
        try:
            base_target = await self.ensure_browser()
            await self._cdp_call(
                base_target["webSocketDebuggerUrl"],
                "Target.closeTarget",
                {"targetId": target_id},
            )
        except Exception:
            pass

    async def spawn_tab_client(self, initial_url: str = "about:blank") -> "ChromeCDPTabClient":
        tid = await self.open_new_tab(initial_url)
        return ChromeCDPTabClient(self.port, tid)


class ChromeCDPTabClient(ChromeCDPClient):
    """Isolated tab-bound CDP client for concurrent sub-agents."""

    def __init__(self, port: int, target_id: str) -> None:
        super().__init__(port=port)
        self._active_target_id = target_id


def format_snapshot_for_llm(snap: Dict[str, Any]) -> str:
    els_lines = []
    for e in snap.get("elements", [])[:35]:
        href_part = f" ({e['href']})" if e.get("href") else ""
        els_lines.append(f"[{e['id']}] <{e['tag']}> {e.get('text', '')}{href_part}")
    return (
        f"TIÊU ĐỀ: {snap.get('title', '')}\n"
        f"URL: {snap.get('url', '')}\n"
        f"CUỘN: {snap.get('scrollY', 0)}/{snap.get('scrollHeight', 0)}px\n\n"
        f"NỘI DUNG TRANG:\n{snap.get('text', '(Trống)')}\n\n"
        f"PHẦN TỬ TƯƠNG TÁC (dùng số [id] để cdp_click / cdp_type):\n"
        + ("\n".join(els_lines) if els_lines else "(Không có)")
    )
