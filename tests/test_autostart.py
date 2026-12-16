"""Démarrage avec Windows, sur un faux registre (le vrai n'est jamais touché)."""

import pytest

from willow.app import WillowApp
from willow.core import autostart
from willow.core.paths import ENV_OVERRIDE, settings_path
from willow.core.settings import Settings


@pytest.fixture
def registry(monkeypatch):
    """Faux registre, et instance « réelle » (sans WILLOW_DATA_DIR) pour apply()."""
    store = {}
    monkeypatch.setattr(autostart, "_read_registry", lambda: store.get("value"))
    monkeypatch.setattr(autostart, "_write_registry", lambda cmd: store.__setitem__("value", cmd))
    monkeypatch.setattr(autostart, "_delete_registry", lambda: store.pop("value", None))
    monkeypatch.setattr(autostart, "is_test_instance", lambda: False)
    return store


def test_launch_command_uses_pythonw_and_launcher():
    command = autostart.launch_command()
    assert command.endswith('Willow.pyw" --autostart')
    assert "pythonw.exe" in command.lower()
    assert autostart.LAUNCHER.exists()


def test_apply_writes_and_removes(registry):
    assert autostart.apply("delayed")
    assert registry["value"] == autostart.launch_command()
    assert not autostart.apply("immediate")  # même commande : rien à changer
    assert autostart.apply("never")
    assert "value" not in registry
    assert not autostart.apply("never")


def test_apply_fixes_an_outdated_path(registry):
    registry["value"] = '"C:\\Ancien\\pythonw.exe" "C:\\Ancien\\Willow.pyw" --autostart'
    assert autostart.apply("delayed")
    assert registry["value"] == autostart.launch_command()


def test_test_instance_never_touches_registry(monkeypatch):
    monkeypatch.setenv(ENV_OVERRIDE, "C:\\scratch")
    # _write_registry est interdit par conftest : un appel ferait échouer le test.
    assert autostart.apply("delayed") is False
    assert autostart.apply("never") is False


@pytest.mark.parametrize(
    "argv, mode, delay, expected",
    [
        (["willow"], "delayed", 30, 0),  # lancé à la main : tout de suite
        (["willow"], "never", 30, 0),
        (["willow", "--autostart"], "delayed", 30, 30),
        (["willow", "--autostart"], "delayed", 0, 0),
        (["willow", "--autostart"], "immediate", 30, 0),
        (["willow", "--autostart"], "never", 30, None),  # entrée périmée : ne pas démarrer
    ],
)
def test_startup_delay(argv, mode, delay, expected):
    assert autostart.startup_delay(argv, mode, delay) == expected


def test_autostart_with_never_exits_before_anything(monkeypatch):
    Settings.load(settings_path()).set("general.autostart", "never")
    started = []
    monkeypatch.setattr("willow.app.QApplication", lambda *a: started.append(a))
    assert WillowApp(["willow", "--autostart"]).run() == 0
    assert started == []


def test_autostart_waits_the_delay(monkeypatch):
    settings = Settings.load(settings_path())
    settings.set("general.autostart_delay", 45)
    slept = []

    class Stop(Exception):
        pass

    def fake_sleep(seconds):
        slept.append(seconds)
        raise Stop  # on s'arrête là : le reste est testé ailleurs

    monkeypatch.setattr("willow.app.time.sleep", fake_sleep)
    with pytest.raises(Stop):
        WillowApp(["willow", "--autostart"]).run()
    assert slept == [45]


def test_panel_autostart_cards(qapp):
    from willow.core.i18n import Translator
    from willow.ui.panel.window import SettingsWindow

    settings = Settings.load(settings_path())
    window = SettingsWindow(settings, Translator("fr"), lambda: None)
    try:
        assert window.delay_card.isEnabled()
        window.autostart_card.combo.setCurrentIndex(2)  # Jamais
        assert settings.get("general.autostart") == "never"
        assert not window.delay_card.isEnabled()
        window.delay_card.combo.setCurrentIndex(0)
        assert settings.get("general.autostart_delay") == 10
    finally:
        window.close()
        window.deleteLater()


def test_app_applies_setting_changes(qapp, monkeypatch, registry):
    import uuid

    settings = Settings.load(settings_path())
    settings.set("general.hotkey", "ctrl+alt+shift+f21")
    app = WillowApp([])
    app.qt_app = qapp
    app.settings = settings
    app.setup(f"WillowTest-{uuid.uuid4().hex[:8]}")
    try:
        assert registry["value"] == autostart.launch_command()  # défaut : différé
        settings.set("general.autostart", "never")
        assert "value" not in registry
    finally:
        app.shutdown()
