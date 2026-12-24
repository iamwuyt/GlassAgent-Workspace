import os
import sys
import tempfile
from pathlib import Path

import pytest

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))
sys.path.insert(0, str(Path(__file__).resolve().parent))

# Dữ liệu và token riêng cho kiểm thử, không đụng cấu hình thật của người dùng
_TMP = tempfile.mkdtemp(prefix="glass-test-")
os.environ["APPDATA"] = _TMP
os.environ["GLASS_HOME"] = os.path.join(_TMP, "home")
os.environ.setdefault("GLASS_AUTH_TOKEN", "test-token-0123456789abcdef")

import fake_llm  # noqa: E402

fake_llm.install()


@pytest.fixture(autouse=True)
def _reset_fake():
    fake_llm.reset()
    yield
