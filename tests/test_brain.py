"""Tests du cerveau basique (sans plugins réels)."""

import pytest

from willow.brain.basic import BasicBrain, token_similarity
from willow.brain.normalize import clean_tokens, normalize_text, tokenize
from willow.plugins.base import IntentSpec

SPECS = [
    IntentSpec("t.open", ("ouvre {target}", "lance {target}"), ("open {target}",)),
    IntentSpec("t.settings", ("ouvre les réglages",), ("open settings",)),
    IntentSpec("t.search", ("cherche {query}",), ("search {query}",)),
    IntentSpec("t.yt", ("cherche {query} sur youtube",), ("search {query} on youtube",)),
    IntentSpec("t.quit", ("éteins-toi",), ("shut down",), forbidden_words=frozenset({"ordinateur", "pc"})),
    IntentSpec("t.shutdown", ("éteins l'ordinateur", "éteins le pc"), ("shut down the computer",)),
    IntentSpec("t.pause_willow", ("willow pause",), ("willow pause",)),
    IntentSpec("t.pause_media", ("pause", "mets en pause"), ("pause",)),
]


@pytest.fixture(scope="module")
def brain():
    return BasicBrain(SPECS)


def test_normalize_removes_accents_case_punctuation():
    assert normalize_text("Éteins-TOI, s'il te plaît !") == "eteins toi s il te plait"


def test_politeness_and_leading_phrases_are_removed():
    tokens = clean_tokens(tokenize("Est-ce que tu peux ouvrir Spotify s'il te plaît"))
    assert [t.norm for t in tokens] == ["ouvrir", "spotify"]
    # « ok » seul n'est pas vidé
    assert [t.norm for t in clean_tokens(tokenize("ok"))] == ["ok"]


@pytest.mark.parametrize(
    "a, b, positive",
    [
        ("ouvre", "ouvrir", True),
        ("lance", "lancer", True),
        ("spotify", "spotfy", True),
        ("youtube", "youtub", True),
        ("pc", "pv", False),  # mots courts : pas de devinette
        ("son", "sol", False),
        ("ouvre", "pause", False),
    ],
)
def test_token_similarity(a, b, positive):
    assert (token_similarity(a, b) > 0) is positive


@pytest.mark.parametrize(
    "text, intent, params",
    [
        ("ouvre Spotify", "t.open", {"target": "Spotify"}),
        ("Ouvrir spotify", "t.open", {"target": "spotify"}),
        ("ouvr spotify", "t.open", {"target": "spotify"}),
        ("lance la Facture de Mars", "t.open", {"target": "Facture de Mars"}),
        ("ouvre Notepad++", "t.open", {"target": "Notepad++"}),
        ("ouvre spotify stp", "t.open", {"target": "spotify"}),
        ("peux-tu ouvrir Word ?", "t.open", {"target": "Word"}),
        ("open Visual Studio Code", "t.open", {"target": "Visual Studio Code"}),
        ("ouvre les réglages", "t.settings", {}),  # phrase fixe > phrase à paramètre
        ("ouvre les reglage", "t.settings", {}),
        ("cherche recette de crêpes", "t.search", {"query": "recette de crêpes"}),
        ("cherche chat drôle sur youtube", "t.yt", {"query": "chat drôle"}),  # plus précis
        ("search c++ tutorial on youtube", "t.yt", {"query": "c++ tutorial"}),
        ("éteins-toi", "t.quit", {}),
        ("eteinstoi", "t.quit", {}),
        ("éteins l'ordinateur", "t.shutdown", {}),
        ("éteins le PC", "t.shutdown", {}),
        ("Willow, pause", "t.pause_willow", {}),
        ("pause", "t.pause_media", {}),
        ("willow ouvre spotify", "t.open", {"target": "spotify"}),
        ("Wilow, ouvre spotify", "t.open", {"target": "spotify"}),
    ],
)
def test_parse(brain, text, intent, params):
    result = brain.parse(text)
    assert result.intent == intent, result
    assert result.params == params


def test_forbidden_word_blocks_intent(brain):
    # « éteins-toi le pc » contient « pc » : jamais l'extinction de Willow.
    assert brain.parse("éteins-toi le pc").intent != "t.quit"


@pytest.mark.parametrize("text", ["", "   ", "?!", "blablabla truc machin", "le la les"])
def test_garbage_is_not_understood(brain, text):
    assert brain.parse(text).intent is None


def test_close_typo_gives_suggestion(brain):
    result = brain.parse("ouvre les rgl")
    # Soit c'est compris comme ouvrir « rgl », soit on propose les réglages,
    # mais jamais les réglages sans être sûr.
    assert result.intent in (None, "t.open")


def test_very_long_input_does_not_hang(brain):
    result = brain.parse("ouvre " + "mot " * 500)
    assert result is not None


LONG = " ".join(f"mot{i}" for i in range(40))


@pytest.mark.parametrize("text, params", [
    (f"ouvre {LONG}", {"target": LONG}),  # jamais coupé, même au-delà des mots comparés
    (f"ouvre {LONG} s'il te plaît", {"target": LONG}),
    (f"note {LONG}", {"text": LONG}),
    ("note le garage", {"text": "le garage"}),  # texte libre : article gardé
    ("Willow, note l'adresse du garage", {"text": "l'adresse du garage"}),
    ("note bien à la maison", {"text": "la maison"}),  # « à » est dans la formulation
    ("ouvre le garage", {"target": "garage"}),  # nom à chercher : article retiré
])
def test_last_parameter_is_complete(text, params):
    brain = BasicBrain(SPECS + [IntentSpec("t.note", ("note {text}", "note bien à {text}"), (),
                                           free_text=True)])
    assert brain.parse(text).params == params


def test_brain_never_raises(brain, monkeypatch):
    import willow.brain.basic as basic

    monkeypatch.setattr(basic, "tokenize", lambda text: 1 / 0)
    assert brain.parse("ouvre spotify").intent is None
