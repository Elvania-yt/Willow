"""Raccourcis perso (V2) : enregistrement et vérifications."""

import json

import pytest

from willow.core import shortcuts
from willow.core.paths import settings_path
from willow.core.settings import Settings
from willow.core.shortcuts import Shortcut, Step, problems


def routine(name="Mode travail", phrases=("mode travail", "work mode"),
            steps=("ouvre Outlook", 3, "volume à 30"), ident=None):
    built = tuple(Step(wait=s) if isinstance(s, int) else Step(command=s) for s in steps)
    return Shortcut(name, tuple(phrases), built, **({"id": ident} if ident else {}))


@pytest.fixture
def settings():
    return Settings.load(settings_path())


def test_alias_and_routine():
    alias = routine("Mon jeu", ("lance mon jeu",), ("ouvre Minecraft",))
    assert not alias.is_routine and alias.commands == ["ouvre Minecraft"]
    work = routine()
    assert work.is_routine and work.commands == ["ouvre Outlook", "volume à 30"]


def test_round_trip_through_settings(settings):
    items = [routine(), routine("Mon jeu", ("lance mon jeu",), ("ouvre Minecraft",))]
    shortcuts.save(settings, items)
    reloaded = shortcuts.load(Settings.load(settings_path()))
    assert reloaded == items
    raw = json.loads(settings_path().read_text(encoding="utf-8"))
    # Synchronisables : ils suivront le compte (V4).
    assert raw["synced"]["shortcuts.items"][0] == {
        "id": items[0].id, "name": "Mode travail", "phrases": ["mode travail", "work mode"],
        "steps": [{"do": "ouvre Outlook"}, {"wait": 3}, {"do": "volume à 30"}]}


def test_broken_items_are_skipped_not_fatal(settings, caplog):
    good = routine().to_dict()
    settings.set("shortcuts.items", [
        good,
        "pas un objet",
        {"name": "Sans étapes", "phrases": ["sans etapes"], "steps": []},
        {"name": 3, "phrases": ["x"], "steps": [{"do": "pause"}]},
        {"name": "Attente bizarre", "phrases": ["attente"], "steps": [{"wait": "5"}]},
        {"name": "Doublon", "phrases": ["Mode travail !"], "steps": [{"do": "pause"}]},
        {"id": good["id"], "name": "Même id", "phrases": ["autre"], "steps": [{"do": "pause"}]},
    ])
    loaded = shortcuts.load(settings)
    assert [s.name for s in loaded] == ["Mode travail"]
    assert "6 raccourci(s) perso abîmé(s) ignoré(s)" in caplog.text
    assert "Outlook" not in caplog.text  # jamais le contenu d'un raccourci


def test_hand_edited_file_with_garbage_keeps_the_rest(settings):
    data = json.loads(settings_path().read_text(encoding="utf-8"))
    data["synced"]["shortcuts.items"] = [routine().to_dict(), 42, None]
    settings_path().write_text(json.dumps(data), encoding="utf-8")
    assert [s.name for s in shortcuts.load(Settings.load(settings_path()))] == ["Mode travail"]


def test_not_a_list_falls_back_to_empty(settings):
    data = json.loads(settings_path().read_text(encoding="utf-8"))
    data["synced"]["shortcuts.items"] = {"oops": True}
    settings_path().write_text(json.dumps(data), encoding="utf-8")
    assert shortcuts.load(Settings.load(settings_path())) == []


@pytest.mark.parametrize("bad, key", [
    (routine(name=""), "shortcuts.error.name"),
    (routine(name="x" * 61), "shortcuts.error.name"),
    (routine(phrases=()), "shortcuts.error.phrase_count"),
    (routine(phrases=tuple(f"phrase {i}" for i in range(11))), "shortcuts.error.phrase_count"),
    (routine(phrases=("?!",)), "shortcuts.error.phrase"),
    (routine(phrases=("mode travail", "Mode Travail !")), "shortcuts.error.phrase_twice"),
    (routine(phrases=("oui",)), "shortcuts.error.phrase_reserved"),
    (routine(steps=()), "shortcuts.error.step_count"),
    (routine(steps=(5,)), "shortcuts.error.step_count"),  # rien que de l'attente
    (routine(steps=tuple(["pause"] * 21)), "shortcuts.error.step_count"),
    (routine(steps=("pause", 0 or 61)), "shortcuts.error.wait"),
    (routine(steps=("pause", "")), "shortcuts.error.command"),
    (routine(steps=("pause", 60, 60, 1)), "shortcuts.error.total_wait"),
])
def test_problems(bad, key):
    assert key in problems(bad, reserved={"oui", "non"})


def test_phrase_taken_by_another_shortcut():
    first = routine()
    second = routine("Autre", ("Work mode",), ("pause",))
    assert "shortcuts.error.phrase_taken" in problems(second, [first])
    # Modifier un raccourci n'entre pas en conflit avec lui-même.
    assert problems(first, [first]) == []


def test_save_refuses_invalid(settings):
    with pytest.raises(ValueError):
        shortcuts.save(settings, [routine(name="")])
    assert settings.get("shortcuts.items") == []


def test_step_serialization():
    assert Step.from_dict({"do": "  pause "}) == Step(command="pause")
    assert Step.from_dict({"wait": 5}).is_wait
    for bad in ({"wait": True}, {"do": 3}, [], {"wait": 2.5}):
        with pytest.raises(ValueError):
            Step.from_dict(bad)
