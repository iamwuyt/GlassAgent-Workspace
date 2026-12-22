"""Giao diện Lumi: mặc định cho máy mới, đổi một lần cho máy cũ, sau đó tôn trọng lựa chọn của người dùng."""
import json

import pytest

from config_store import ConfigStore, get_data_dir


@pytest.fixture
def config_path(tmp_path, monkeypatch):
    monkeypatch.setenv("APPDATA", str(tmp_path))
    return get_data_dir() / "config.json"


def test_new_install_uses_lumi(config_path):
    settings = ConfigStore().get_public_config()["settings"]
    assert (settings["theme_pack"], settings["lumi_look"], settings["lumi_wallpaper"]) == ("lumi", "light", "white")


@pytest.mark.parametrize("old", ["classic", "studio_trio"])
def test_existing_install_switches_once_then_keeps_choice(config_path, old):
    config_path.write_text(json.dumps({"settings": {"theme_pack": old, "app_mode": "pro"}}), encoding="utf-8")
    store = ConfigStore()
    assert store.get_public_config()["settings"]["theme_pack"] == "lumi"
    assert store.get_public_config()["settings"]["app_mode"] == "pro"

    saved = json.loads(config_path.read_text(encoding="utf-8"))
    saved["settings"]["theme_pack"] = old
    config_path.write_text(json.dumps(saved), encoding="utf-8")
    assert ConfigStore().get_public_config()["settings"]["theme_pack"] == old
