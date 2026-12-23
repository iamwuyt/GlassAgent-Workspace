"""PC chỉ còn giao diện Lumi: máy mới, cấu hình cũ và bản sao lưu cũ đều về Lumi, các cài đặt khác giữ nguyên."""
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


@pytest.mark.parametrize("old", ["classic", "studio_trio", None])
def test_old_config_moves_to_lumi_and_keeps_the_rest(config_path, old):
    # "lumi_look" có sẵn: người dùng từng mở bản có Lumi rồi tự chọn lại giao diện cũ
    kept = {"app_mode": "pro", "lumi_look": "dark", "lumi_wallpaper": "v_lumen", "glass_opacity": 88, "glass_sound": False}
    config_path.write_text(json.dumps({"settings": {"theme_pack": old, "glass_material": "acrylic", **kept}}), encoding="utf-8")
    settings = ConfigStore().get_public_config()["settings"]
    assert settings["theme_pack"] == "lumi"
    assert {k: settings[k] for k in kept} == kept
    assert json.loads(config_path.read_text(encoding="utf-8"))["settings"]["theme_pack"] == "lumi"


def test_old_backup_cannot_bring_the_classic_look_back(config_path):
    store = ConfigStore()
    store.import_backup({"config": {
        "settings": {"theme_pack": "classic", "lumi_look": "liquid"},
        "model_roles": {"chat": {"provider": "groq", "model": "llama-3.3-70b-versatile"}},
    }})
    public = store.get_public_config()
    assert (public["settings"]["theme_pack"], public["settings"]["lumi_look"]) == ("lumi", "liquid")
    assert public["model_roles"]["chat"]["model"] == "openai/gpt-oss-120b"


def test_settings_api_ignores_theme_pack():
    from main import SettingsBody

    assert SettingsBody(theme_pack="classic", lumi_look="dark").model_dump(exclude_none=True) == {"lumi_look": "dark"}
