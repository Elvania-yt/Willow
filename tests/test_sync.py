"""Synchronisation : deux Willow reliés au même compte (faux Supabase)."""

import json
import threading

import pytest

from tests.cloud_fakes import CODE, URL, FakeSupabase
from tests.conftest import process_events_until
from willow.core import shortcuts, sync
from willow.core.cloud import CloudClient, SessionStore
from willow.core.settings import SCHEMA, Settings
from willow.ui import account
from willow.ui.account import AccountService

EMAIL = "lea@example.com"
START = 1_800_000_000.0


def shortcut(ident, phrase, command="ouvre Steam", name=None):
    return {"id": ident, "name": name or ident, "phrases": [phrase], "steps": [{"do": command}]}


class World:
    def __init__(self, tmp_path, qapp):
        self.tmp, self.qapp, self.now = tmp_path, qapp, [START]
        self.server = FakeSupabase(lambda: self.now[0])
        self.pcs = []

    def pc(self, name, skew=0.0):
        return Pc(self, name, skew)


class Pc:
    def __init__(self, world, name, skew):
        self.world, self.folder, self.skew = world, world.tmp / name, skew
        self.free = True
        self.start()
        world.pcs.append(self)

    def start(self):
        world, clock = self.world, lambda: self.world.now[0] + self.skew
        self.settings = Settings.load(self.folder / "settings.json")
        client = CloudClient(URL, "k", SessionStore(self.folder / "session.bin"),
                             world.server, clock=clock)
        self.service = AccountService(
            self.settings, client, sync.SyncState(self.folder / "sync.json", clock),
            can_apply=lambda: self.free, clock=clock)

    def restart(self):
        self.service.stop()
        self.start()

    def wait(self, check):
        assert process_events_until(self.world.qapp, check, timeout_ms=5000)

    def sign_in(self, email=EMAIL):
        self.service.request_code(email)
        self.wait(lambda: self.service.state == account.CODE_SENT)
        self.service.verify_code(CODE)
        self.wait(lambda: self.service.state == account.SIGNED_IN and not self.service.syncing)
        return self

    def sync(self):
        self.world.now[0] += 60
        self.service.sync_now()
        self.wait(lambda: not self.service.syncing)
        return self

    def names(self):
        return [s.id for s in shortcuts.load(self.settings)]


@pytest.fixture
def world(tmp_path, qapp):
    world = World(tmp_path, qapp)
    yield world
    for pc in world.pcs:
        pc.service.stop()


@pytest.fixture
def pair(world):
    return world.pc("a").sign_in(), world.pc("b").sign_in()


def test_a_change_reaches_the_other_pc(pair):
    a, b = pair
    a.settings.set("personality.tone", "butler")
    a.settings.set("shortcuts.items", [shortcut("jeu", "mon jeu")])
    a.sync()
    b.sync()
    assert b.settings.get("personality.tone") == "butler" and b.names() == ["jeu"]
    assert b.service.error_key == "" and b.service.last_sync == b.world.now[0]


def test_only_synced_settings_leave_the_pc(world):
    a = world.pc("a")
    a.settings.set("files.forbidden_folders", ["C:\\Secret"])
    a.settings.set("general.hotkey", "ctrl+alt+j")
    a.sign_in().sync()
    (rows,) = world.server.rows.values()
    assert set(rows) == {s.key for s in SCHEMA if s.synced}
    sent = json.dumps(world.server.calls)
    assert "Secret" not in sent and "ctrl+alt" not in sent


def test_without_account_nothing_is_sent(world):
    a = world.pc("a")
    a.settings.set("personality.tone", "butler")
    assert not a.service.sync_now() and not a.service._timer.isActive()
    assert world.server.calls == [] and a.service._thread is None
    assert not (a.folder / "sync.json").exists()


def test_not_configured_is_off(tmp_path):
    settings = Settings.load(tmp_path / "s.json")
    service = AccountService(settings)
    assert service.state == account.OFF
    assert not (service.request_code(EMAIL) or service.sign_out() or service.delete_account()
                or service.sync_now())


def test_first_sign_in_gets_online_settings_and_keeps_both_shortcuts(world):
    a, b = world.pc("a"), world.pc("b")
    a.settings.set("personality.tone", "butler")
    a.settings.set("shortcuts.items", [shortcut("jeu", "mon jeu")])
    a.sign_in()
    world.now[0] += 60
    b.settings.set("personality.tone", "casual")
    b.settings.set("shortcuts.items", [shortcut("travail", "mode travail")])
    b.sign_in()
    assert b.settings.get("personality.tone") == "butler"
    assert b.names() == ["jeu", "travail"]
    assert a.sync().names() == ["jeu", "travail"]


@pytest.mark.parametrize("off_on", ["a", "b"])
def test_disabled_history_is_never_enabled_by_signing_in(world, off_on):
    a, b = world.pc("a"), world.pc("b")
    {"a": a, "b": b}[off_on].settings.set("privacy.history_enabled", False)
    a.sign_in()
    b.sign_in()
    assert b.settings.get("privacy.history_enabled") is False
    assert a.sync().settings.get("privacy.history_enabled") is False


@pytest.mark.parametrize("skew", [0, -7200, 7200])
def test_most_recent_change_wins_even_with_a_wrong_clock(world, skew):
    a, b = world.pc("a").sign_in(), world.pc("b", skew).sign_in()
    b.settings.set("voice.speed", 80)
    world.now[0] += 60
    a.settings.set("voice.speed", 120)
    a.sync()
    b.sync()
    assert b.settings.get("voice.speed") == 120
    a.settings.set("voice.speed", 130)
    world.now[0] += 60
    b.settings.set("voice.speed", 90)
    a.sync()
    b.sync()
    a.sync()
    assert a.settings.get("voice.speed") == b.settings.get("voice.speed") == 90


def test_different_settings_changed_on_both_sides_are_both_kept(pair):
    a, b = pair
    a.settings.set("voice.speed", 120)
    b.settings.set("personality.tone", "casual")
    for pc in (a, b, a):
        pc.sync()
    for pc in pair:
        assert (pc.settings.get("voice.speed"), pc.settings.get("personality.tone")) == (120, "casual")


def test_shortcuts_added_edited_and_deleted_on_both_sides(pair):
    a, b = pair
    a.settings.set("shortcuts.items", [shortcut(i, f"phrase {i}") for i in ("un", "deux", "trois")])
    a.sync()
    b.sync()
    a.settings.set("shortcuts.items", [shortcut("deux", "phrase deux"), shortcut("trois", "phrase trois"),
                                       shortcut("ici", "phrase ici")])  # « un » supprimé
    b.settings.set("shortcuts.items", [shortcut("un", "phrase un"), shortcut("deux", "phrase deux", "ouvre Word"),
                                       shortcut("trois", "phrase trois"), shortcut("la", "phrase la")])
    for pc in (a, b, a):
        pc.sync()
    assert sorted(a.names()) == sorted(b.names()) == ["deux", "ici", "la", "trois"]
    deux = next(s for s in shortcuts.load(a.settings) if s.id == "deux")
    assert deux.commands == ["ouvre Word"]


def test_merge_keeps_an_edit_over_a_deletion_and_solves_same_phrases():
    old, new = shortcut("x", "salut"), shortcut("x", "salut", "ouvre Word")
    assert sync.merge_shortcuts([old], [], [new], True) == [new]
    assert sync.merge_shortcuts([old], [new], [], False) == [new]
    assert sync.merge_shortcuts([old], [], [old], False) == []
    twin = sync.merge_shortcuts([], [shortcut("y", "Salut", name="n")], [shortcut("z", "salut", name="n")], True)
    assert [s["phrases"] for s in twin] == [["salut"], ["Salut 2"]]
    same = sync.merge_shortcuts([], [shortcut("y", "salut", name="n")], [shortcut("z", "salut", name="n")], True)
    assert [s["id"] for s in same] == ["z"]
    assert sync.merge_shortcuts([], [{"id": "k"}, 3], [None], True) == []


def test_offline_changes_leave_later_even_after_a_restart(pair):
    a, b = pair
    a.world.server.online = False
    a.settings.set("voice.speed", 150)
    a.sync()
    assert a.service.error_key == "account.error.offline" and a.service._timer.isActive()
    a.restart()
    a.world.server.online = True
    a.sync()
    assert a.service.error_key == ""
    assert b.sync().settings.get("voice.speed") == 150


def test_change_made_with_willow_closed_is_sent(pair):
    a, b = pair
    a.service.stop()
    Settings.load(a.folder / "settings.json").set("voice.speed", 70)
    a.restart()
    a.sync()
    assert b.sync().settings.get("voice.speed") == 70


def test_change_during_the_push_is_not_lost(pair):
    a, b = pair
    a.settings.set("voice.speed", 120)
    a.world.server.before_push = lambda _rows: a.settings.set("voice.speed", 140)
    a.sync()
    a.wait(lambda: a.service._timer.isActive())
    assert a.settings.get("voice.speed") == 140
    a.sync()
    assert b.sync().settings.get("voice.speed") == 140


def test_other_pc_faster_during_the_push(pair):
    a, _ = pair
    a.settings.set("voice.speed", 120)

    def faster(rows):
        a.world.now[0] += 30
        rows["voice.speed"] = {"value": 60, "changed_at": "2027-01-15T08:01:20+00:00"}

    a.world.server.before_push = faster
    a.sync()
    assert a.settings.get("voice.speed") == 60 and a.service.error_key == ""


def test_settled_pcs_do_not_send_anything(pair):
    a, b = pair
    a.sync(), b.sync()
    a.world.server.calls.clear()
    a.sync(), b.sync()
    assert [method for method, *_ in a.world.server.calls] == ["GET", "GET"]


def test_nothing_changes_under_an_open_window(pair):
    a, b = pair
    a.settings.set("voice.speed", 120)
    a.sync()
    b.free = False
    b.sync()
    assert b.settings.get("voice.speed") == 100 and b.service._timer.isActive()
    b.free = True
    assert b.sync().settings.get("voice.speed") == 120


def test_unknown_or_invalid_online_values_are_ignored(pair):
    a, _ = pair
    (rows,) = a.world.server.rows.values()
    when = "2027-01-15T08:00:30+00:00"
    rows["futur.reglage"] = {"value": 1, "changed_at": when}
    rows["files.forbidden_folders"] = {"value": ["C:\\"], "changed_at": when}
    rows["voice.speed"] = {"value": 9999, "changed_at": when}
    rows["personality.tone"] = {"value": True, "changed_at": when}
    a.sync()
    assert a.settings.get("voice.speed") == 100 and a.settings.get("personality.tone") == "sober"
    assert a.settings.get("files.forbidden_folders") == [] and rows["voice.speed"]["value"] == 9999


def test_several_changes_make_one_delayed_sync(pair):
    a, _ = pair
    a.world.server.calls.clear()
    a.settings.set("voice.speed", 120)
    a.settings.set("voice.speed", 130)
    a.settings.set("general.autostart_delay", 10)
    assert a.service._timer.remainingTime() <= account.CHANGE_DELAY_MS
    assert a.world.server.calls == []


def test_change_from_another_thread(pair):
    a, _ = pair
    a.service._timer.stop()
    thread = threading.Thread(target=lambda: a.settings.set("voice.speed", 110))
    thread.start()
    thread.join()
    a.wait(lambda: a.service._timer.isActive())
    assert a.service._timer.remainingTime() <= account.CHANGE_DELAY_MS


def test_sign_out_keeps_settings_here_and_online(pair):
    a, b = pair
    a.settings.set("voice.speed", 120)
    a.sync()
    assert a.service.sign_out()
    a.wait(lambda: a.service.state == account.SIGNED_OUT)
    assert not (a.folder / "session.bin").exists() and not (a.folder / "sync.json").exists()
    assert a.settings.get("voice.speed") == 120 and a.service.email == ""
    a.world.server.calls.clear()
    a.settings.set("voice.speed", 130)
    assert a.world.server.calls == [] and not a.service._timer.isActive()
    assert b.sync().settings.get("voice.speed") == 120


def test_sign_out_during_a_sync(pair):
    a, b = pair
    b.settings.set("voice.speed", 120)
    b.sync()
    a.service.sync_now()
    a.service.sign_out()
    a.wait(lambda: a.service.state == account.SIGNED_OUT)
    assert a.settings.get("voice.speed") == 100 and not a.service.syncing
    assert not (a.folder / "session.bin").exists()


def test_deleted_account_signs_out_the_other_pc_and_stays_deleted(pair):
    a, b = pair
    ended = []
    b.service.ended.connect(lambda: ended.append(True))
    a.service.delete_account()
    a.wait(lambda: a.service.state == account.SIGNED_OUT)
    assert a.world.server.users == {} and a.world.server.rows == {}
    b.settings.set("voice.speed", 120)
    b.sync()
    assert b.service.state == account.SIGNED_OUT and ended == [True]
    assert b.service.error_key == "account.error.signed_out"
    assert b.settings.get("voice.speed") == 120 and a.world.server.rows == {}


def test_failed_deletion_stays_signed_in(pair):
    a, _ = pair
    a.world.server.online = False
    a.service.delete_account()
    a.wait(lambda: a.service.state != account.LEAVING)
    assert a.service.state == account.SIGNED_IN and a.service.error_key == "account.error.offline"


def test_wrong_code_can_be_retried(world):
    a = world.pc("a")
    a.service.request_code(EMAIL)
    a.wait(lambda: a.service.state == account.CODE_SENT)
    a.service.verify_code("999999")
    a.wait(lambda: a.service.error_key)
    assert a.service.state == account.CODE_SENT and a.service.error_key == "account.error.code"
    a.service.verify_code(CODE)
    a.wait(lambda: a.service.state == account.SIGNED_IN)


def test_another_account_does_not_reuse_the_memory(world):
    a = world.pc("a").sign_in()
    a.settings.set("voice.speed", 120)
    a.sync()
    a.service.sign_out()
    a.wait(lambda: a.service.state == account.SIGNED_OUT)
    a.sign_in("max@example.com")
    assert len(world.server.rows) == 2 and a.settings.get("voice.speed") == 120


def test_damaged_memory_starts_again(pair):
    a, b = pair
    a.settings.set("voice.speed", 120)
    a.sync()
    a.service.stop()
    (a.folder / "sync.json").write_text("{", encoding="utf-8")
    a.restart()
    a.sync()
    assert a.settings.get("voice.speed") == 120 and a.service.error_key == ""


def test_whole_app_applies_synced_settings(world, qapp, monkeypatch):
    """Willow entier : un ton reçu du compte change la barre et le panneau ouvert."""
    import uuid

    from willow import app as app_module
    from willow.core.paths import data_dir, settings_path

    a = world.pc("a")
    a.settings.set("personality.tone", "butler")
    a.sign_in()
    clock = lambda: world.now[0]  # noqa: E731
    settings = Settings.load(settings_path())
    settings.set("general.hotkey", "ctrl+alt+shift+f21")
    settings.set("general.language", "fr")
    client = CloudClient(URL, "k", SessionStore(data_dir() / "session.bin"), world.server, clock=clock)
    monkeypatch.setattr(app_module, "AccountService", lambda s, **kw: AccountService(
        s, client, sync.SyncState(data_dir() / "sync.json", clock), clock=clock, **kw))
    willow = app_module.WillowApp([])
    willow.qt_app, willow.settings = qapp, settings
    willow.setup(f"WillowTest-{uuid.uuid4().hex[:8]}")
    try:
        willow.open_settings("personality")
        panel, service = willow.panel, willow.account
        service.request_code(EMAIL)
        assert process_events_until(qapp, lambda: service.state == account.CODE_SENT)
        service.verify_code(CODE)
        assert process_events_until(qapp, lambda: service.state == account.SIGNED_IN
                                    and not service.syncing)
        assert settings.get("personality.tone") == "sober"  # assistant pas fini : on attend
        settings.set("general.first_run_done", True)
        service.sync_now()
        assert process_events_until(qapp, lambda: settings.get("personality.tone") == "butler")
        assert process_events_until(qapp, lambda: willow.panel is not panel)
        assert willow.bar.edit.placeholderText() == "Que puis-je faire pour vous ?"
    finally:
        willow.shutdown()
