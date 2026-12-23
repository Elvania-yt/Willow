"""V3 étape 2 : installation et désinstallation (dossiers temporaires, faux système)."""

import json
import struct
import subprocess
import sys
import uuid
from pathlib import Path

import pytest
from PySide6.QtWidgets import QDialog

from tests.conftest import process_events_until
from willow.core import autostart, install
from willow.core.activation import QUIT, ActivationServer
from willow.core.i18n import Translator
from willow.core.install import InstallError, Layout, System
from willow.ui import installer
from willow.ui.icons import ico_bytes

PROJECT_ROOT = Path(__file__).resolve().parent.parent


class FakeSystem(System):
    """Vraies jonctions (dans un dossier temporaire), le reste noté."""

    def __init__(self):
        self.shortcuts, self.entries, self.launched, self.deleted_later = [], [], [], []
        self.entry_deleted = False

    def create_shortcut(self, path, target, arguments, workdir, icon, description):
        path.write_text("lnk")
        self.shortcuts.append((path, target, arguments, workdir, icon, description))

    def write_uninstall_entry(self, values):
        self.entries.append(values)

    def delete_uninstall_entry(self):
        self.entry_deleted = True

    def launch(self, args, cwd):
        self.launched.append((args, cwd))

    def delete_later(self, folder):
        self.deleted_later.append(folder)


def make_bundle(folder: Path, version: str) -> Path:
    bundle = folder / f"bundle-{version}"
    (bundle / "python").mkdir(parents=True)
    (bundle / "python" / "pythonw.exe").write_text(f"pythonw {version}")
    (bundle / "app" / "willow").mkdir(parents=True)
    (bundle / "app" / "willow" / "__init__.py").write_text(f'__version__ = "{version}"')
    (bundle / "willow.json").write_text(json.dumps({"name": "Willow", "version": version}))
    return bundle


@pytest.fixture
def layout(tmp_path):
    (tmp_path / "Desktop").mkdir()
    return Layout(tmp_path / "Programs" / "Willow", tmp_path / "StartMenu" / "Programs",
                  tmp_path / "Desktop")


@pytest.fixture
def system():
    return FakeSystem()


def do_install(tmp_path, layout, system, version, desktop=False):
    download = tmp_path / "downloads" / uuid.uuid4().hex[:8]  # un téléchargement à chaque fois
    return install.install(make_bundle(download, version), layout, system, b"ICO", "Assistant",
                           desktop_shortcut=desktop)


# --- Installation ---------------------------------------------------------------------


def test_install_copies_and_registers(tmp_path, layout, system):
    target = do_install(tmp_path, layout, system, "3.0.0")
    assert target == layout.versions / "3.0.0"
    assert layout.pythonw.read_text() == "pythonw 3.0.0"  # par la jonction current
    assert layout.installed_version() == "3.0.0"
    assert layout.icon.read_bytes() == b"ICO"
    (path, exe, args, workdir, icon, description), = system.shortcuts
    assert path == layout.start_menu / "Willow.lnk" and exe == layout.pythonw
    assert args == "-m willow" and workdir == layout.current and icon == layout.icon
    entry, = system.entries
    assert entry["DisplayName"] == "Willow" and entry["DisplayVersion"] == "3.0.0"
    assert entry["UninstallString"] == f'"{layout.pythonw}" -m willow --uninstall'
    assert entry["NoModify"] == 1 and isinstance(entry["EstimatedSize"], int)
    assert not list(layout.versions.glob("*.partial"))


def test_update_keeps_previous_version_only(tmp_path, layout, system):
    import os
    import time

    for i, version in enumerate(("3.0.0", "3.0.1", "3.1.0")):
        do_install(tmp_path, layout, system, version)
        os.utime(layout.versions / version, (time.time() + i, time.time() + i))
    assert sorted(p.name for p in layout.versions.iterdir()) == ["3.0.1", "3.1.0"]
    assert layout.installed_version() == "3.1.0"


def test_reinstall_same_version(tmp_path, layout, system):
    do_install(tmp_path, layout, system, "3.0.0")
    (layout.versions / "3.0.0" / "stale.txt").write_text("old")
    do_install(tmp_path, layout, system, "3.0.0")
    assert layout.installed_version() == "3.0.0"
    assert not (layout.current / "stale.txt").exists()


def test_switch_back(tmp_path, layout, system):
    do_install(tmp_path, layout, system, "3.0.0")
    do_install(tmp_path, layout, system, "3.0.1")
    install.switch_to(layout.versions / "3.0.0", layout, system)
    assert layout.installed_version() == "3.0.0"
    assert (layout.versions / "3.0.1").is_dir()  # la jonction seule a changé


def test_broken_bundle_is_refused(tmp_path, layout, system):
    bundle = make_bundle(tmp_path, "3.0.0")
    (bundle / "willow.json").write_text("{pas du json")
    with pytest.raises(InstallError, match="install.error.bundle"):
        install.install(bundle, layout, system, b"", "")
    assert not layout.root.exists() or not layout.is_installed()


def test_layout_contains(tmp_path, layout, system):
    target = do_install(tmp_path, layout, system, "3.0.0")
    assert layout.contains(target / "app")
    assert layout.contains(layout.current / "app")  # par la jonction
    assert not layout.contains(tmp_path / "ailleurs")


def test_default_layout_is_not_in_user_folders():
    layout = Layout.default()
    assert layout.root.parts[-2:] == ("Programs", "Willow")
    assert "Local" in layout.root.parts
    assert layout.start_menu.parts[-3:] == ("Windows", "Start Menu", "Programs")


def test_running_from_project_is_not_a_bundle():
    assert install.bundle_dir() is None


def test_bundle_is_recognized_from_its_own_code(tmp_path):
    bundle = make_bundle(tmp_path, "3.0.0")
    module = bundle / "app" / "willow" / "core" / "install.py"
    module.parent.mkdir(parents=True)
    module.write_text("")
    assert install.bundle_dir(str(module)) == bundle.resolve()
    assert install.bundle_dir(str(tmp_path / "x" / "app" / "willow" / "core" / "install.py")) is None


def test_autostart_uses_stable_path_when_installed(tmp_path, layout, system, monkeypatch):
    target = do_install(tmp_path, layout, system, "3.0.0")
    monkeypatch.setattr(install, "bundle_dir", lambda: target)
    monkeypatch.setattr(Layout, "default", classmethod(lambda cls: layout))
    assert autostart.launch_command() == f'"{layout.pythonw}" -m willow --autostart'
    loose = make_bundle(tmp_path / "dl", "3.0.0")
    monkeypatch.setattr(install, "bundle_dir", lambda: loose)
    assert autostart.launch_command() == (
        f'"{loose / "python" / "pythonw.exe"}" -m willow --autostart')


def test_install_never_logs_paths(tmp_path, layout, system, caplog):
    import logging

    with caplog.at_level(logging.DEBUG):
        do_install(tmp_path, layout, system, "3.0.0")
    assert str(tmp_path) not in caplog.text and "Programs" not in caplog.text


# --- Désinstallation -----------------------------------------------------------------


def test_uninstall(tmp_path, layout, system):
    do_install(tmp_path, layout, system, "3.0.0")
    removed = []
    install.uninstall(layout, system, lambda: removed.append(True))
    assert removed == [True]
    assert not layout.shortcut.exists()
    assert system.entry_deleted
    assert system.deleted_later == [layout.root]
    assert (layout.versions / "3.0.0").is_dir()  # effacé après la fin du programme


def test_delete_later_command_is_read_correctly_by_cmd(tmp_path):
    # 3.0.0 : la ligne passée en liste avait des \" que cmd ne comprend pas : rien n'était effacé.
    folder = Path(r"C:\Users\Jo Doe\AppData\Local\Programs\Willow")
    line = install.delete_later_command(folder)
    assert line.startswith('cmd.exe /d /s /c "') and line.endswith('"')
    script = line[len('cmd.exe /d /s /c "'):-1]  # /s : cmd retire le premier et le dernier "
    assert "\\\"" not in line
    assert script.count(f'rmdir /s /q "{folder}"') == 2
    assert script.startswith("ping -n 4 127.0.0.1 > nul & rmdir")
    assert f'if exist "{folder}" (' in script


# --- Raccourci sur le bureau (case décochée par défaut) ------------------------------


def test_no_desktop_shortcut_unless_asked(tmp_path, layout, system):
    do_install(tmp_path, layout, system, "3.0.0")
    assert list(layout.desktop.iterdir()) == [] and not layout.desktop_marker.exists()
    assert [s[0] for s in system.shortcuts] == [layout.shortcut]


def test_desktop_shortcut_created_then_removed_by_uninstall(tmp_path, layout, system):
    mine = layout.desktop / "Mes notes.lnk"
    mine.write_text("à l'utilisateur")
    do_install(tmp_path, layout, system, "3.0.0", desktop=True)
    link = layout.desktop / "Willow.lnk"
    path, exe, args, workdir, *_ = system.shortcuts[-1]
    assert path == link and exe == layout.pythonw and args == "-m willow"  # suit les mises à jour
    install.uninstall(layout, system, lambda: None)
    assert not link.exists() and mine.exists()  # seulement le raccourci de Willow


def test_desktop_shortcut_removed_by_user_or_missing_desktop(tmp_path, layout, system, caplog):
    do_install(tmp_path, layout, system, "3.0.0", desktop=True)
    (layout.desktop / "Willow.lnk").unlink()  # déjà supprimé à la main
    install.uninstall(layout, system, lambda: None)  # aucune erreur
    no_desktop = Layout(tmp_path / "P2", tmp_path / "S2", None)
    do_install(tmp_path, no_desktop, system, "3.0.0", desktop=True)  # installe quand même
    assert no_desktop.is_installed() and not no_desktop.desktop_marker.exists()
    assert str(tmp_path) not in caplog.text


def test_default_desktop_is_the_real_one():
    desktop = install.user_desktop()
    assert desktop is not None and desktop.is_dir()


def test_real_system_actions_are_forbidden_in_tests(tmp_path):
    with pytest.raises(AssertionError):
        System().delete_later(tmp_path)


# --- Fermer le Willow ouvert ---------------------------------------------------------


def test_quit_message_closes_running_instance(qapp):
    name = f"WillowTest-{uuid.uuid4().hex[:8]}"
    server = ActivationServer(name)
    received = []
    server.quit_requested.connect(lambda: received.append("quit"))
    server.activated.connect(lambda: received.append("activate"))
    code = ("import sys\nfrom PySide6.QtCore import QCoreApplication\n"
            "from willow.core.activation import QUIT, notify_running_instance\n"
            "app = QCoreApplication([])\n"
            f"sys.exit(0 if notify_running_instance({name!r}, message=QUIT) else 3)\n")
    client = subprocess.Popen([sys.executable, "-c", code], cwd=PROJECT_ROOT)
    try:
        assert process_events_until(qapp, lambda: received, timeout_ms=10000)
        assert client.wait(10) == 0
        assert received == ["quit"]
    finally:
        if client.poll() is None:
            client.kill()
        server.close()


def test_nothing_to_close():
    assert not installer.willow_is_running()
    assert installer.close_running_willow(timeout=0.5)


# --- Fenêtres ---------------------------------------------------------------------------


def test_install_window(qapp, tmp_path, layout, system):
    window = installer.InstallWindow(Translator("fr"), make_bundle(tmp_path, "3.0.0"), layout,
                                     system, close_running=lambda: True)
    # Rien ne démarre avant le clic : la case du bureau reste cochable (3.0.0 : grisée).
    assert not window.install_button.isHidden() and window.desktop_box.isEnabled()
    assert "Clique sur Installer" in window.text.text() and not layout.root.exists()
    window.install_button.click()
    assert window.install_button.isHidden()
    assert process_events_until(qapp, lambda: window.version or window.error, timeout_ms=10000)
    assert window.version == "3.0.0" and not window.error
    assert "3.0.0 est installé" in window.text.text()
    assert system.launched == [([str(layout.pythonw), "-m", "willow"], layout.current)]
    window.deleteLater()


def test_install_window_desktop_box(qapp, tmp_path, layout, system):
    window = installer.InstallWindow(Translator("fr"), make_bundle(tmp_path, "3.0.0"), layout,
                                     system, launch=False, close_running=lambda: True)
    assert not window.desktop_box.isHidden() and not window.desktop_box.isChecked()
    assert window.desktop_box.text() == "Créer un raccourci sur le bureau"
    window.desktop_box.click()  # un vrai clic, comme le propriétaire
    assert window.desktop_box.isChecked()
    window.install_button.click()
    assert process_events_until(qapp, lambda: window.version, timeout_ms=10000)
    assert (layout.desktop / "Willow.lnk").exists() and window.desktop_box.isHidden()
    update = installer.InstallWindow(Translator("fr"), make_bundle(tmp_path / "u", "3.0.1"),
                                     layout, system, launch=False, close_running=lambda: True,
                                     update=True)
    assert update.desktop_box.isHidden()  # une mise à jour ne pose pas la question
    assert update.install_button.isHidden()  # et démarre seule (run appelle start)
    window.deleteLater()
    update.deleteLater()


def test_install_window_waits_for_willow_to_close(qapp, tmp_path, layout, system):
    answers = [False, True]
    window = installer.InstallWindow(Translator("fr"), make_bundle(tmp_path, "3.0.0"), layout,
                                     system, launch=False, close_running=lambda: answers.pop(0))
    window.start()
    assert "Quitte-le" in window.text.text() and not window.retry_button.isHidden()
    window.retry_button.click()
    assert process_events_until(qapp, lambda: window.version, timeout_ms=10000)
    assert system.launched == []  # --no-launch
    window.deleteLater()


def test_install_window_from_project_explains(qapp, layout, system):
    window = installer.InstallWindow(Translator("fr"), None, layout, system)
    window.start()
    assert window.error == "install.error.not_bundle"
    assert not layout.root.exists()
    window.deleteLater()


def test_uninstall_window(qapp, tmp_path, layout, system, monkeypatch):
    do_install(tmp_path, layout, system, "3.0.0")
    wiped = []
    monkeypatch.setattr(installer, "delete_user_data", lambda: wiped.append(True))
    window = installer.UninstallWindow(Translator("fr"), layout, system,
                                       close_running=lambda: True, remove_autostart=lambda: None)
    assert not window.delete_data.isChecked()  # les données sont gardées par défaut
    window.uninstall_button.click()
    assert window.uninstalled and wiped == [] and system.deleted_later == []
    assert "désinstallé" in window.text.text()
    window.clean_up()  # à la fermeture de la fenêtre : ses fichiers seront libérés
    assert system.deleted_later == [layout.root]
    window.close_button.click()  # 3.0.1 : self.done cachait QDialog.done, Fermer plantait
    assert window.result() == QDialog.DialogCode.Accepted
    window.deleteLater()


def test_uninstall_window_can_delete_data(qapp, tmp_path, layout, system, monkeypatch):
    do_install(tmp_path, layout, system, "3.0.0")
    wiped = []
    monkeypatch.setattr(installer, "delete_user_data", lambda: wiped.append(True))
    window = installer.UninstallWindow(Translator("en"), layout, system,
                                       close_running=lambda: True, remove_autostart=lambda: None)
    window.delete_data.setChecked(True)
    window.uninstall_button.click()  # 1er clic : avertissement seulement
    assert wiped == [] and not window.uninstalled and not system.entry_deleted
    assert "440" in window.text.text()
    assert window.uninstall_button.text() == "Erase everything and uninstall"
    window.uninstall_button.click()
    assert wiped == [True] and window.uninstalled
    window.deleteLater()


def test_uninstall_window_unticking_cancels_the_warning(qapp, tmp_path, layout, system,
                                                         monkeypatch):
    do_install(tmp_path, layout, system, "3.0.0")
    wiped = []
    monkeypatch.setattr(installer, "delete_user_data", lambda: wiped.append(True))
    window = installer.UninstallWindow(Translator("fr"), layout, system,
                                       close_running=lambda: True, remove_autostart=lambda: None)
    window.delete_data.setChecked(True)
    window.uninstall_button.click()
    assert "effacés pour de bon" in window.text.text()
    window.delete_data.setChecked(False)  # finalement, on garde
    assert window.uninstall_button.text() == "Désinstaller"
    window.uninstall_button.click()
    assert window.uninstalled and wiped == []
    window.delete_data.setChecked(True)  # après coup : plus d'effet
    window.uninstall_button.click()
    assert wiped == []
    window.deleteLater()


def test_ico_file(qapp):
    data = ico_bytes()
    reserved, kind, count = struct.unpack("<HHH", data[:6])
    assert (reserved, kind, count) == (0, 1, 7)
    for i in range(count):
        width, _, _, _, _, bits, size, offset = struct.unpack("<BBBBHHII", data[6 + 16 * i:22 + 16 * i])
        assert data[offset:offset + 8] == b"\x89PNG\r\n\x1a\n" and bits == 32
    assert data[6] == 16 and data[6 + 16 * 6] == 0  # 0 = 256 pixels


def test_windows_never_hide_qt_methods(qapp, tmp_path, layout, system):
    # Un attribut au nom d'une méthode de QDialog (done, accept…) fait planter Fermer et la croix.
    windows = [
        installer.UninstallWindow(Translator("fr"), layout, system, close_running=lambda: True,
                                  remove_autostart=lambda: None),
        installer.InstallWindow(Translator("fr"), make_bundle(tmp_path, "3.0.0"), layout, system,
                                launch=False, close_running=lambda: True),
    ]
    for window in windows:
        hidden = [name for name, value in vars(window).items()
                  if callable(getattr(QDialog, name, None)) and not callable(value)]
        assert hidden == [], hidden
        window.show()
        window.reject()  # la croix
        assert window.result() == QDialog.DialogCode.Rejected and not window.isVisible()
        window.deleteLater()


def test_uninstall_cleans_up_even_if_the_window_crashes(qapp, layout, system, monkeypatch):
    # run() efface le dossier dans un finally : un plantage de la fenêtre n'y change rien.
    from willow.ui import installer as module

    source = Path(module.__file__).read_text(encoding="utf-8")
    body = source[source.index('if "--uninstall" in argv:'):]
    assert body.index("finally:") < body.index("window.clean_up()") < body.index("return 0")
