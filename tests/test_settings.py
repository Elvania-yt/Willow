import json

import pytest

from willow.core.paths import settings_path
from willow.core.settings import SCHEMA, Settings


def _defaults():
    return {s.key: s.default for s in SCHEMA}


def test_missing_file_gives_defaults_and_creates_file():
    path = settings_path()
    settings = Settings.load(path)
    assert path.exists()
    for key, default in _defaults().items():
        assert settings.get(key) == default


def test_file_has_synced_and_local_sections():
    path = settings_path()
    Settings.load(path)
    data = json.loads(path.read_text(encoding="utf-8"))
    assert "personality.tone" in data["synced"]
    assert "files.forbidden_folders" in data["local"]
    assert "files.forbidden_folders" not in data["synced"]


def test_set_is_saved_and_reloaded():
    path = settings_path()
    settings = Settings.load(path)
    settings.set("personality.tone", "butler")
    settings.set("files.forbidden_folders", [r"C:\Secret"])
    reloaded = Settings.load(path)
    assert reloaded.get("personality.tone") == "butler"
    assert reloaded.get("files.forbidden_folders") == [r"C:\Secret"]


def test_accented_values_survive_round_trip():
    path = settings_path()
    settings = Settings.load(path)
    settings.set("files.forbidden_folders", [r"C:\Users\Léa\Données privées"])
    assert Settings.load(path).get("files.forbidden_folders") == [
        r"C:\Users\Léa\Données privées"
    ]


def test_invalid_value_is_refused():
    settings = Settings.load(settings_path())
    with pytest.raises(ValueError):
        settings.set("personality.tone", "pirate")
    with pytest.raises(ValueError):
        settings.set("general.autostart_delay", -5)
    with pytest.raises(ValueError):
        settings.set("general.autostart_delay", True)  # un booléen n'est pas un entier
    with pytest.raises(ValueError):
        settings.set("files.forbidden_folders", [42])


def test_unknown_key_is_refused():
    settings = Settings.load(settings_path())
    with pytest.raises(KeyError):
        settings.get("nexiste.pas")
    with pytest.raises(KeyError):
        settings.set("nexiste.pas", 1)


def test_get_returns_a_copy():
    settings = Settings.load(settings_path())
    settings.set("files.forbidden_folders", [r"C:\A"])
    folders = settings.get("files.forbidden_folders")
    folders.append(r"C:\B")
    assert settings.get("files.forbidden_folders") == [r"C:\A"]


def test_reset_restores_default():
    settings = Settings.load(settings_path())
    settings.set("personality.tone", "casual")
    settings.reset("personality.tone")
    assert settings.get("personality.tone") == "sober"


def test_corrupted_file_is_quarantined_and_defaults_used():
    path = settings_path()
    path.write_text("{ ceci n'est pas du JSON", encoding="utf-8")
    settings = Settings.load(path)
    assert settings.get("personality.tone") == "sober"
    backups = list(path.parent.glob("settings.corrupt-*.json"))
    assert len(backups) == 1
    assert "ceci n'est pas du JSON" in backups[0].read_text(encoding="utf-8")
    # Le fichier principal a été recréé, propre.
    json.loads(path.read_text(encoding="utf-8"))


def test_file_saved_with_bom_is_still_read():
    path = settings_path()
    content = json.dumps({"version": 1, "synced": {"personality.tone": "casual"}})
    path.write_text(content, encoding="utf-8-sig")
    settings = Settings.load(path)
    assert settings.get("personality.tone") == "casual"
    assert not list(path.parent.glob("settings.corrupt-*.json"))


def test_non_object_root_is_treated_as_corrupted():
    path = settings_path()
    path.write_text("[1, 2, 3]", encoding="utf-8")
    Settings.load(path)
    assert list(path.parent.glob("settings.corrupt-*.json"))


def test_invalid_and_unknown_values_fall_back_to_defaults():
    path = settings_path()
    path.write_text(
        json.dumps(
            {
                "version": 1,
                "synced": {"personality.tone": "pirate", "inconnu": 1},
                "local": {"general.autostart_delay": 45},
            }
        ),
        encoding="utf-8",
    )
    settings = Settings.load(path)
    assert settings.get("personality.tone") == "sober"
    assert settings.get("general.autostart_delay") == 45
    data = json.loads(path.read_text(encoding="utf-8"))
    assert "inconnu" not in data["synced"]
    assert data["synced"]["personality.tone"] == "sober"
    # Les réglages absents du fichier y ont été ajoutés.
    assert "general.hotkey" in data["local"]


def test_bad_section_type_is_ignored():
    path = settings_path()
    path.write_text(json.dumps({"version": 1, "synced": [1, 2], "local": {}}), encoding="utf-8")
    settings = Settings.load(path)
    assert settings.get("personality.tone") == "sober"


def test_listeners_are_notified_only_on_real_change():
    settings = Settings.load(settings_path())
    seen = []
    settings.subscribe(lambda key, value: seen.append((key, value)))
    settings.set("personality.tone", "casual")
    settings.set("personality.tone", "casual")  # même valeur : pas de notification
    assert seen == [("personality.tone", "casual")]


def test_crashing_listener_does_not_block_others_or_saving():
    path = settings_path()
    settings = Settings.load(path)
    seen = []

    def broken(key, value):
        raise RuntimeError("boum")

    settings.subscribe(broken)
    settings.subscribe(lambda key, value: seen.append(key))
    settings.set("personality.tone", "butler")
    assert seen == ["personality.tone"]
    assert Settings.load(path).get("personality.tone") == "butler"


def test_synced_values_exclude_machine_settings():
    settings = Settings.load(settings_path())
    synced = settings.synced_values()
    assert "personality.tone" in synced
    assert "files.forbidden_folders" not in synced
    assert "general.hotkey" not in synced
