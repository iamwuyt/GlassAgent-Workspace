"""100 quy trình có sẵn: đủ nội dung, chạy thẳng theo các bước, thiếu thông tin thì hỏi lại."""
import asyncio
import os

from fastapi.testclient import TestClient

import daily_playbooks as dp
import main
from test_agent_reliability import DONE, _noemit, engine, script  # noqa: F401

H = {"X-Glass-Token": os.environ["GLASS_AUTH_TOKEN"]}


def by_id(pid):
    return next(p for p in dp.PLAYBOOKS if p["id"] == dp.ID_PREFIX + pid)


def run(engine, prompt):  # noqa: F811
    async def go():
        sid = engine.store.create_session()["id"]
        await engine.start_run(session_id=sid, user_prompt=prompt, emit=_noemit, autonomy_mode="full_auto")
        for _ in range(200):
            await asyncio.sleep(0.02)
            if engine._current_task is None or engine._current_task.done():
                break
        return [m for m in engine.store.get_session(sid)["messages"] if m["role"] != "user"]
    return asyncio.run(go())


def test_100_complete_playbooks():
    pbs = dp.PLAYBOOKS
    assert len(pbs) == 100
    assert len({p["id"] for p in pbs}) == len({p["title"] for p in pbs}) == 100
    for p in pbs:
        assert p["preferred_mode"] in ("browser_cdp", "desktop_vision"), p["id"]
        assert len(p["steps"]) >= 2 and all(len(s) > 10 for s in p["steps"]), p["id"]
        assert bool(p["ask"]) == bool(p["example"]), p["id"]
        assert "]" not in p["title"], p["id"]


def test_every_keyword_points_to_one_playbook():
    for p in dp.PLAYBOOKS:
        for kw in p["keywords"]:
            assert dp.match(kw)["id"] == p["id"], kw
    assert dp.match("Dọn thư mục Tải về giúp tôi nhé!")["id"] == "daily_sort_downloads"
    assert dp.match("Xin chào, bạn khỏe không") is None


def test_api_lists_groups_without_touching_saved_playbooks():
    c = TestClient(main.app)
    groups = c.get("/api/daily-playbooks", headers=H).json()["groups"]
    assert sum(len(g["playbooks"]) for g in groups) == 100
    ids = {p["id"] for p in c.get("/api/playbooks", headers=H).json()["playbooks"]}
    assert not any(i.startswith(dp.ID_PREFIX) for i in ids)


def test_run_goes_straight_to_steps(engine, monkeypatch):  # noqa: F811
    asked = script(engine, [DONE])
    msgs = run(engine, "[Chạy quy trình đã lưu: So sánh giá sản phẩm]\nThông tin người dùng cung cấp: máy in HP 107w")
    assert msgs[-1]["content"].startswith(DONE["final_answer"])
    first = asked[0]["user_prompt"]
    # Lần gọi AI đầu tiên đã là thao tác trình duyệt, không qua Điều phối lập kế hoạch.
    assert "TRẠNG THÁI CHROME" in first
    assert "máy in HP 107w" in first and by_id("price_compare")["steps"][0] in first and dp.RULES in first


def test_missing_detail_asks_instead_of_running(engine):  # noqa: F811
    asked = script(engine, [DONE])
    msgs = run(engine, "[Chạy quy trình đã lưu: So sánh giá sản phẩm]")
    assert asked == []
    assert by_id("price_compare")["ask"] in msgs[-1]["content"]


def test_user_playbook_with_same_title_wins(engine):  # noqa: F811
    engine.store.save_playbook("Giá vàng hôm nay", ["vàng"], "browser_cdp", ["Mở trang riêng của tôi"])
    asked = script(engine, [DONE])
    run(engine, "[Chạy quy trình đã lưu: Giá vàng hôm nay]")
    assert "Mở trang riêng của tôi" in asked[0]["user_prompt"] and dp.RULES not in asked[0]["user_prompt"]
