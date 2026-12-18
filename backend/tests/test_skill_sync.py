"""Chạy: python -m unittest discover -s backend/tests (từ gốc repo)."""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import skill_sync  # noqa: E402

ANDROID_SKILL = {
    "id": "sk_custom_01",
    "name": "Đăng video TikTok (5 bước)",
    "trigger": "tiktok",
    "mode": "hybrid",
    "humanize": True,
    "steps": [
        {"order": 1, "type": "tap", "xRatio": 0.5, "yRatio": 0.92, "targetText": "Tạo",
         "delayRangeSec": [0.8, 1.8], "riskTier": "green"},
        {"order": 2, "type": "swipe", "fromRatio": [0.5, 0.78], "toRatio": [0.5, 0.25],
         "durationMs": 420, "delayRangeSec": [1.0, 2.4], "riskTier": "green"},
        {"order": 3, "type": "input", "text": "xin chào", "delayRangeSec": [0.8, 1.8], "riskTier": "yellow"},
    ],
    "memories": [{"tag": "Tự học", "text": "Khi hiện popup cập nhật, bấm Để sau."}],
}

PLAYBOOK = {
    "id": "a1b2c3d4",
    "title": "Tổng hợp tin tức nhanh",
    "keywords": ["tin tức", "vnexpress"],
    "preferred_mode": "browser_cdp",
    "steps": ["Mở vnexpress.net", "Đọc 5 tin đầu", "Tóm tắt"],
    "fallback_notes": "Nếu trang chậm thì thử tuoitre.vn",
}


class FakeStore:
    def __init__(self):
        self.items = []

    def list_playbooks(self):
        return list(self.items)

    def upsert_playbook(self, pb):
        for i, cur in enumerate(self.items):
            if cur["id"] == pb["id"]:
                self.items[i] = {**cur, **pb}
                return self.items[i]
        self.items.insert(0, pb)
        return pb


class PlaybookToSkill(unittest.TestCase):
    def test_steps_become_instructions(self):
        sk = skill_sync.playbook_to_skill(PLAYBOOK)
        self.assertEqual(sk["id"], "pb_a1b2c3d4")
        self.assertEqual(sk["mode"], "ai")
        self.assertEqual(sk["trigger"], "tin tức")
        self.assertEqual([s["type"] for s in sk["steps"]], ["instruction"] * 3)
        self.assertEqual(sk["steps"][1]["text"], "Đọc 5 tin đầu")
        self.assertEqual(sk["steps"][2]["order"], 3)
        self.assertEqual(sk["memories"], [{"tag": "PC", "text": PLAYBOOK["fallback_notes"]}])

    def test_export_wrapper(self):
        out = skill_sync.export_skill_json({"id": "x"}, exported_at="2026-12-18T00:00:00Z")
        self.assertEqual(out["schemaVersion"], "1.0")
        self.assertEqual(out["skill"], {"id": "x"})


class SkillToPlaybook(unittest.TestCase):
    def test_android_skill_kept_whole(self):
        pb = skill_sync.skill_to_playbook(ANDROID_SKILL)
        self.assertEqual(pb["platform"], "android")
        self.assertEqual(pb["id"], "and_sk_custom_01")
        self.assertEqual(pb["steps"][0], 'Chạm "Tạo" (50%, 92%)')
        self.assertEqual(pb["steps"][1], "Vuốt lên")
        self.assertEqual(pb["steps"][2], "Nhập chữ: xin chào")
        self.assertIn("tiktok", pb["keywords"])
        # Gửi ngược xuống điện thoại phải ra đúng Kĩ Năng gốc.
        self.assertEqual(skill_sync.playbook_to_skill(pb), ANDROID_SKILL)

    def test_playbook_round_trip_through_phone(self):
        sk = skill_sync.playbook_to_skill(PLAYBOOK)
        sk["steps"][0]["text"] = "Mở vnexpress.net/thoi-su"
        back = skill_sync.skill_to_playbook(sk)
        self.assertEqual(back["id"], "a1b2c3d4")
        self.assertNotIn("platform", back)
        self.assertEqual(back["steps"][0], "Mở vnexpress.net/thoi-su")
        self.assertEqual(back["fallback_notes"], PLAYBOOK["fallback_notes"])


class StoreHelpers(unittest.TestCase):
    def test_incoming_updates_same_playbook(self):
        store = FakeStore()
        first = skill_sync.apply_incoming_skill(store, {"source": "android", "skill": ANDROID_SKILL})
        edited = dict(ANDROID_SKILL, name="Đăng TikTok (sửa)")
        second = skill_sync.apply_incoming_skill(store, {"skill": edited})
        self.assertEqual(first["id"], second["id"])
        self.assertEqual(len(store.items), 1)
        self.assertEqual(store.items[0]["title"], "Đăng TikTok (sửa)")

    def test_rejects_bad_payload(self):
        with self.assertRaises(ValueError):
            skill_sync.apply_incoming_skill(FakeStore(), {"foo": 1})

    def test_outgoing_frames(self):
        store = FakeStore()
        store.items = [PLAYBOOK, {"id": "empty", "title": "Rỗng", "steps": []}]
        frames = skill_sync.outgoing_skill_frames(store)
        self.assertEqual(len(frames), 1)
        self.assertEqual(frames[0]["type"], "skill_sync")
        self.assertEqual(frames[0]["payload"]["skill"]["id"], "pb_a1b2c3d4")


class RealConfigStore(unittest.TestCase):
    def test_android_playbook_hidden_from_pc_agent(self):
        try:
            import config_store
        except Exception as exc:  # thiếu thư viện trên máy test
            self.skipTest(str(exc))
        with tempfile.TemporaryDirectory() as tmp:
            os.environ["APPDATA"] = tmp
            os.environ["HOME"] = tmp
            store = config_store.ConfigStore()
            store.playbooks_path = __import__("pathlib").Path(tmp) / "playbooks.json"
            skill_sync.apply_incoming_skill(store, {"skill": ANDROID_SKILL})
            self.assertEqual(len(store.list_playbooks()), 1)
            self.assertEqual(store.find_relevant_playbooks("đăng video tiktok"), [])


if __name__ == "__main__":
    unittest.main()
