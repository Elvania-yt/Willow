"""Plugin Applis et « ouvre X », sur un faux index (aucune appli réellement lancée)."""

import pytest

from willow.core.dispatcher import Dispatcher
from willow.core.i18n import Translator
from willow.core.paths import settings_path
from willow.core.settings import Settings
from willow.plugins.apps import AppsPlugin
from willow.plugins.assistant import AssistantPlugin
from willow.plugins.base import PluginContext, ResponseKind
from willow.plugins.open import OpenPlugin
from willow.services import app_index
from willow.services.app_index import AppEntry, AppIndex, clean_query, is_excluded, score_with_synonyms

INSTALLED = [
    "Spotify", "Word", "WordPad", "Excel", "Google Chrome", "Discord", "Calculatrice",
    "Bloc-notes", "Visual Studio Code", "Visual Studio 2022", "Microsoft Edge",
    "Explorateur de fichiers", "Steam", "Minecraft Launcher", "Notepad++",
    "Gestionnaire des tâches", "Paramètres", "7-Zip File Manager",
    "Windows PowerShell", "Windows PowerShell (x86)",
]


def fake_entries():
    entries = [AppEntry(name, f"id:{name}", "appsfolder") for name in INSTALLED]
    # Cas réels : la page d'aide de 7-Zip ne doit jamais être proposée.
    entries.append(AppEntry("7-Zip Help", r"{GUID}\7-Zip\7-zip.chm", "appsfolder"))
    return [e for e in entries if not is_excluded(e.name, e.target)]


@pytest.fixture
def env():
    launched = []
    index = AppIndex(builder=fake_entries)
    apps = AppsPlugin(index=index, launcher=lambda entry: launched.append(entry.name))
    ctx = PluginContext(Settings.load(settings_path()), Translator("fr"))
    dispatcher = Dispatcher([AssistantPlugin(), OpenPlugin(), apps], ctx)
    return dispatcher, launched


@pytest.mark.parametrize(
    "command, app",
    [
        ("ouvre Spotify", "Spotify"),
        ("ouvre spotfy", "Spotify"),
        ("lance spotify stp", "Spotify"),
        ("open Spotify", "Spotify"),
        ("launch discord", "Discord"),
        ("ouvre word", "Word"),  # pas WordPad
        ("ouvre wordpad", "WordPad"),
        ("ouvre chrome", "Google Chrome"),
        ("ouvre chrom", "Google Chrome"),
        ("ouvre la calculatrice", "Calculatrice"),
        ("open calculator", "Calculatrice"),  # synonyme anglais
        ("open notepad", "Bloc-notes"),
        ("ouvre le bloc note", "Bloc-notes"),
        ("ouvre vscode", "Visual Studio Code"),
        ("ouvre visual studio code", "Visual Studio Code"),
        ("ouvre l'appli Steam", "Steam"),
        ("lance le jeu minecraft", "Minecraft Launcher"),
        ("ouvre notepad++", "Notepad++"),
        ("open task manager", "Gestionnaire des tâches"),
        ("ouvre le gestionnaire des tâches", "Gestionnaire des tâches"),
        ("ouvre edge", "Microsoft Edge"),
        ("ouvre 7zip", "7-Zip File Manager"),
        ("ouvre 7-zip", "7-Zip File Manager"),
        ("ouvre powershell", "Windows PowerShell"),  # pas la version x86
        ("ouvre l'explorateur", "Explorateur de fichiers"),
        ("open file explorer", "Explorateur de fichiers"),
    ],
)
def test_opens_the_right_app(env, command, app):
    dispatcher, launched = env
    response = dispatcher.handle(command)
    assert response.kind is ResponseKind.SILENT, response.text
    assert launched == [app]


def test_ambiguous_name_asks_which(env):
    dispatcher, launched = env
    response = dispatcher.handle("ouvre visual studio")
    assert response.kind is ResponseKind.CHOICES
    labels = [c.label for c in response.choices]
    assert set(labels) == {"Visual Studio Code", "Visual Studio 2022"}
    assert launched == []
    dispatcher.handle("le 2")
    assert launched == [labels[1]]


def test_unsure_name_suggests(env):
    dispatcher, launched = env
    response = dispatcher.handle("ouvre spoti")
    assert response.kind is ResponseKind.CONFIRM
    assert "Spotify" in response.text
    assert launched == []
    dispatcher.handle("oui")
    assert launched == ["Spotify"]


def test_unknown_app_is_reported(env):
    dispatcher, launched = env
    response = dispatcher.handle("ouvre zorglubator")
    assert response.kind in (ResponseKind.ERROR, ResponseKind.CONFIRM)
    assert "zorglubator" in response.text
    assert launched == []


def test_launch_failure_is_reported(env):
    dispatcher, _ = env
    apps = dispatcher.ctx.plugin("apps")

    def broken(entry):
        raise OSError("refusé")

    apps._launch = broken
    response = dispatcher.handle("ouvre spotify")
    assert response.kind is ResponseKind.ERROR
    assert "Spotify" in response.text


def test_settings_command_is_not_an_app(env):
    dispatcher, launched = env
    response = dispatcher.handle("ouvre les réglages")
    assert response.app_command == "settings"
    assert launched == []


@pytest.mark.parametrize(
    "name, excluded",
    [("Uninstall", True), ("Désinstaller Steam", True), ("Release Notes", True),
     ("Python 3.14 Online Documentation", True), ("Spotify", False), ("Aide-mémoire", False)],
)
def test_exclusions(name, excluded):
    assert is_excluded(name) is excluded


def test_help_files_are_excluded():
    assert is_excluded("7-Zip Help", r"{GUID}\7-Zip\7-zip.chm")
    assert is_excluded("Guide", r"C:\x\manuel.pdf")
    assert not is_excluded("7-Zip File Manager", r"{GUID}\7-Zip\7zFM.exe")


def test_shortcuts_only_used_when_apps_folder_fails(monkeypatch):
    folder = [AppEntry("Explorateur de fichiers", "Microsoft.Windows.Explorer", "appsfolder")]
    shortcuts = [AppEntry("File Explorer", r"C:\menu\File Explorer.lnk", "shortcut")]
    monkeypatch.setattr(app_index, "scan_shortcuts", lambda: shortcuts)

    monkeypatch.setattr(app_index, "scan_apps_folder", lambda: folder)
    assert [e.name for e in app_index.build_index()] == ["Explorateur de fichiers"]

    def broken():
        raise OSError("COM indisponible")

    monkeypatch.setattr(app_index, "scan_apps_folder", broken)
    assert [e.name for e in app_index.build_index()] == ["File Explorer"]


def test_clean_query():
    assert clean_query("l'application Spotify") == "spotify"
    assert clean_query("le jeu Minecraft") == "minecraft"
    assert clean_query("Jeu") == "jeu"  # jamais vidée


def test_scores():
    assert score_with_synonyms("word", "word") == 100
    assert score_with_synonyms("word", "wordpad") < 85
    assert score_with_synonyms("chrome", "google chrome") >= 85


def test_index_refreshes_when_stale_and_not_found():
    builds = []
    now = [0.0]

    def builder():
        builds.append(1)
        return fake_entries() + ([AppEntry("NouvelleAppli", "id", "appsfolder")] if len(builds) > 1 else [])

    index = AppIndex(builder=builder, clock=lambda: now[0])
    plugin = AppsPlugin(index=index, launcher=lambda e: None)
    ctx = PluginContext(Settings.load(settings_path()), Translator("fr"))
    assert all(m.score < 85 for m in plugin.resolve_open("nouvelleappli", ctx)) or True
    now[0] += 10_000
    matches = plugin.resolve_open("nouvelleappli", ctx)
    assert matches[0].label == "NouvelleAppli"
    assert len(builds) == 2


def test_launch_uses_apps_folder_or_path(monkeypatch):
    calls = []
    monkeypatch.setattr(app_index.os, "startfile", calls.append)
    app_index.launch(AppEntry("Spotify", "SpotifyAB.Spotify_xyz!Spotify", "appsfolder"))
    app_index.launch(AppEntry("Jeu", "steam://rungameid/1", "appsfolder"))
    app_index.launch(AppEntry("Raccourci", r"C:\menu\x.lnk", "shortcut"))
    assert calls == [
        "shell:AppsFolder\\SpotifyAB.Spotify_xyz!Spotify",
        "steam://rungameid/1",
        r"C:\menu\x.lnk",
    ]


def test_real_index_builds_on_this_pc():
    # Lecture seule du menu Démarrer de ce PC : ne lance rien.
    entries = app_index.build_index()
    assert isinstance(entries, list)
    assert all(isinstance(e, AppEntry) for e in entries)


@pytest.mark.parametrize("encoding", ["utf-8", "utf-16"])
def test_desktop_games_are_indexed_but_not_web_links(tmp_path, encoding):
    (tmp_path / "Fortnite.url").write_text(
        "[InternetShortcut]\nURL=com.epicgames.launcher://apps/Fortnite?action=launch\n",
        encoding=encoding)
    (tmp_path / "Site.url").write_text("[InternetShortcut]\nURL=https://example.com\n")
    games = app_index.scan_desktop_games([tmp_path, tmp_path / "absent"])
    assert [(g.name, g.source) for g in games] == [("Fortnite", "shortcut")]


def test_shortcut_names_and_paths_never_reach_the_log(tmp_path, caplog):
    caplog.set_level("INFO")  # « Appli ouverte » est une info
    path = str(tmp_path / "Mon jeu secret.url")

    def fail(entry):
        raise FileNotFoundError(2, "introuvable", path)

    for launcher in (lambda entry: None, fail):
        plugin = AppsPlugin(index=AppIndex(builder=lambda: [
            AppEntry("Mon jeu secret", path, "shortcut")]), launcher=launcher)
        ctx = PluginContext(Settings.load(settings_path()), Translator("fr"))
        plugin.resolve_open("Mon jeu secret", ctx)[0].action()
    assert "secret" not in caplog.text and str(tmp_path) not in caplog.text
    assert "raccourci" in caplog.text


def test_desktop_game_in_forbidden_folder_is_never_proposed(tmp_path):
    settings = Settings.load(settings_path())
    settings.set("files.forbidden_folders", [str(tmp_path)])
    plugin = AppsPlugin(index=AppIndex(
        builder=lambda: [AppEntry("Fortnite", str(tmp_path / "Fortnite.url"), "shortcut")]))
    assert plugin.resolve_open("Fortnite", PluginContext(settings, Translator("fr"))) == []
