"""Plugin Sites web et arbitrage appli / site (aucune page réellement ouverte)."""

from urllib.parse import parse_qs, urlparse

import pytest

from willow.core.dispatcher import Dispatcher
from willow.core.i18n import Translator
from willow.core.paths import settings_path
from willow.core.settings import Settings
from willow.plugins.apps import AppsPlugin
from willow.plugins.assistant import AssistantPlugin
from willow.plugins.base import PluginContext, ResponseKind
from willow.plugins.open import OpenPlugin
from willow.plugins.web import WebPlugin, as_url
from willow.services.app_index import AppEntry, AppIndex

INSTALLED = ["Discord", "Google Chrome", "Firefox", "Steam", "Calculatrice"]


@pytest.fixture
def env():
    opened, launched = [], []
    index = AppIndex(builder=lambda: [AppEntry(n, f"id:{n}", "appsfolder") for n in INSTALLED])
    plugins = [
        AssistantPlugin(),
        OpenPlugin(),
        AppsPlugin(index=index, launcher=lambda e: launched.append(e.name)),
        WebPlugin(opener=opened.append),
    ]
    ctx = PluginContext(Settings.load(settings_path()), Translator("fr"))
    return Dispatcher(plugins, ctx), opened, launched


def _query(url, key):
    return parse_qs(urlparse(url).query)[key][0]


@pytest.mark.parametrize(
    "command, url",
    [
        ("ouvre YouTube", "https://www.youtube.com"),
        ("ouvre youtub", "https://www.youtube.com"),
        ("open youtube", "https://www.youtube.com"),
        ("va sur netflix", "https://www.netflix.com"),
        ("ouvre le site twitch", "https://www.twitch.tv"),
        ("go to reddit", "https://www.reddit.com"),
        ("ouvre gmail", "https://mail.google.com"),
        ("ouvre google", "https://www.google.com"),  # le site, pas Google Chrome
        ("ouvre spotify", "https://open.spotify.com"),  # appli absente : lecteur web
        ("ouvre lemonde.fr", "https://lemonde.fr"),
        ("va sur www.service-public.fr", "https://www.service-public.fr"),
        ("ouvre https://example.com/page", "https://example.com/page"),
        ("ouvre le site discord", "https://discord.com/app"),  # forcé : le site
    ],
)
def test_opens_site(env, command, url):
    dispatcher, opened, launched = env
    response = dispatcher.handle(command)
    assert response.kind is ResponseKind.SILENT, response.text
    assert opened == [url]
    assert launched == []


def test_installed_app_wins_tie_with_site(env):
    dispatcher, opened, launched = env
    dispatcher.handle("ouvre discord")
    assert launched == ["Discord"]
    assert opened == []


def test_partial_app_name_still_opens_app(env):
    dispatcher, opened, launched = env
    dispatcher.handle("ouvre chrome")
    assert launched == ["Google Chrome"]


@pytest.mark.parametrize(
    "command, query",
    [
        ("cherche recette crêpes", "recette crêpes"),
        ("recherche météo à Lyon", "météo à Lyon"),
        ("search crepe recipe", "crepe recipe"),
        ("look up python tutorial", "python tutorial"),
        ("cherche c++ sur google", "c++"),
        ("peux-tu chercher le prix du pain stp", "prix du pain"),
    ],
)
def test_web_search(env, command, query):
    dispatcher, opened, _ = env
    assert dispatcher.handle(command).kind is ResponseKind.SILENT
    assert opened[0].startswith("https://www.google.com/search?")
    assert _query(opened[0], "q") == query


@pytest.mark.parametrize(
    "command, query",
    [
        ("cherche chats drôles sur YouTube", "chats drôles"),
        ("search funny cats on youtube", "funny cats"),
        ("mets lofi hip hop sur youtube", "lofi hip hop"),
    ],
)
def test_youtube_search(env, command, query):
    dispatcher, opened, _ = env
    dispatcher.handle(command)
    assert opened[0].startswith("https://www.youtube.com/results?")
    assert _query(opened[0], "search_query") == query


def test_unknown_site_becomes_search(env):
    dispatcher, opened, _ = env
    dispatcher.handle("va sur le site de la mairie de Nantes")
    assert opened[0].startswith("https://www.google.com/search?")


def test_unknown_thing_offers_web_search(env):
    dispatcher, opened, launched = env
    response = dispatcher.handle("ouvre zorglubator")
    assert response.kind is ResponseKind.CONFIRM
    assert "web" in response.text
    assert opened == []
    dispatcher.handle("oui")
    assert _query(opened[0], "q") == "zorglubator"


@pytest.mark.parametrize(
    "text, url",
    [
        ("lemonde.fr", "https://lemonde.fr"),
        ("WWW.Example.COM", "https://WWW.Example.COM"),
        ("http://site.org/x?y=1", "http://site.org/x?y=1"),
        ("notes.txt", None),  # un fichier, pas un site
        ("rapport.docx", None),
        ("javascript:alert(1)", None),
        ("file:///C:/Windows", None),
        ("spotify", None),
        ("ma photo.jpg", None),
    ],
)
def test_as_url(text, url):
    assert as_url(text) == url


def test_browser_failure_is_reported(env):
    dispatcher, _, _ = env
    web = dispatcher.ctx.plugin("web")
    web._open_url = lambda url: False
    response = dispatcher.handle("ouvre youtube")
    assert response.kind is ResponseKind.ERROR


def test_open_url_refuses_non_web_schemes(env):
    dispatcher, opened, _ = env
    web = dispatcher.ctx.plugin("web")
    with pytest.raises(ValueError):
        web.open_url("file:///C:/Windows/System32", dispatcher.ctx)
    assert opened == []
