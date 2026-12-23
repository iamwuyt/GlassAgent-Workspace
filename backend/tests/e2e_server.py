"""Chạy backend thật với LLM giả lập để kiểm thử giao diện (Playwright) — không cần API key hay mạng.

    python tests/e2e_server.py   (đặt GLASS_AUTH_TOKEN và APPDATA trước khi chạy)
"""
import os
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import fake_llm  # noqa: E402

fake_llm.install()

import uvicorn  # noqa: E402

import main  # noqa: E402
import voice_input  # noqa: E402

from test_bug_report import FakeGitHub  # noqa: E402

main.bug_reports._transport = FakeGitHub()
voice_input.transcribe = fake_llm.fake_transcribe

if __name__ == "__main__":
    uvicorn.run(main.app, host="127.0.0.1", port=int(os.environ.get("GLASS_PORT", "8765")), log_level="warning")
