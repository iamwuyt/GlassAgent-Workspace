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


class PcToPhone(unittest.TestCase):
    def test_pc_playbook_never_sent_to_phone(self):
        with self.assertRaises(ValueError):
            skill_sync.export_skill_json(PLAYBOOK)
        with self.assertRaises(ValueError):
            skill_sync.run_on_phone_frame(PLAYBOOK)

    def test_run_on_phone_dispatch(self):
        pb = skill_sync.skill_to_playbook(ANDROID_SKILL)
        frame = skill_sync.run_on_phone_frame(pb)
        self.assertEqual(frame["type"], "agent_dispatch")
        self.assertEqual(frame["payload"]["skillId"], "sk_custom_01")

    def test_export_wrapper_restores_original(self):
        pb = skill_sync.skill_to_playbook(ANDROID_SKILL)
        out = skill_sync.export_skill_json(pb, exported_at="2026-12-18T00:00:00Z")
        self.assertEqual(out["schemaVersion"], "1.0")
        self.assertEqual(out["skill"], ANDROID_SKILL)


class SkillToPlaybook(unittest.TestCase):
    def test_android_skill_kept_whole(self):
        pb = skill_sync.skill_to_playbook(ANDROID_SKILL)
        self.assertEqual(pb["platform"], "android")
        self.assertEqual(pb["id"], "and_sk_custom_01")
        self.assertEqual(pb["steps"][0], 'Chạm "Tạo" (50%, 92%)')
        self.assertEqual(pb["steps"][1], "Vuốt lên")
        self.assertEqual(pb["steps"][2], "Nhập chữ: xin chào")
        self.assertIn("tiktok", pb["keywords"])
        self.assertEqual(pb["android_skill"], ANDROID_SKILL)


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
        store.items = [PLAYBOOK, skill_sync.skill_to_playbook(ANDROID_SKILL)]
        frames = skill_sync.outgoing_skill_frames(store)
        self.assertEqual(len(frames), 1)  # playbook PC bị bỏ qua
        self.assertEqual(frames[0]["type"], "skill_sync")
        self.assertEqual(frames[0]["payload"]["source"], "pc")
        self.assertEqual(frames[0]["payload"]["skill"]["id"], "sk_custom_01")


class PhoneToPc(unittest.TestCase):
    def test_list_only_pc_playbooks(self):
        store = FakeStore()
        store.items = [PLAYBOOK, skill_sync.skill_to_playbook(ANDROID_SKILL)]
        frame = skill_sync.playbook_list_frame(store)
        self.assertEqual(frame["type"], "playbook_list")
        self.assertEqual([p["id"] for p in frame["payload"]["playbooks"]], ["a1b2c3d4"])
        self.assertEqual(frame["payload"]["playbooks"][0]["steps"][0], "Mở vnexpress.net")

    def test_run_prompt(self):
        store = FakeStore()
        store.items = [PLAYBOOK, skill_sync.skill_to_playbook(ANDROID_SKILL)]
        self.assertEqual(skill_sync.run_prompt_for(store, "a1b2c3d4"),
                         "[Chạy quy trình đã lưu: Tổng hợp tin tức nhanh]")
        self.assertIsNone(skill_sync.run_prompt_for(store, "and_sk_custom_01"))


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
