"""V3 étape 4 : mises à jour (sans réseau : GitHub et téléchargements simulés)."""

import hashlib
import io
import json
import sys
import zipfile
from pathlib import Path

import pytest

from tests.conftest import process_events_until
from tests.test_install import FakeSystem, do_install, make_bundle
from willow.core import updates
from willow.core.i18n import Translator
from willow.core.install import Layout
from willow.core.paths import settings_path
from willow.core.settings import Settings
from willow.core.updates import UpdateCancelled, UpdateError, UpdateInfo
from willow.ui import installer
from willow.ui import updater as service
from willow.ui.panel.update_card import UpdateCard

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import release  # noqa: E402

REPO = "pseudo/Willow"


def release_json(version="3.1.0", **extra):
    zip_name = f"Willow-{version}-win64.zip"
    base = f"https://github.com/{REPO}/releases/download/v{version}/"
    data = {"tag_name": f"v{version}", "draft": False, "prerelease": False, "body": "Nouveautés",
            "assets": [{"name": zip_name, "browser_download_url": base + zip_name, "size": 1234},
                       {"name": zip_name + ".sha256", "browser_download_url": base + zip_name + ".sha256"},
                       {"name": "install.ps1", "browser_download_url": base + "install.ps1"}]}
    data.update(extra)
    return data


def info(version="3.1.0", size=0):
    base = f"https://github.com/{REPO}/releases/download/v{version}/Willow-{version}-win64.zip"
    return UpdateInfo(version, base, base + ".sha256", size)


@pytest.fixture
def layout(tmp_path):
    return Layout(tmp_path / "Programs" / "Willow", tmp_path / "StartMenu")


# --- Versions et réponse de GitHub ----------------------------------------------------


@pytest.mark.parametrize("candidate, current, newer", [
    ("3.1.0", "3.0.0", True), ("v3.0.1", "3.0.0", True), ("3.0.0", "3.0.0", False),
    ("2.9.9", "3.0.0", False), ("3.10.0", "3.9.0", True), ("3.1", "3.0.5", True),
    ("3.0", "3.0.0", False), ("pas une version", "3.0.0", False),
])
def test_is_newer(candidate, current, newer):
    assert updates.is_newer(candidate, current) is newer


def test_parse_release():
    found = updates.parse_release(release_json())
    assert found.version == "3.1.0" and found.size == 1234 and found.notes == "Nouveautés"
    assert found.zip_url.endswith("/v3.1.0/Willow-3.1.0-win64.zip")
    assert found.sha_url.endswith(".zip.sha256")


@pytest.mark.parametrize("change", [
    {"draft": True}, {"prerelease": True}, {"tag_name": "nightly"}, {"assets": []},
    {"assets": [{"name": "Willow-3.1.0-win64.zip", "browser_download_url": "https://evil.example/x.zip"},
                {"name": "Willow-3.1.0-win64.zip.sha256", "browser_download_url": "https://evil.example/x"}]},
])
def test_unusable_release_is_ignored(change):
    assert updates.parse_release(release_json(**change)) is None


def test_check():
    asked = []

    def fetch(url):
        asked.append(url)
        return json.dumps(release_json("3.1.0"))

    assert updates.check(REPO, "3.0.0", fetch).version == "3.1.0"
    assert asked == [f"https://api.github.com/repos/{REPO}/releases/latest"]
    assert updates.check(REPO, "3.1.0", fetch) is None
    assert updates.check("", "3.0.0", fetch) is None and len(asked) == 2  # sans dépôt : rien


def test_check_failure():
    def broken(url):
        raise OSError("hors ligne")

    with pytest.raises(UpdateError, match="updates.error.check"):
        updates.check(REPO, "3.0.0", broken)
    with pytest.raises(UpdateError):
        updates.check(REPO, "3.0.0", lambda url: "<html>pas du json")


def test_tests_never_reach_github():
    with pytest.raises(AssertionError):
        updates.fetch_text("https://api.github.com/")


# --- Téléchargement ---------------------------------------------------------------------


class FakeResponse(io.BytesIO):
    def __init__(self, data):
        super().__init__(data)
        self.headers = {"Content-Length": str(len(data))}

    def __exit__(self, *exc):
        self.close()


def fake_net(payload: bytes, digest: str | None = None):
    digest = digest or hashlib.sha256(payload).hexdigest()
    fetch = lambda url: f"{digest}  Willow-3.1.0-win64.zip\n"  # noqa: E731
    opener = lambda url: FakeResponse(payload)  # noqa: E731
    return fetch, opener


def test_download_checks_the_hash(tmp_path):
    payload = b"zip" * 100_000
    fetch, opener = fake_net(payload)
    seen = []
    path = updates.download(info(), tmp_path, lambda d, t: seen.append((d, t)), lambda: False,
                            fetch, opener)
    assert path.read_bytes() == payload and path.name == "Willow-3.1.0-win64.zip"
    assert seen[-1] == (len(payload), len(payload))
    assert not list(tmp_path.glob("*.part"))


def test_corrupt_download_is_deleted(tmp_path):
    fetch, opener = fake_net(b"modifie", digest="0" * 64)
    with pytest.raises(UpdateError, match="updates.error.corrupt"):
        updates.download(info(), tmp_path, lambda d, t: None, lambda: False, fetch, opener)
    assert list(tmp_path.iterdir()) == []


def test_bad_hash_file_is_refused(tmp_path):
    _, opener = fake_net(b"x")
    with pytest.raises(UpdateError, match="updates.error.download"):
        updates.download(info(), tmp_path, lambda d, t: None, lambda: False,
                         lambda url: "<html>404</html>", opener)


def test_cancelled_download(tmp_path):
    fetch, opener = fake_net(b"x" * 300_000)
    with pytest.raises(UpdateCancelled):
        updates.download(info(), tmp_path, lambda d, t: None, lambda: True, fetch, opener)
    assert list(tmp_path.iterdir()) == []


def test_network_error_during_download(tmp_path):
    fetch, _ = fake_net(b"x")

    def opener(url):
        raise OSError("coupure")

    with pytest.raises(UpdateError, match="updates.error.download"):
        updates.download(info(), tmp_path, lambda d, t: None, lambda: False, fetch, opener)


# --- Décompression ------------------------------------------------------------------------


def release_zip(tmp_path, version="3.1.0") -> Path:
    bundle = make_bundle(tmp_path / "src", version)
    bundle = bundle.rename(bundle.parent / f"Willow-{version}")
    zip_path = tmp_path / "dl" / f"Willow-{version}-win64.zip"
    release.make_zip(bundle, zip_path)
    return zip_path


def test_unpack_next_to_current(tmp_path, layout):
    do_install(tmp_path, layout, FakeSystem(), "3.0.0")
    zip_path = release_zip(tmp_path)
    target = updates.unpack(zip_path, layout, "3.1.0")
    assert target == layout.versions / "3.1.0"
    assert (target / "python" / "pythonw.exe").read_text() == "pythonw 3.1.0"
    assert (target / "Installer Willow.cmd").exists()
    assert layout.installed_version() == "3.0.0"  # la bascule est faite par la nouvelle version
    assert not zip_path.exists() and not (layout.versions / "3.1.0.partial").exists()


def test_unpack_refuses_a_wrong_version(tmp_path, layout):
    zip_path = release_zip(tmp_path, "3.1.0")
    with pytest.raises(UpdateError, match="updates.error.corrupt"):
        updates.unpack(zip_path, layout, "3.2.0")
    assert not (layout.versions / "3.2.0").exists()


@pytest.mark.parametrize("name", [
    "../../outside.txt",
    "{outside}",  # chemin complet, avec le lecteur (« C:/… »)
    "{outside_without_drive}",  # depuis la racine du lecteur (« //… »)
    "notes.txt:cache",  # flux caché d'un fichier (NTFS)
])
def test_unpack_refuses_paths_outside(tmp_path, layout, monkeypatch, name):
    outside = tmp_path / "outside.txt"
    full = outside.as_posix()
    name = name.format(outside=full, outside_without_drive=full.partition(":")[2])
    zip_path = tmp_path / "evil.zip"
    with zipfile.ZipFile(zip_path, "w") as archive:
        archive.writestr("Willow-3.1.0/ok.txt", "x")
        archive.writestr("Willow-3.1.0/" + name, "x")
    written = []
    monkeypatch.setattr(updates.shutil, "copyfileobj", lambda *a: written.append(a))
    with pytest.raises(UpdateError, match="updates.error.corrupt"):
        updates.unpack(zip_path, layout, "3.1.0")
    assert not outside.exists()
    assert written == []  # refusé avant d'écrire le premier fichier
    assert not (layout.versions / "3.1.0.partial").exists() and not zip_path.exists()


def test_unpack_refuses_the_running_version(tmp_path, layout):
    do_install(tmp_path, layout, FakeSystem(), "3.1.0")
    with pytest.raises(UpdateError, match="updates.error.same"):
        updates.unpack(release_zip(tmp_path, "3.1.0"), layout, "3.1.0")
    assert layout.installed_version() == "3.1.0"


# --- Service ---------------------------------------------------------------------------------


@pytest.fixture
def settings():
    return Settings.load(settings_path())


class LaunchingSystem(FakeSystem):
    pass


def make_service(tmp_path, layout, settings, *, repo=REPO, latest="3.1.0", fail=False,
                 bundle=None, now=1_000_000.0, download=None, unpack=None):
    system = LaunchingSystem()
    if bundle is None:
        bundle = do_install(tmp_path, layout, system, "3.0.0")
    calls = []

    def check(repo_name, current):
        calls.append(current)
        if fail:
            raise UpdateError("updates.error.check")
        return info(latest) if updates.is_newer(latest, current) else None

    svc = service.UpdateService(settings, repo=repo, current="3.0.0", layout=layout,
                                system=system, bundle=bundle, check=check,
                                download=download or (lambda i, folder, progress, cancelled: folder / "x.zip"),
                                unpack=unpack or (lambda z, lay, v: lay.versions / v),
                                clock=lambda: now)
    svc.calls, svc.system_ = calls, system
    return svc


def wait_state(qapp, svc, *states):
    assert process_events_until(qapp, lambda: svc.state in states, timeout_ms=5000), svc.state


def test_dev_version_never_checks(qapp, tmp_path, layout, settings):
    svc = make_service(tmp_path, layout, settings, bundle=Path("C:/Projets/Willow"))
    assert svc.state == service.DEV
    assert not svc.auto_check() and not svc.check_now() and svc.calls == []


def test_no_repo_never_checks(qapp, tmp_path, layout, settings):
    svc = make_service(tmp_path, layout, settings, repo="")
    assert svc.state == service.NO_REPO and not svc.check_now()


def test_auto_check_once_a_day(qapp, tmp_path, layout, settings):
    found = []
    svc = make_service(tmp_path, layout, settings)
    svc.found.connect(found.append)
    assert svc.auto_check()
    wait_state(qapp, svc, service.AVAILABLE)
    assert found == ["3.1.0"] and settings.get("updates.last_check") == 1_000_000
    svc2 = make_service(tmp_path / "b", layout, settings, now=1_000_000.0 + 3600)
    assert not svc2.auto_check()  # déjà vérifié il y a une heure
    svc3 = make_service(tmp_path / "c", layout, settings, now=1_000_000.0 + 25 * 3600)
    assert svc3.auto_check()


def test_auto_check_can_be_turned_off(qapp, tmp_path, layout, settings):
    settings.set("updates.check", False)
    svc = make_service(tmp_path, layout, settings)
    assert not svc.auto_check() and svc.calls == []
    assert svc.check_now()  # le bouton marche toujours
    wait_state(qapp, svc, service.AVAILABLE)


def test_failed_checks(qapp, tmp_path, layout, settings):
    svc = make_service(tmp_path, layout, settings, fail=True)
    svc.auto_check()
    wait_state(qapp, svc, service.IDLE)  # automatique : silencieux
    svc.check_now()
    wait_state(qapp, svc, service.ERROR)
    assert svc.error_key == "updates.error.check"


def test_up_to_date(qapp, tmp_path, layout, settings):
    svc = make_service(tmp_path, layout, settings, latest="3.0.0")
    svc.check_now()
    wait_state(qapp, svc, service.UP_TO_DATE)


def test_install_launches_the_new_version(qapp, tmp_path, layout, settings):
    svc = make_service(tmp_path, layout, settings)
    assert not svc.install()  # rien de trouvé : rien à installer
    svc.check_now()
    wait_state(qapp, svc, service.AVAILABLE)
    assert svc.install()
    wait_state(qapp, svc, service.INSTALLING)
    new = layout.versions / "3.1.0"
    assert svc.system_.launched == [([str(new / "python" / "pythonw.exe"), "-m", "willow",
                                      "--install", "--update"], new)]


def test_install_failure(qapp, tmp_path, layout, settings):
    def bad_download(i, folder, progress, cancelled):
        raise UpdateError("updates.error.corrupt")

    svc = make_service(tmp_path, layout, settings, download=bad_download)
    svc.check_now()
    wait_state(qapp, svc, service.AVAILABLE)
    svc.install()
    wait_state(qapp, svc, service.ERROR)
    assert svc.error_key == "updates.error.corrupt" and svc.system_.launched == []


# --- La nouvelle version termine l'installation, ou revient en arrière ---------------------


class Process:
    def __init__(self, code):
        self.code = code

    def poll(self):
        return self.code


class CrashingSystem(FakeSystem):
    """La première version lancée plante tout de suite ; les suivantes tiennent."""

    def launch(self, args, cwd):
        super().launch(args, cwd)
        return Process(1 if len(self.launched) == 1 else None)


def test_update_window_switches_and_launches(qapp, tmp_path, layout):
    system = FakeSystem()
    do_install(tmp_path, layout, system, "3.0.0")
    new = updates.unpack(release_zip(tmp_path), layout, "3.1.0")
    system.launch = lambda args, cwd: system.launched.append((args, cwd)) or Process(None)
    window = installer.InstallWindow(Translator("fr"), new, layout, system,
                                     close_running=lambda: True, update=True, health_wait=0.3)
    window.start()
    assert process_events_until(qapp, lambda: window.version, timeout_ms=10000)
    assert window.version == "3.1.0" and not window.error
    assert layout.installed_version() == "3.1.0"
    assert "à jour" in window.text.text()
    assert system.entries[-1]["DisplayVersion"] == "3.1.0"
    assert (layout.versions / "3.0.0").is_dir()  # gardée pour un retour arrière


def test_update_that_crashes_goes_back(qapp, tmp_path, layout):
    system = CrashingSystem()
    do_install(tmp_path, layout, system, "3.0.0")
    new = updates.unpack(release_zip(tmp_path), layout, "3.1.0")
    window = installer.InstallWindow(Translator("fr"), new, layout, system,
                                     close_running=lambda: True, update=True, health_wait=0.3)
    window.start()
    assert process_events_until(qapp, lambda: window.error, timeout_ms=10000)
    assert window.error == "updates.rolled_back"
    assert layout.installed_version() == "3.0.0"
    assert system.entries[-1]["DisplayVersion"] == "3.0.0"
    assert len(system.launched) == 2  # la nouvelle (plantée), puis l'ancienne
    assert "revenu à la version 3.0.0" in window.text.text()


# --- Carte du panneau ---------------------------------------------------------------------------


def test_update_card(qapp, tmp_path, layout, settings):
    svc = make_service(tmp_path, layout, settings)
    card = UpdateCard(Translator("fr"), svc)
    assert card.contentLabel.text() == "Tu as la version 3.0.0."
    card.button.click()  # « Rechercher »
    wait_state(qapp, svc, service.AVAILABLE)
    assert card.contentLabel.text() == "La version 3.1.0 est disponible."
    assert card.button.text() == "Installer"
    svc._set(service.DOWNLOADING)
    svc.progress.emit(50, 200)
    assert card.contentLabel.text() == "Téléchargement… 25 %" and not card.button.isEnabled()


def test_update_card_without_service(qapp):
    card = UpdateCard(Translator("fr"))
    assert "version installée" in card.contentLabel.text() and not card.button.isEnabled()


def test_settings_window_has_update_section(qapp, settings):
    from willow.ui.panel.window import SettingsWindow

    window = SettingsWindow(settings, Translator("fr"), lambda: None)
    try:
        assert window.update_card.state == service.DEV
        window.update_auto_card.switch.setChecked(False)
        assert settings.get("updates.check") is False
    finally:
        window.deleteLater()
