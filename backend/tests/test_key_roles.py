"""Chế độ Key API: 1 key Điều phối, các key còn lại là Sub-Agent (chỉ gọi khi cần)."""
import key_roles
from fake_llm import key_entry


def make_cfg(enabled=True, coord="groq:q1"):
    return {
        "providers": {
            "gemini": {"keys": [key_entry("g1"), key_entry("g2")]},
            "groq": {"keys": [key_entry("q1")]},
            "pollinations": {"keys": [key_entry("p1")]},  # nhà cung cấp chỉ tạo ảnh: không nhận vai
        },
        "settings": {"key_roles_enabled": enabled, "coordinator_key": coord},
    }


def ids(route):
    return [e["id"] for _, e in route]


def test_off_returns_none():
    assert key_roles.route_keys(make_cfg(enabled=False), "chat", True) is None
    assert key_roles.route_keys(make_cfg(coord=""), "chat", True) is None


def test_coordinator_handles_every_role_outside_branches():
    cfg = make_cfg()
    for role in ("chat", "search", "thinking", "coder", "coordinator", "vision"):
        assert ids(key_roles.route_keys(cfg, role, True)) == ["q1", "g1", "g2"], role
        assert ids(key_roles.route_keys(cfg, role, False)) == ["q1"], role


def test_branch_uses_its_own_subagent_key():
    cfg = make_cfg()
    for slot, first in ((0, "g1"), (1, "g2"), (2, "g1")):
        tok = key_roles.set_subagent_slot(slot)
        try:
            route = ids(key_roles.route_keys(cfg, "coordinator", True))
            assert route[0] == first
            assert route[-1] == "q1"  # key Điều phối chỉ là phương án cuối
            assert ids(key_roles.route_keys(cfg, "chat", False)) == [first]
        finally:
            key_roles.reset_subagent_slot(tok)


def test_exhausted_keys_pushed_last():
    cfg = make_cfg()
    cfg["providers"]["gemini"]["keys"][0]["status"] = "quota_exceeded"
    assert ids(key_roles.route_keys(cfg, "chat", True)) == ["q1", "g2", "g1"]


def test_disabled_coordinator_key_falls_back_to_pool():
    cfg = make_cfg()
    cfg["providers"]["groq"]["keys"][0]["enabled"] = False
    assert ids(key_roles.route_keys(cfg, "chat", True)) == ["g1", "g2"]


def test_single_key_does_everything():
    cfg = {"providers": {"groq": {"keys": [key_entry("q1")]}},
           "settings": {"key_roles_enabled": True, "coordinator_key": "groq:q1"}}
    tok = key_roles.set_subagent_slot(3)
    try:
        assert ids(key_roles.route_keys(cfg, "chat", True)) == ["q1"]
    finally:
        key_roles.reset_subagent_slot(tok)


def test_ordered_provider_keys_and_describe():
    cfg = make_cfg()
    assert [e["id"] for e in key_roles.ordered_provider_keys(cfg, "gemini")] == ["g1", "g2"]
    assert key_roles.ordered_provider_keys(make_cfg(enabled=False), "gemini") is None
    d = key_roles.describe(cfg)
    assert d["enabled"] and d["coordinator"]["ref"] == "groq:q1"
    assert [s["ref"] for s in d["subagents"]] == ["gemini:g1", "gemini:g2"]


def test_parallel_limit_follows_subagent_count():
    cfg = make_cfg()
    assert key_roles.max_parallel_subtasks(cfg) == 4
    cfg["providers"]["gemini"]["keys"] = [key_entry(f"g{i}") for i in range(12)]
    assert key_roles.max_parallel_subtasks(cfg) == 5
    assert key_roles.max_parallel_subtasks(make_cfg(enabled=False)) == 4


def many_keys(**settings):
    cfg = make_cfg()
    cfg["providers"]["gemini"]["keys"] = [key_entry(f"g{i}") for i in range(1, 9)]
    cfg["settings"].update(settings)
    return cfg


def test_five_slots_are_set_separately_and_auto_slots_fill_the_rest():
    cfg = many_keys(coordinator_rpm=20, reserve_rpm=3, subagents=[
        {"key": "gemini:g4", "model": "gemini-2.5-pro", "rpm": 5},
        {"key": "", "rpm": 7},
        {"key": "gemini:g1", "rpm": "9"},
    ])
    d = key_roles.describe(cfg)
    assert [s["ref"] for s in d["subagents"]] == ["gemini:g4", "gemini:g2", "gemini:g1", "gemini:g3", "gemini:g5"]
    assert [s["rpm"] for s in d["subagents"]] == [5, 7, 9, 0, 0]
    assert [(s["ref"], s["rpm"]) for s in d["reserves"]] == [("gemini:g6", 3), ("gemini:g7", 3), ("gemini:g8", 3)]
    assert d["coordinator"]["rpm"] == 20
    assert key_roles.model_for(cfg, "gemini", "g4") == "gemini-2.5-pro"
    assert key_roles.model_for(cfg, "gemini", "g1") == ""


def test_slot_with_missing_duplicate_or_coordinator_key_becomes_auto():
    cfg = many_keys(subagents=[
        {"key": "groq:q1", "model": "x"}, {"key": "gemini:g2"}, {"key": "gemini:g2", "model": "y"}, {"key": "gemini:gone"},
    ])
    d = key_roles.describe(cfg)
    assert [s["ref"] for s in d["subagents"]] == ["gemini:g1", "gemini:g2", "gemini:g3", "gemini:g4", "gemini:g5"]
    assert [s["model"] for s in d["subagents"]] == [""] * 5


def test_branch_borrows_reserve_keys_before_other_branches():
    tok = key_roles.set_subagent_slot(1)
    try:
        route = ids(key_roles.route_keys(many_keys(), "chat", True))
    finally:
        key_roles.reset_subagent_slot(tok)
    assert route == ["g2", "g6", "g7", "g8", "g3", "g4", "g5", "g1", "q1"]


def test_limits_ignored_when_key_mode_off_and_bad_values_cleaned():
    cfg = many_keys(coordinator_rpm=20)
    cfg["settings"]["key_roles_enabled"] = False
    assert key_roles.rpm_for(cfg, "groq", "q1") == 0
    assert [key_roles.clean_rpm(x) for x in (-5, "abc", None, 10**9, float("inf"), "12")] == [0, 0, 0, 10_000, 0, 12]
    assert len(key_roles.normalize_slots("rác")) == 5
    assert len(key_roles.normalize_slots([{}] * 9)) == 5
