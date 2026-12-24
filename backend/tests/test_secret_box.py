"""API key không nằm chữ thường trên ổ đĩa. Trên Windows chạy DPAPI thật, nơi khác dùng bản giả."""
import base64
import json
import sys

import pytest

import secret_box
from config_store import ConfigStore


@pytest.fixture(autouse=True)
def box(monkeypatch, tmp_path):
    monkeypatch.setenv("APPDATA", str(tmp_path))
    if sys.platform != "win32":
        monkeypatch.setattr(secret_box, "available", lambda: True)
        monkeypatch.setattr(secret_box, "_crypt", lambda data, lock: data[::-1])


def on_disk(store):
    return store.config_path.read_text(encoding="utf-8")


def test_round_trip():
    kept = secret_box.lock("gsk_bí mật")
    assert kept.startswith("dpapi:") and "gsk" not in kept
    assert secret_box.unlock(kept) == "gsk_bí mật"
    assert secret_box.lock(kept) == kept and secret_box.unlock("chữ thường") == "chữ thường" and secret_box.lock("") == ""


def test_key_is_locked_on_disk_and_open_in_memory():
    store = ConfigStore()
    store.add_api_key("groq", "a", "gsk_rat_bi_mat")
    assert "gsk_rat_bi_mat" not in on_disk(store)
    again = ConfigStore()
    assert again.get_enabled_keys("groq")[0]["key"] == "gsk_rat_bi_mat"
    assert again.export_backup(include_keys=True)["config"]["provider_keys"]["groq"][0]["key"] == "gsk_rat_bi_mat"


def test_old_file_is_locked_at_first_start():
    store = ConfigStore()
    store.add_api_key("groq", "a", "gsk_cu")
    raw = json.loads(on_disk(store))
    raw["providers"]["groq"]["keys"][0]["key"] = "gsk_cu"
    store.config_path.write_text(json.dumps(raw), encoding="utf-8")
    assert ConfigStore().get_enabled_keys("groq")[0]["key"] == "gsk_cu"
    assert "gsk_cu" not in on_disk(store)


def test_key_from_another_computer_reads_as_empty(monkeypatch):
    def refuse(_data, _lock):
        raise OSError("sai tài khoản")
    store = ConfigStore()
    store.add_api_key("groq", "a", "gsk_x")
    monkeypatch.setattr(secret_box, "_crypt", refuse)
    assert secret_box.unlock("dpapi:" + base64.b64encode(b"abc").decode()) == ""
    assert secret_box.lock("gsk_y") == "gsk_y"  # không khóa được thì vẫn giữ key
