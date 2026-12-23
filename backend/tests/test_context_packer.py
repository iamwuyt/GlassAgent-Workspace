"""Gói ngữ cảnh 8.000 token: không vượt ngưỡng, giữ đúng phần cần giữ, và khóa định dạng theo từng hãng."""
import asyncio
import datetime
import json
from pathlib import Path

import httpx
import pytest

import agent_engine
import context_packer as cp
import fake_llm
import llm_providers as lp
from context_packer import Section, estimate_tokens
from test_agent_reliability import DONE, _noemit, engine, script  # noqa: F401

STORY = "Giá vàng miếng sáng nay tăng mạnh, nhiều cửa hàng ở Hà Nội giới hạn mỗi khách mua tối đa 2 chỉ. "


def big_page(elements=150, text=6000):
    els = [{"id": i, "tag": "a", "text": f"Bài viết số {i} về kinh tế và đời sống", "href": f"https://bao.vn/bai-viet-dai-{i}-48{i}123.html"}
           for i in range(1, elements + 1)]
    els[elements - 2] = {"id": elements - 1, "tag": "input", "text": "Ô tìm kiếm cuối trang"}
    els[elements - 1] = {"id": elements, "tag": "button", "text": "Nút cuối trang"}
    return {"title": "Trang chủ", "url": "https://bao.vn/", "scrollY": 0, "scrollHeight": 9000, "text": (STORY * 100)[:text], "elements": els}


def talk(turns, answer=600):
    out = []
    for i in range(1, turns + 1):
        out += [{"role": "user", "content": f"Câu hỏi thứ {i}: " + STORY}, {"role": "assistant", "content": f"Trả lời thứ {i}: " + (STORY * 20)[:answer]}]
    return out


def test_estimate_is_never_far_below_the_real_count():
    """Số đếm o200k lấy từ gói gpt-tokenizer; Android và iPhone đối chiếu cùng tệp này."""
    for s in json.loads((Path(__file__).parent / "token_samples.json").read_text(encoding="utf-8")):
        assert estimate_tokens(s["text"]) == s["estimate"] >= s["o200k"] * 0.95, s["text"]


@pytest.mark.parametrize("system", [agent_engine.BROWSER_CDP_SYSTEM_PROMPT, agent_engine.VISION_SYSTEM_PROMPT])
@pytest.mark.parametrize("output", [1400, 3000, 4500])
def test_twenty_turns_and_a_huge_page_fit_in_8k(system, output):
    msgs, page = talk(20, 3000), big_page()
    packed = cp.pack(system, [
        Section("Yêu cầu:", "Tìm giá vàng rồi so sánh hai cửa hàng", floor=900, rank=1, from_user=True),
        Section("HỘI THOẠI:", limit=3500, floor=900, rank=3, render=lambda n: cp.conversation_block(msgs, n)),
        Section("TRANG:", limit=3800, floor=2200, rank=3, render=lambda n: cp.page_block(page, n, "giá vàng")),
    ], output=output, image=system is agent_engine.VISION_SYSTEM_PROMPT)
    assert packed.tokens <= cp.TOTAL_TOKENS and packed.wide is None
    assert "Tìm giá vàng rồi so sánh hai cửa hàng" in packed.user
    if output == 1400:
        assert packed.tokens > 6500, "còn chỗ mà không dùng"
        assert "Nút cuối trang" in packed.user and "Câu hỏi thứ 20" in packed.user


def test_conversation_keeps_three_turns_and_shrinks_the_rest():
    msgs = talk(20, 200)
    text = cp.conversation_block(msgs, 3500)
    for m in msgs[-6:]:
        assert m["content"].strip() in text
    assert "Câu hỏi thứ 17" in text and msgs[33]["content"] not in text
    assert text.index("Tóm tắt phần trước") < text.index("Câu hỏi thứ 17") < text.index("Các lượt gần nhất")
    assert estimate_tokens(text) <= 3500
    assert estimate_tokens(cp.conversation_block(talk(20, 3000), 600)) <= 600
    assert cp.conversation_block([], 500) == ""


def test_saved_summary_of_a_long_chat_is_kept():
    msgs = [{"role": "assistant", "content": "[Tóm tắt] đã chốt mua xe CT581", "is_compact_summary": True}, *talk(3, 100)]
    assert "đã chốt mua xe CT581" in cp.conversation_block(msgs, 3000)


def test_history_keeps_three_steps_and_the_latest_long_result():
    lines = [f"Bước {i}: đọc trang | Ghi nhận: giá {i}00 nghìn -> " + "nội dung dài " * 60 for i in range(1, 8)]
    lines += ["Bước 8: xem | Ghi nhận: đủ -> " + "a" * 3000, "Bước 9: đọc tệp -> " + "b" * 3000, "Bước 10: chờ -> xong"]
    text = cp.history_block(lines, 2600)
    assert estimate_tokens(text) <= 2600
    assert "b" * 3000 in text and "a" * 500 not in text and text.endswith("Bước 10: chờ -> xong")
    assert "Ghi nhận: giá 700 nghìn" in text  # số liệu của bước cũ không mất
    assert "nội dung dài nội dung dài nội dung dài nội dung dài nội dung dài nội dung dài" not in text
    for limit in (40, 200, 900):
        assert estimate_tokens(cp.history_block(lines, limit)) <= limit


def test_page_drops_links_before_inputs_and_buttons():
    page = big_page()
    page["elements"][99]["text"] = "Giá vàng hôm nay"
    text = cp.page_block(page, 2000, "xem giá vàng")
    assert estimate_tokens(text) <= 2000
    assert "[149] <input>" in text and "[150] <button>" in text and "[100] <a> Giá vàng hôm nay" in text
    assert "phần tử ít quan trọng" in text
    ids = [int(x.split("]")[0][1:]) for x in text.splitlines() if x.startswith("[")]
    assert ids == sorted(ids)
    small = cp.page_block(big_page(5, 300), 2000)
    assert "https://bao.vn/bai-viet-dai-1-481123.html" in small and "đã lược" not in small
    assert "Chưa mở trang" in cp.page_block(None, 2000)


def test_long_text_from_the_user_is_only_cut_for_small_windows():
    doc = "ĐẦU TỆP " + STORY * 400 + " CUỐI TỆP"
    packed = cp.pack("hệ thống", [Section("Yêu cầu:", "tóm tắt", floor=300, rank=1, from_user=True),
                                  Section("", doc, floor=1500, rank=2, keep="ends", from_user=True)], output=1800)
    assert packed.tokens <= 8000 and doc not in packed.user
    assert "ĐẦU TỆP" in packed.user and "CUỐI TỆP" in packed.user and "đã rút gọn" in packed.user
    assert doc in packed.wide


def test_wide_prompt_goes_only_to_providers_that_can_read_it():
    from test_llm_complete import Store
    llm = lp.MultiProviderLLM(Store(enabled=False))
    asyncio.run(llm.complete("coordinator", "s", "bản ngắn", wide_prompt="bản dài", json_example='{"a":1}'))
    asyncio.run(llm.complete("chat", "s", "bản ngắn", wide_prompt="bản dài", json_example='{"a":1}'))
    groq, gemini = fake_llm.CALLS
    assert (groq["provider"], groq["user"]) == ("groq", "bản ngắn") and 'Ví dụ: {"a":1}' in groq["system"]
    assert (gemini["provider"], gemini["user"]) == ("gemini", "bản dài") and "Ví dụ" not in gemini["system"]
    assert "đúng 1 đối tượng JSON" in gemini["system"]


def test_context_line_names_the_time_of_day():
    line = cp.runtime_context("Quýt", "Agent", datetime.datetime(2026, 12, 23, 21, 5))
    assert "21:05 tối, thứ Tư ngày 23/12/2026" in line and "Quýt" in line and "Agent" in line


def test_every_agent_prompt_speaks_as_lumi():
    for name in ("COORDINATOR", "REPLAN", "BROWSER_CDP", "VISION"):
        prompt = getattr(agent_engine, f"{name}_SYSTEM_PROMPT")
        assert prompt.startswith(cp.LUMI_CORE) and "tier" not in prompt
        assert estimate_tokens(prompt) < 2000


# ---------------- Trong Agent và Chat thật ----------------

def test_agent_step_stays_under_8k(engine):  # noqa: F811
    class Tab:
        async def get_snapshot(self):
            return big_page()
    history = [f"Bước {i}: đọc -> " + STORY * 30 for i in range(1, 25)]
    asked = script(engine, [DONE])

    async def main():
        engine._deadline = 9e12
        sid = engine.store.create_session()["id"]
        return await engine._run_browser_cdp_loop(sid, "tìm giá vàng", ["x"] * 5, "full_auto", history, _noemit, cdp_client=Tab())
    assert asyncio.run(main())["status"] == "done"
    kw = asked[0]
    assert estimate_tokens(kw["system_prompt"] + kw["user_prompt"]) + kw["max_tokens"] <= 8000
    assert "Nút cuối trang" in kw["user_prompt"] and "Bước 24" in kw["user_prompt"] and kw["json_example"]


def test_chat_after_twenty_turns_stays_under_8k(engine):  # noqa: F811
    sid = engine.store.create_session()["id"]
    for m in talk(8, 2400):
        engine.store.append_message(sid, m)
    asked = script(engine, ["xong"])

    async def main():
        await engine.start_run(sid, "Vậy nên mua ở đâu?", _noemit, chat_mode="chat")
        await engine._current_task
    asyncio.run(main())
    kw = asked[0]
    assert estimate_tokens(kw["system_prompt"] + kw["user_prompt"]) + kw["max_tokens"] <= 8000
    assert "Câu hỏi thứ 8" in kw["user_prompt"] and kw["user_prompt"].count("Vậy nên mua ở đâu?") == 1
    assert kw["system_prompt"].startswith(cp.LUMI_CORE) and kw.get("json_example") is None


# ---------------- Chế độ JSON của từng hãng ----------------

def ask(monkeypatch, provider, model, replies):
    sent = []

    def handler(req):
        sent.append(json.loads(req.content))
        return replies[min(len(sent), len(replies)) - 1]
    real = httpx.AsyncClient
    with monkeypatch.context() as m:
        m.setattr(lp.httpx, "AsyncClient", lambda **_kw: real(transport=httpx.MockTransport(handler)))
        call = fake_llm.REAL["_call_single_key"]
        return asyncio.run(call(provider, "a:b", model, "hệ thống", "câu hỏi", json_mode=True)), sent


def chat_reply(text):
    return httpx.Response(200, json={"choices": [{"message": {"content": text}}]})


@pytest.mark.parametrize("provider,model", [("groq", "openai/gpt-oss-120b"), ("deepseek", "deepseek-flash"), ("openai", "o4-mini"), ("openrouter", "x/y")])
def test_json_mode_is_sent(monkeypatch, provider, model):
    text, sent = ask(monkeypatch, provider, model, [chat_reply("{}")])
    assert text == "{}" and len(sent) == 1 and sent[0]["response_format"] == {"type": "json_object"}


def test_cloudflare_and_claude_rely_on_the_prompt(monkeypatch):
    _text, sent = ask(monkeypatch, "cloudflare", "@cf/x", [chat_reply("{}")])
    assert "response_format" not in sent[0]
    _text, sent = ask(monkeypatch, "anthropic", "claude-sonnet-5-6", [httpx.Response(200, json={"content": [{"type": "text", "text": "{}"}]})])
    assert "response_format" not in sent[0]


def test_gemini_json_mode_and_gemma_without_it(monkeypatch):
    ok = httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": "{}"}]}}]})
    _text, sent = ask(monkeypatch, "gemini", "gemini-2.5-flash", [ok])
    assert sent[0]["generationConfig"]["responseMimeType"] == "application/json"
    _text, sent = ask(monkeypatch, "gemini", "gemma-3-27b-it", [ok])
    assert "responseMimeType" not in sent[0]["generationConfig"]
    rejected = httpx.Response(400, json={"error": {"message": "JSON mode is not enabled for this model"}})
    text, sent = ask(monkeypatch, "gemini", "gemini-la", [rejected, ok])
    assert text == "{}" and "responseMimeType" not in sent[1]["generationConfig"]


@pytest.mark.parametrize("first", [
    httpx.Response(400, json={"error": {"code": "json_validate_failed", "message": "Failed to generate JSON"}}),
    chat_reply("   "),
])
def test_failed_json_mode_is_asked_again_without_it(monkeypatch, first):
    text, sent = ask(monkeypatch, "deepseek", "deepseek-flash", [first, chat_reply('{"a":1}')])
    assert text == '{"a":1}' and len(sent) == 2 and "response_format" not in sent[1]


def test_groq_output_leaves_room_for_the_question():
    question = STORY * 150
    token = lp._effort_var.set("high")
    try:
        payload = {"max_tokens": 1400 + 6144}
        lp._fit_small_window("groq", payload, question)
        assert payload["max_tokens"] + estimate_tokens(question) <= 8000 and payload["max_tokens"] >= 1000
        for provider, text in (("gemini", question), ("groq", question * 5)):
            payload = {"max_tokens": 7000}
            lp._fit_small_window(provider, payload, text)
            assert payload["max_tokens"] == 7000
    finally:
        lp._effort_var.reset(token)
