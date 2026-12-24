"""Chạy backend thật với LLM giả lập để kiểm thử giao diện (Playwright) — không cần API key hay mạng.

    python tests/e2e_server.py   (đặt GLASS_AUTH_TOKEN và APPDATA trước khi chạy)
"""
import os
import sys
import tempfile
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import fake_llm  # noqa: E402

fake_llm.install()
os.environ["GLASS_HOME"] = tempfile.mkdtemp(prefix="glass-e2e-home-")

import uvicorn  # noqa: E402

import agent_engine  # noqa: E402
import main  # noqa: E402
from local_actions import windows  # noqa: E402
import voice_input  # noqa: E402

from fake_github import FakeGitHub  # noqa: E402

main.bug_reports._transport = FakeGitHub()
voice_input.transcribe = fake_llm.fake_transcribe

# Việc dọn tệp tại máy chỉ được đụng vào thư mục tạm này, không bao giờ vào thư mục thật của người chạy thử
HOME = Path(tempfile.mkdtemp(prefix="glass-e2e-"))
for _guid, plain in windows.FOLDERS.values():
    (HOME / plain).mkdir()
(HOME / "Downloads" / "a.pdf").write_text("a")
windows.folder = lambda name: HOME / windows.FOLDERS[name][1]
windows.explorer_folders = lambda: []


class ShopPage:
    """Trang web mẫu thay cho Chrome: một ô tìm và một nút lọc, lần nào cũng như nhau."""

    async def get_snapshot(self, *_args):
        return {"title": "Shop", "url": "https://shop.vn/", "text": "Hàng mới về", "elements": [
            {"id": 1, "tag": "input", "text": "Tìm sản phẩm", "inputType": "search"}, {"id": 2, "tag": "button", "text": "Lọc giá"}]}

    goto = click = type_text = scroll = get_snapshot


agent_engine.ChromeCDPClient = ShopPage
_clip = [""]  # máy chạy thử không có clipboard
windows.read_clipboard = lambda: _clip[0]
windows.write_clipboard = lambda text: _clip.__setitem__(0, text)

_unlocks = []  # Windows Hello giả: lần mở khóa đầu tiên lắc đầu, từ lần sau thì nhận


def _hello(reason: str) -> bool:
    if reason.startswith("Mở khóa"):
        _unlocks.append(reason)
        return len(_unlocks) > 1
    return True


windows.hello_ready = lambda: True
windows.hello = _hello

if __name__ == "__main__":
    uvicorn.run(main.app, host="127.0.0.1", port=int(os.environ.get("GLASS_PORT", "8765")), log_level="warning")
