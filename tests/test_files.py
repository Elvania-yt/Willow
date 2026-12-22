"""Plugin Fichiers, sur un faux index (rien n'est ouvert, aucun vrai fichier lu)."""

import logging
from datetime import datetime

import pytest

from willow.core import forbidden
from willow.core.dispatcher import Dispatcher
from willow.core.history import History
from willow.core.i18n import Translator
from willow.core.paths import settings_path
from willow.core.settings import Settings
from willow.plugins import create_plugins
from willow.plugins.base import PluginContext, ResponseKind
from willow.plugins.files import FilesPlugin
from willow.services.file_search import (
    FileHit,
    FileSearch,
    SearchUnavailable,
    build_sql,
    parse_query,
    rank,
    scan_folders,
    score_hit,
    search_index,
)

HOME = r"C:\Users\Test"
DOCS = HOME + r"\Documents"
FILES = [
    FileHit(DOCS + r"\Admin\CV Elvania 2026.pdf", modified=datetime(2026, 9, 1)),
    FileHit(DOCS + r"\Admin\Facture mars 2026.pdf", modified=datetime(2026, 3, 31)),
    FileHit(DOCS + r"\Admin\Facture avril 2026.pdf", modified=datetime(2026, 4, 30)),
    FileHit(DOCS + r"\Budget 2026.xlsx", modified=datetime(2026, 1, 5)),
    FileHit(DOCS + r"\Budget 2025.xlsx", modified=datetime(2025, 1, 5)),
    FileHit(HOME + r"\Desktop\Rapport de stage.docx", modified=datetime(2026, 6, 1)),
    FileHit(HOME + r"\Pictures\Vacances 2025", is_folder=True),
    FileHit(HOME + r"\Pictures\Vacances 2025\IMG_0001.jpg"),
    FileHit(HOME + r"\Documents\Perso\Journal intime.docx"),
    FileHit(HOME + r"\AppData\Roaming\App\budget.json"),
    FileHit(r"C:\Windows\System32\budget.dll"),
    FileHit(r"C:\Program Files\Jeu\Rapport de stage.txt"),
    FileHit(r"C:\Projets\Willow\README.md"),
    FileHit(HOME + r"\Desktop\Spotify.lnk"),
    FileHit(DOCS + r"\~$Budget 2026.xlsx"),
    FileHit(DOCS + r"\Resume.pdf"),
]


def fake_index(query):
    """Comme Windows Search : renvoie les éléments dont le nom contient un des mots."""
    words = [w for group in query.groups for w in group]
    if not words:
        return [f for f in FILES if f.extension in query.types or f.is_folder]
    return [f for f in FILES if any(w.lower() in f.name.lower() for w in words)]


@pytest.fixture(autouse=True)
def home(monkeypatch):
    monkeypatch.setenv("USERPROFILE", HOME)
    monkeypatch.delenv("OneDrive", raising=False)


@pytest.fixture
def env():
    opened = []
    files = FilesPlugin(search=FileSearch(index=fake_index), opener=opened.append)
    plugins = [files if p.id == "files" else p for p in create_plugins()]
    web_opened = []
    for p in plugins:  # pas d'index d'applis réel ni de navigateur
        if p.id == "apps":
            p.index._builder = lambda: []
            p._launch = lambda e: None
        if p.id == "web":
            p._open_url = web_opened.append
    settings = Settings.load(settings_path())
    ctx = PluginContext(settings, Translator("fr"), history=History(settings))
    return Dispatcher(plugins, ctx), opened, settings, web_opened


# --- Lecture de la demande ------------------------------------------------------------


@pytest.mark.parametrize(
    "text, words, types, everywhere",
    [
        ("mon CV", ["cv"], set(), False),
        ("la facture de mars", ["facture", "mars"], set(), False),
        ("rapport de stage", ["rapport", "stage"], set(), False),
        ("report.docx", ["report"], {".docx"}, False),
        ("budget excel", ["budget"], {".xls", ".xlsx", ".xlsm", ".csv", ".ods"}, False),
        ("mes photos de vacances", ["vacances"], {".jpg", ".jpeg", ".png", ".heic", ".gif",
                                                  ".webp", ".bmp"}, False),
        ("budget partout", ["budget"], set(), True),
        ("my resume", ["resume"], set(), False),
    ],
)
def test_parse_query(text, words, types, everywhere):
    query = parse_query(text)
    assert (query.words, query.types, query.everywhere) == (words, types, everywhere)


def test_synonyms():
    groups = parse_query("mon cv").groups
    assert {"cv", "resume", "curriculum"} <= groups[0]
    assert "invoice" in parse_query("facture").groups[0]


def test_sql_is_safe_from_quotes():
    sql = build_sql(parse_query("l'été d\"ici'; DROP TABLE x --"))
    assert sql.count("'") % 2 == 0
    assert "DROP TABLE x" not in sql.replace("DROPTABLEx", "")
    assert "SCOPE='file:C:/'" in sql


def test_score_exact_name_is_100():
    assert score_hit(parse_query("budget 2026"), FileHit(DOCS + r"\Budget 2026.xlsx")) == 100
    assert score_hit(parse_query("cv"), FileHit(DOCS + r"\CV Elvania 2026.pdf")) >= 85
    assert score_hit(parse_query("facture juin"), FileHit(DOCS + r"\Facture mars.pdf")) < 85


def test_ranking_hides_system_ignored_and_forbidden():
    query = parse_query("budget")
    ranked = [h.path for h, _ in rank(fake_index(query), query, [DOCS + r"\Perso"])]
    assert ranked == [DOCS + r"\Budget 2026.xlsx", DOCS + r"\Budget 2025.xlsx"]  # récent d'abord
    everywhere = parse_query("budget partout")
    paths = [h.path for h, _ in rank(fake_index(everywhere), everywhere, [])]
    assert r"C:\Windows\System32\budget.dll" not in paths  # .dll toujours ignoré
    assert HOME + r"\AppData\Roaming\App\budget.json" in paths


def test_personal_folders_first():
    query = parse_query("readme")
    files = [FileHit(r"C:\Projets\Willow\README.md"), FileHit(DOCS + r"\readme.txt")]
    assert [h.path for h, _ in rank(files, query, [])][0] == DOCS + r"\readme.txt"


def test_forbidden_folder_never_returned():
    query = parse_query("journal")
    assert rank(fake_index(query), query, [DOCS + r"\Perso"]) == []
    assert len(rank(fake_index(query), query, [])) == 1


# --- Plugin ---------------------------------------------------------------------------


def test_single_result_is_opened(env):
    dispatcher, opened, *_ = env
    assert dispatcher.handle("trouve mon rapport de stage").kind is ResponseKind.SILENT
    assert opened == [HOME + r"\Desktop\Rapport de stage.docx"]


def test_english_resume_finds_cv(env):
    dispatcher, opened, *_ = env
    response = dispatcher.handle("find my resume")
    assert response.kind is ResponseKind.CHOICES  # CV Elvania + Resume.pdf
    assert {c.label.split(" — ")[0] for c in response.choices} == {
        "CV Elvania 2026.pdf", "Resume.pdf"}


def test_several_results_offer_choices(env):
    dispatcher, opened, *_ = env
    response = dispatcher.handle("trouve mes factures")
    assert response.kind is ResponseKind.CHOICES
    assert [c.label for c in response.choices] == [
        r"Facture avril 2026.pdf — Documents\Admin",
        r"Facture mars 2026.pdf — Documents\Admin",
    ]
    assert opened == []
    dispatcher.handle("le 2")
    assert opened == [DOCS + r"\Admin\Facture mars 2026.pdf"]


def test_chosen_file_is_remembered(env):
    dispatcher, opened, *_ = env
    dispatcher.handle("trouve mes factures")
    dispatcher.handle("la deuxième")
    assert dispatcher.handle("trouve mes factures").kind is ResponseKind.SILENT
    assert opened == [DOCS + r"\Admin\Facture mars 2026.pdf"] * 2


def test_open_any_finds_a_file(env):
    dispatcher, opened, *_ = env
    assert dispatcher.handle("ouvre la facture de mars").kind is ResponseKind.SILENT
    assert opened == [DOCS + r"\Admin\Facture mars 2026.pdf"]


def test_explicit_open_file(env):
    dispatcher, opened, *_ = env
    dispatcher.handle("ouvre le fichier rapport de stage")
    assert opened == [HOME + r"\Desktop\Rapport de stage.docx"]  # pas celui de Program Files


def test_not_found_offers_web_search(env):
    dispatcher, opened, settings, web_opened = env
    response = dispatcher.handle("trouve un restaurant")
    assert response.kind is ResponseKind.CONFIRM and "restaurant" in response.text
    dispatcher.handle("non")
    assert opened == [] and web_opened == []


def test_forbidden_file_never_opened(env):
    dispatcher, opened, settings, _ = env
    settings.set(forbidden.SETTING, [DOCS + r"\Perso"])
    response = dispatcher.handle("trouve mon journal intime")
    assert response.kind is not ResponseKind.SILENT
    dispatcher.handle("non")
    assert opened == []


def test_folder_forbidden_between_listing_and_choice(env):
    dispatcher, opened, settings, _ = env
    assert dispatcher.handle("trouve mes factures").kind is ResponseKind.CHOICES
    settings.set(forbidden.SETTING, [DOCS + r"\Admin"])
    assert dispatcher.handle("le 1").kind is ResponseKind.ERROR
    assert opened == []


def test_file_paths_never_logged(env, caplog):
    dispatcher, opened, *_ = env
    with caplog.at_level(logging.DEBUG):
        dispatcher.handle("trouve mon CV")
        dispatcher.handle("trouve mes factures")
        dispatcher.handle("le 1")
    assert "Elvania" not in caplog.text and "Facture" not in caplog.text
    assert "Users" not in caplog.text


def test_open_failure_does_not_log_the_path(env, caplog):
    dispatcher, opened, *_ = env
    plugin = dispatcher.ctx.plugin("files")

    def broken(path):
        raise FileNotFoundError(2, "introuvable", path)

    plugin._open_path = broken
    with caplog.at_level(logging.DEBUG):
        response = dispatcher.handle("trouve mon rapport de stage")
    assert response.kind is ResponseKind.ERROR and "Rapport de stage.docx" in response.text
    assert "Users" not in caplog.text


def test_open_any_skips_file_search_when_app_is_exact(env):
    dispatcher, opened, *_ = env
    searched = []
    plugin = dispatcher.ctx.plugin("files")
    real = plugin.search.search
    plugin.search.search = lambda q, f: searched.append(1) or real(q, f)
    dispatcher.handle("ouvre YouTube")  # site connu, note parfaite
    assert searched == []


def test_app_beats_file_with_same_name(env):
    dispatcher, opened, *_ = env
    from willow.services.app_index import AppEntry

    apps = dispatcher.ctx.plugin("apps")
    launched = []
    apps.index._builder = lambda: [AppEntry("Budget Manager", "id:budget", "appsfolder")]
    apps.index.refresh()
    apps._launch = lambda entry: launched.append(entry.name)
    FILES.append(FileHit(DOCS + r"\Budget Manager.txt"))
    try:
        dispatcher.handle("ouvre budget manager")
    finally:
        FILES.pop()
    assert launched == ["Budget Manager"] and opened == []


def test_empty_query_asks_which_file(env):
    dispatcher, *_ = env
    assert dispatcher.handle("trouve le fichier de").kind in (ResponseKind.ERROR,
                                                              ResponseKind.CONFIRM)


def test_labels_are_short():
    assert FilesPlugin.label(FileHit(DOCS + r"\a\b\c\d\x.txt")) == r"x.txt — …\c\d"
    assert FilesPlugin.label(FileHit(r"C:\Projets\x.txt")) == r"x.txt — C:\Projets"


# --- Repli et index réel ------------------------------------------------------------------


def test_fallback_scan_when_index_unavailable(tmp_path, monkeypatch):
    docs = tmp_path / "Documents"
    (docs / "Admin").mkdir(parents=True)
    (docs / "Admin" / "Facture mars.pdf").write_text("x")
    (docs / "Perso").mkdir()
    (docs / "Perso" / "Facture secrète.pdf").write_text("x")
    (docs / ".cache").mkdir()
    (docs / ".cache" / "facture.tmp2").write_text("x")
    monkeypatch.setenv("USERPROFILE", str(tmp_path))

    def unavailable(query):
        raise SearchUnavailable("service arrêté")

    search = FileSearch(index=unavailable)
    query = parse_query("facture")
    hits = search.search(query, [str(docs / "Perso")])
    assert [h.name for h in hits] == ["Facture mars.pdf"]


def test_scan_respects_time_budget(tmp_path):
    for i in range(50):
        (tmp_path / f"f{i}.txt").write_text("x")
    hits = scan_folders(parse_query("f1"), [str(tmp_path)], [], max_entries=5)
    assert len(hits) <= 50


def test_real_windows_search_answers():
    """Lecture seule de l'index réel : ni nom affiché, ni fichier ouvert."""
    try:
        hits = search_index(parse_query("zzqqxxnonexistentwillow"))
    except SearchUnavailable:
        pytest.skip("Windows Search indisponible sur ce PC")
    assert hits == []


def test_open_any_ignores_technical_and_program_files(env):
    dispatcher, opened, *_ = env
    FILES.extend([
        FileHit(r"C:\Riot Games\Client\chrome_100_percent.pak"),
        FileHit(r"C:\Jeux\Moteur\chrome.json"),
    ])
    try:
        plugin = dispatcher.ctx.plugin("files")
        assert plugin.resolve_open("chrome", dispatcher.ctx) == []
        # Mais « trouve » montre le .json (pas le .pak, toujours ignoré).
        hits = [h.name for h, _ in plugin._find("chrome", dispatcher.ctx)]
        assert hits == ["chrome.json"]
    finally:
        del FILES[-2:]


def test_open_any_prefers_personal_files():
    from willow.plugins.files import FilesPlugin as Plugin

    search = FileSearch(index=lambda q: [FileHit(r"C:\Projets\x\notes.txt"),
                                         FileHit(DOCS + r"\notes.txt")])
    plugin = Plugin(search=search, opener=lambda p: None)
    settings = Settings.load(settings_path())
    ctx = PluginContext(settings, Translator("fr"))
    matches = plugin.resolve_open("notes", ctx)
    assert [m.key for m in matches] == [DOCS + r"\notes.txt", r"C:\Projets\x\notes.txt"]
    assert matches[0].score - matches[1].score == 5


def test_index_gives_real_paths_not_translated_ones():
    """ItemPathDisplay donne « C:\\Utilisateurs\\… » sur un Windows français :
    fichier impossible à ouvrir et dossiers interdits contournés."""
    from willow.services.file_search import path_from_url

    assert "ItemPathDisplay" not in build_sql(parse_query("cv"))
    assert path_from_url("file:C:/Users/Léa/Mes 100% CV.pdf") == r"C:\Users\Léa\Mes 100% CV.pdf"
    assert path_from_url(None) == path_from_url("mapi://x") == ""
