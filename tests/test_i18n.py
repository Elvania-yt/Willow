import json

import pytest

from willow.core import i18n
from willow.core.i18n import I18N_DIR, LANGUAGES, TONES, Translator, resolve_language


def _load(language):
    return json.loads((I18N_DIR / f"{language}.json").read_text(encoding="utf-8"))


def test_french_and_english_have_the_same_keys():
    assert set(_load("fr")) == set(_load("en"))


@pytest.mark.parametrize("language", LANGUAGES)
def test_tone_variants_are_complete(language):
    for key, entry in _load(language).items():
        if isinstance(entry, dict):
            assert set(entry) == set(TONES), f"{language}:{key}"
        else:
            assert isinstance(entry, str), f"{language}:{key}"


def test_translates_in_chosen_language():
    assert Translator("fr").tr("tray.quit") == "Quitter Willow"
    assert Translator("en").tr("tray.quit") == "Quit Willow"


def test_tone_variant_is_used():
    assert Translator("fr", "butler").tr("app.already_running") == "Je suis déjà à votre service."
    assert Translator("fr", "sober").tr("app.already_running") == "Willow est déjà lancé."


def test_unknown_tone_and_language_fall_back():
    t = Translator("de", "pirate")
    assert t.language == "en"
    assert t.tone == "sober"


def test_missing_key_returns_the_key():
    assert Translator("fr").tr("nexiste.pas") == "nexiste.pas"


def test_parameters_are_inserted(monkeypatch):
    monkeypatch.setattr(i18n, "_catalog", lambda lang: {"salut": "Bonjour {nom}"})
    assert Translator("fr").tr("salut", nom="Léa") == "Bonjour Léa"


def test_bad_parameters_do_not_crash(monkeypatch):
    monkeypatch.setattr(i18n, "_catalog", lambda lang: {"salut": "Bonjour {nom}"})
    assert Translator("fr").tr("salut", autre="x") == "Bonjour {nom}"


def test_resolve_language(monkeypatch):
    assert resolve_language("fr") == "fr"
    assert resolve_language("en") == "en"
    monkeypatch.setattr(i18n, "system_language", lambda: "fr")
    assert resolve_language("auto") == "fr"


def test_system_language_is_fr_or_en():
    assert i18n.system_language() in LANGUAGES
