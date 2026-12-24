"""Xoay giữa các model trong cùng một key miễn phí (Gemini, Groq, OpenRouter) để công việc không bị ngắt quãng.

Gemini và Groq tính hạn mức riêng cho từng model, nên một model hết lượt thì key vẫn còn dùng được bằng model khác.
OpenRouter tính chung mọi model miễn phí của tài khoản, nên đổi model chỉ giúp khi model đó đang nghẽn ở hãng gốc.
- Bảng MODELS: lượt mỗi phút, token mỗi phút, lượt mỗi ngày. Gemini chép từ các ảnh Quýt gửi ngày 24/12/2026, Groq từ
  https://console.groq.com/docs/rate-limits, OpenRouter từ https://openrouter.ai/docs/api_reference/limits.
- Gemini: việc khó dùng model mạnh trước. Bước của Agent chỉ đọc chữ (TAP) và việc vặt dùng hai model Gemma trước, bước
  cần nhìn ảnh (STEP) dùng Flash-Lite trước. Model mạnh chỉ có 20 lượt mỗi ngày nên để dành lúc khó:
  lập kế hoạch (PLAN) hoặc bước đang kẹt, theo thứ tự HARD_ORDER Quýt chọn.
- Trò chuyện đi từ model nhẹ lên mạnh theo độ khó của câu (Quýt chọn): câu dễ (QUICK) Gemma, câu vừa (MID) Flash-Lite,
  câu khó hoặc bật suy nghĩ kĩ (HARD) theo HARD_ORDER. Groq là 20B, Qwen, 120B. chat_kind đoán độ khó ngay tại máy,
  không tốn lượt gọi.
- Groq khi chạy Agent (Quýt chọn): lập kế hoạch 120B, nhìn ảnh Qwen, bấm nút 20B rồi 120B. Các việc khác của Groq và mọi
  việc của OpenRouter dùng model tốt trước, trừ việc vặt, vì model nào cũng có số lượt như nhau.
- Lượt đếm tại máy chỉ để chọn model còn chỗ. Hãng báo hết thì tin hãng: nghỉ đúng thời gian được báo, hoặc tới lúc sang
  ngày mới (Gemini: 0 giờ theo giờ Thái Bình Dương, OpenRouter: 0 giờ UTC).

Quy tắc giống hệt ai/ModelQuota.kt (Android) và ModelQuota.swift (iPhone); ba bên cùng thử với tests/model_quota.json.
Antigravity (chỉ gọi qua Interactions API) và Gemini Decision (chỉ chấm có/không, không viết được câu trả lời) có trong bảng
của Google nhưng không thay được model trò chuyện, nên không nằm ở đây.

`key` trong tệp này luôn có dạng "hãng:mã key".
"""

from __future__ import annotations

import json
import re
import time
import unicodedata
from collections import deque
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Callable, Deque, Dict, Iterable, List, Optional, Set, Tuple

# Để Lumi tự chọn model theo việc
AUTO = {"gemini": "gemini-auto", "groq": "groq-auto", "openrouter": "openrouter-auto"}
AUTO_IDS = frozenset(AUTO.values())
WINDOW_SEC = 61.0
CHAT_RESERVE = 5  # trò chuyện chừa lại ngần này lượt mỗi ngày của từng model mạnh cho việc khó
GEMMA_MAX_TOKENS = 14_000
GROQ_ANSWER_TOKENS = 1000  # Groq tính cả câu trả lời vào giới hạn token mỗi phút
BUSY_SEC = 30.0
SEARCH = "+search"  # hạn mức Google Search tính riêng, hết lượt tìm kiếm thì model vẫn trò chuyện được
# Gói miễn phí chỉ cho đời 2.5 tìm Google (key mới tạo có thể không có model này); đời mới hơn cần key trả tiền.
FREE_SEARCH = "gemini-2.5-flash-lite"
OPENROUTER_ANY = "openrouter/free"  # OpenRouter tự chọn một model miễn phí đang chạy

# Loại việc
DEEP, CHAT, PLAN, STEP, TAP, QUICK, MID, HARD = "deep", "chat", "plan", "step", "tap", "quick", "mid", "hard"
AGENT = (PLAN, STEP, TAP)
RISING = (*AGENT, QUICK, MID, HARD)  # model mạnh theo HARD_ORDER, không cần chừa lượt vì chỉ việc khó mới gọi tới trước
# Việc khó: Flash đời thấp trước, không được mới tới Helium và Hydrogen
HARD_ORDER = ("gemini-3-flash-preview", "gemini-3.6-flash", "gemini-3.8-flash", "gemini-helium", "gemini-4-hydrogen")

GROQ_PLANNER = "openai/gpt-oss-120b"  # gỡ rối trên Groq luôn hỏi model này, sau khi model nhìn ảnh đã mô tả màn hình
PLAN_RESERVE = 20  # bấm nút trên Groq chừa lại ngần này lượt mỗi ngày của model lập kế hoạch


@dataclass(frozen=True)
class FreeModel:
    provider: str
    id: str
    tier: str  # "strong" | "lite" | "small"
    rpm: int
    tpm: int
    rpd: int
    vision: bool = True


MODELS = (
    FreeModel("gemini", "gemini-helium", "strong", 5, 250_000, 20),
    FreeModel("gemini", "gemini-4-hydrogen", "strong", 5, 250_000, 20),
    FreeModel("gemini", "gemini-3.8-flash", "strong", 5, 250_000, 20),
    FreeModel("gemini", "gemini-3.6-flash", "strong", 5, 250_000, 20),
    FreeModel("gemini", "gemini-3-flash-preview", "strong", 5, 250_000, 20),
    FreeModel("gemini", "gemini-3.5-flash-lite", "lite", 15, 250_000, 500),
    FreeModel("gemini", "gemini-3.1-flash-lite", "lite", 15, 250_000, 500),
    FreeModel("gemini", "gemini-2.5-flash-lite", "lite", 10, 250_000, 20),
    FreeModel("gemini", "gemma-4-31b-it", "small", 30, 16_000, 14_400),
    FreeModel("gemini", "gemma-4-26b-a4b-it", "small", 30, 16_000, 14_400),
    FreeModel("groq", "openai/gpt-oss-120b", "strong", 10, 8_000, 100, vision=False),
    FreeModel("groq", "qwen/qwen3.8-27b", "lite", 10, 8_000, 100),
    FreeModel("groq", "openai/gpt-oss-20b", "small", 10, 8_000, 100, vision=False),
    # Tài khoản từng nạp từ 10 credit được 1.000 lượt mỗi ngày, còn lại 50. OpenRouter không giới hạn token mỗi phút.
    FreeModel("openrouter", "z-ai/glm-5.3:free", "strong", 20, 1_000_000, 50, vision=False),
    FreeModel("openrouter", "nvidia/nemotron-3-ultra-550b-a55b:free", "strong", 20, 1_000_000, 50, vision=False),
    FreeModel("openrouter", "nvidia/nemotron-3.5-super-vl:free", "strong", 20, 1_000_000, 50),
    FreeModel("openrouter", "google/gemma-4-31b-it:free", "lite", 20, 1_000_000, 50),
    FreeModel("openrouter", "google/gemma-4-26b-a4b-it:free", "lite", 20, 1_000_000, 50),
    FreeModel("openrouter", OPENROUTER_ANY, "small", 20, 1_000_000, 50),
)
_BY_ID = {(m.provider, m.id): m for m in MODELS}
_GOOD_FIRST = ("strong", "lite", "small")
_SMALL_FIRST = ("small", "lite", "strong")


def models_of(provider: str) -> List[FreeModel]:
    return [m for m in MODELS if m.provider == provider]


def tier_of(provider: str, model: str) -> str:
    found = _BY_ID.get((provider, model))
    return found.tier if found else "strong"


def saves_picked(provider: str, kind: str, model: str) -> bool:
    """Model miễn phí có ít lượt mỗi ngày, nên Agent không dồn mọi bước vào model mạnh của Gemini hay một model Groq người
    dùng chọn mà theo thang của loại việc."""
    return kind in AGENT and (model in HARD_ORDER if provider == "gemini" else provider == "groq" and (provider, model) in _BY_ID)


def outgrown(used: Iterable[str]) -> Set[str]:
    """Các model không nên hỏi tiếp khi `used` chưa làm được việc: model nhẹ thì bỏ cả nhóm và nhóm kém hơn."""
    done = set(used)
    weak = {(m.provider, t) for m in MODELS if m.id in done for t in {"small": ("small",), "lite": ("small", "lite")}.get(m.tier, ())}
    return done | {m.id for m in MODELS if (m.provider, m.tier) in weak}


_HARD_WORDS = re.compile(
    r"\b(phan tich|chung minh|ke hoach|chien luoc|lap trinh|thuat toan|code|debug|sua loi|bai toan|giai bai|phuong trinh|"
    r"toi uu|nghien cuu|chuyen sau|danh gia|uu nhuoc diem|suy luan|tung buoc)\b"
)
_SOME_WORDS = re.compile(
    r"\b(viet bai|viet cho|viet mot|viet doan|viet thu|viet email|viet lai|soan|dich|tom tat|giai thich|vi sao|tai sao|so sanh|"
    r"khac nhau|huong dan|lam sao|the nao|cach|goi y|tu van|liet ke|danh sach|y tuong|nen)\b"
)
_SOCIAL = re.compile(r"^(cam on|ok|chao|tam biet|thanks)\b")
FOLLOW_UP, LONG_TEXT, HUGE_TEXT, ASK_PART = 24, 160, 4000, 400


def _level(text: str) -> str:
    # Chữ thường không dấu, chỉ còn chữ và số. Từ khóa chỉ tìm ở phần đầu, sau đó thường là nội dung tệp.
    flat = unicodedata.normalize("NFD", text.lower().replace("đ", "d"))
    plain = re.sub(r"[^a-z0-9]+", " ", "".join(c for c in flat if not unicodedata.combining(c))).strip()
    if "```" in text or len(plain) > HUGE_TEXT or _HARD_WORDS.search(plain[:ASK_PART]):
        return HARD
    if len(plain) > LONG_TEXT or _SOME_WORDS.search(plain[:ASK_PART]):
        return MID
    return "social" if _SOCIAL.search(plain) else "follow" if len(plain) <= FOLLOW_UP else QUICK


def chat_kind(said: Iterable[str], think: bool = False) -> str:
    """Độ khó của câu cuối trong `said` (các câu người dùng đã nhắn). Câu nối tiếp thật ngắn ("chi tiết hơn") khó bằng câu trước."""
    if think:
        return HARD
    for text in reversed(list(said)):
        level = _level(text)
        if level != "follow":
            return QUICK if level == "social" else level
    return QUICK


def _order(provider: str, kind: str, image: bool = False) -> Tuple[str, ...]:
    if kind in (QUICK, MID) and provider == "openrouter":
        return ("lite", "strong", "small")  # nhóm small là OpenRouter chọn bừa một model, để sau cùng
    if kind == MID or (kind == QUICK and image and provider == "gemini"):
        return ("lite", "small", "strong")
    if kind == QUICK or (kind == TAP and provider == "gemini"):
        return _SMALL_FIRST
    if kind == TAP and provider == "groq":
        return ("small", "strong", "lite")
    return ("lite", "small", "strong") if kind == STEP and provider == "gemini" else _GOOD_FIRST


def ladder(
    provider: str, kind: str, tokens: int, spent: Callable[[str], int], web: bool = False, media: bool = False, image: bool = False
) -> List[Tuple[str, int]]:
    """[(model, chặng)] theo thứ tự nên thử. Chặng 0 thử ngay trên key này, chặng 1 (loại model kém hợp nhất)
    chỉ sau khi các key khác đã thử, chặng 2 là model mà máy đếm đã đủ lượt trong ngày."""
    order = _order(provider, kind, image)
    first: List[Tuple[str, int]] = []
    reserve: List[Tuple[str, int]] = []
    tail: List[Tuple[str, int]] = []
    full: List[Tuple[str, int]] = []
    models = models_of(provider)
    if kind in RISING:
        models.sort(key=lambda m: HARD_ORDER.index(m.id) if m.id in HARD_ORDER else -1)
    for tier in order:
        for m in (x for x in models if x.tier == tier):
            if image and not m.vision:
                continue
            if provider == "gemini" and tier == "small" and (web or media or tokens > GEMMA_MAX_TOKENS):
                continue
            if web and m.id == "gemini-helium":  # gói miễn phí của Helium không có Google Search
                continue
            used = spent(m.id)
            if used >= m.rpd - (PLAN_RESERVE if kind == TAP and m.id == GROQ_PLANNER else 0):
                full.append((m.id, 2))
            elif tier == order[-1]:
                tail.append((m.id, 1))
            elif kind not in (DEEP, *RISING) and tier == "strong" and used >= m.rpd - CHAT_RESERVE:
                reserve.append((m.id, 0))
            else:
                first.append((m.id, 0))
    steps = first + reserve + tail + full
    return sorted(steps, key=lambda x: x != (FREE_SEARCH, 0)) if web else steps


def _pacific_offset(utc: datetime) -> timedelta:
    """Giờ mùa hè của Mỹ: từ Chủ nhật thứ hai của tháng 3 tới Chủ nhật đầu tháng 11, đổi lúc 2 giờ sáng.

    Tự tính vì Windows không có sẵn dữ liệu múi giờ cho zoneinfo.
    """
    march = datetime(utc.year, 3, 8, 10, tzinfo=timezone.utc)
    november = datetime(utc.year, 11, 1, 9, tzinfo=timezone.utc)
    start = march + timedelta(days=(6 - march.weekday()) % 7)
    end = november + timedelta(days=(6 - november.weekday()) % 7)
    return timedelta(hours=-7 if start <= utc < end else -8)


def _offset(provider: str, utc: datetime) -> timedelta:
    return _pacific_offset(utc) if provider == "gemini" else timedelta(0)


def quota_day(provider: str, now: float) -> str:
    utc = datetime.fromtimestamp(now, timezone.utc)
    return (utc + _offset(provider, utc)).strftime("%Y-%m-%d")


def next_midnight(provider: str, now: float) -> float:
    """Lúc hãng tính sang ngày mới."""
    utc = datetime.fromtimestamp(now, timezone.utc)
    local = utc + _offset(provider, utc)
    midnight = (local + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
    # Đổi giờ diễn ra lúc 2 giờ sáng, nên lúc nửa đêm phải tính lại độ lệch.
    return (midnight - _offset(provider, midnight - _offset(provider, utc))).timestamp()


_QUOTA_ID = re.compile(r'"quotaId"\s*:\s*"([^"]+)"')
_RETRY_DELAY = re.compile(r'"retryDelay"\s*:\s*"([0-9.]+)s"')
# Groq ghi thời gian chờ dài theo dạng "2h14m8.5s".
_RETRY_TEXT = re.compile(r"(?:retry|try again) in (?:(\d+)h)?(?:(\d+)m(?!s))?(?:([0-9.]+)\s*(ms|s))?", re.I)
_NO_FREE = re.compile(r"limit:\s*0\b")


def is_daily(body: str) -> bool:
    """Lỗi 429 của Gemini: hết lượt trong ngày (hoặc model không có gói miễn phí), chờ vài giây cũng không có lại."""
    low = (body or "").lower()
    return "perday" in low.replace("_", "").replace(" ", "") or bool(_NO_FREE.search(low))


def is_search_limit(body: str) -> bool:
    """Lỗi 429 của lượt có tìm Google: True là hết lượt tìm, False là chính model hết lượt."""
    low = (body or "").lower()
    own = "permodel" in low and "search" not in low and "ground" not in low
    return not own or bool(_NO_FREE.search(low))


def is_too_large(body: str) -> bool:
    """Groq từ chối vì câu hỏi dài hơn hạn mức một phút: chờ hay đổi model cùng key cũng vậy."""
    return "request too large" in (body or "").lower()


def retry_sec(body: str) -> Optional[float]:
    found = _RETRY_DELAY.search(body or "")
    if found:
        return float(found.group(1))
    found = _RETRY_TEXT.search(body or "")
    if not found or not any(found.group(i) for i in (1, 2, 3)):
        return None
    last = float(found.group(3) or 0) * (0.001 if (found.group(4) or "").lower() == "ms" else 1)
    return int(found.group(1) or 0) * 3600 + int(found.group(2) or 0) * 60 + last


def digest(body: str) -> str:
    """Phần cần giữ của lỗi 429: loại hạn mức và số giây phải chờ nằm cuối nội dung nên hay bị cắt mất."""
    ids = ", ".join(dict.fromkeys(_QUOTA_ID.findall(body or "")))
    delay = _RETRY_DELAY.search(body or "")
    return " ".join(x for x in (f"[{ids}]" if ids else "", f"retry in {delay.group(1)}s." if delay else "") if x)


class ModelQuota:
    """Đếm lượt và ghi model nào đang nghỉ, theo từng key. Lưu ra tệp để tắt mở app không quên."""

    def __init__(self, path: Optional[Path] = None, now: Callable[[], float] = time.time) -> None:
        self.path = path
        self.now = now
        self._sent: Dict[str, Deque[Tuple[float, int]]] = {}
        self._spent: Dict[str, Tuple[str, int]] = {}  # -> (ngày của hãng, số lượt)
        self._blocked: Dict[str, float] = {}
        self._load()

    @staticmethod
    def _provider(key: str) -> str:
        return key.partition(":")[0]

    @classmethod
    def _counter(cls, key: str, model: str) -> str:
        """OpenRouter đếm chung mọi model miễn phí của tài khoản."""
        free = cls._provider(key) == "openrouter" and ("openrouter", model) in _BY_ID
        return f"{key}|{'*' if free else model}"

    def _load(self) -> None:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8")) if self.path else {}
            self._spent = {str(k): (str(v[0]), int(v[1])) for k, v in (data.get("spent") or {}).items()}
            self._blocked = {str(k): float(v) for k, v in (data.get("blocked") or {}).items()}
        except (OSError, ValueError, TypeError, AttributeError, LookupError):
            self._spent, self._blocked = {}, {}

    def _save(self) -> None:
        if not self.path:
            return
        now = self.now()
        self._blocked = {k: v for k, v in self._blocked.items() if v > now}
        self._spent = {k: v for k, v in self._spent.items() if v[0] == quota_day(self._provider(k), now)}
        try:
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps({"spent": self._spent, "blocked": self._blocked}), encoding="utf-8")
            tmp.replace(self.path)
        except OSError:
            pass  # không ghi được thì vẫn nhớ trong phiên này

    def spent(self, key: str, model: str) -> int:
        day, count = self._spent.get(self._counter(key, model), ("", 0))
        return count if day == quota_day(self._provider(key), self.now()) else 0

    def blocked_for(self, key: str, model: str) -> float:
        """Số giây model này còn phải nghỉ theo lời hãng."""
        return max(0.0, self._blocked.get(f"{key}|{model}", 0.0) - self.now())

    def _recent(self, ref: str) -> Deque[Tuple[float, int]]:
        now = self.now()
        kept = deque((t, n) for t, n in self._sent.get(ref, ()) if now - WINDOW_SEC < t <= now + WINDOW_SEC)
        self._sent[ref] = kept
        return kept

    def _cost(self, key: str, tokens: int) -> int:
        return tokens + (GROQ_ANSWER_TOKENS if self._provider(key) == "groq" else 0)

    def minute_wait(self, key: str, model: str, tokens: int) -> float:
        """Số giây phải chờ để không vượt lượt và token mỗi phút của bảng."""
        limits = _BY_ID.get((self._provider(key), model))
        if not limits:
            return 0.0
        sent = self._recent(self._counter(key, model))
        wait_until = sent[-limits.rpm][0] + WINDOW_SEC if len(sent) >= limits.rpm else 0.0
        room = limits.tpm - self._cost(key, tokens)
        total = sum(n for _t, n in sent)
        for t, n in sent:
            if total <= room:
                break
            total -= n
            wait_until = max(wait_until, t + WINDOW_SEC)
        return max(0.0, wait_until - self.now())

    def note(self, key: str, model: str, tokens: int, delay: float = 0.0) -> None:
        """Ghi một lượt sẽ gửi sau `delay` giây."""
        self._recent(self._counter(key, model)).append((self.now() + delay, self._cost(key, tokens)))

    def succeeded(self, key: str, model: str) -> None:
        self._spent[self._counter(key, model)] = (quota_day(self._provider(key), self.now()), self.spent(key, model) + 1)
        self._blocked.pop(f"{key}|{model}", None)
        self._save()

    def block(self, key: str, model: str, sec: float) -> None:
        self._blocked[f"{key}|{model}"] = self.now() + sec
        self._save()

    def block_until_tomorrow(self, key: str, model: str) -> None:
        self.block(key, model, next_midnight(self._provider(key), self.now()) - self.now())

    def hit_limit(self, key: str, model: str, body: str) -> float:
        """Hãng báo 429. Trả về số giây model này phải nghỉ."""
        provider, low = self._provider(key), (body or "").lower()
        # Hết lượt trong ngày mà hãng không nói bao giờ có lại thì một giờ sau mới hỏi lại.
        rest = min(max(retry_sec(body) or (3600.0 if is_daily(body) else 60.0), 1.0) + 0.5, 86_400.0)
        if provider == "gemini" and is_daily(body):
            self.block_until_tomorrow(key, model)
        elif provider == "openrouter" and "free-models-per-" in low:
            if "per-day" in low:
                rest = next_midnight(provider, self.now()) - self.now()
            for m in {model, *(m.id for m in models_of(provider))}:
                self.block(key, m, rest)
        elif provider == "openrouter" and "credit" in low:
            self.block(key, model, 3600.0)  # hết tiền cho model trả phí, hoặc tài khoản đang âm
        else:
            self.block(key, model, rest)
        return self.blocked_for(key, model)

    def hit_search(self, key: str, model: str, body: str) -> None:
        """Google báo 429 cho lượt có tìm Google. Lượt tìm tính chung cho các model cùng đời, nên cả đời đó thôi tìm."""
        if not is_search_limit(body):
            self.hit_limit(key, model, body)
            return
        for m in {model, *(m.id for m in models_of("gemini") if (m.id == FREE_SEARCH) == (model == FREE_SEARCH))}:
            self.hit_limit(key, m + SEARCH, body)

    def key_out_for(self, key: str) -> float:
        """Số giây tới khi key có lại ít nhất một model; 0 nếu key vẫn còn model dùng được."""
        return min((self.blocked_for(key, m.id) for m in models_of(self._provider(key))), default=0.0)

    def forget_blocks(self) -> None:
        """Người dùng bấm thử lại: hỏi hãng lại từ đầu, vẫn giữ số lượt đã đếm."""
        self._blocked.clear()
        self._sent.clear()
        self._save()
