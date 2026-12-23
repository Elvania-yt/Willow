"""Compte en ligne : client, session chiffrée, requêtes. Jamais le vrai réseau."""

import http.server
import logging
import threading

import pytest

from tests.cloud_fakes import CODE, URL, FakeSupabase
from willow.core import cloud
from willow.core.cloud import CloudClient, CloudError, Offline, Session, SessionStore, SignedOut

REAL_OPEN = cloud._open
EMAIL = "lea@example.com"


@pytest.fixture
def now():
    return [1_800_000_000.0]


@pytest.fixture
def server(now):
    return FakeSupabase(lambda: now[0])


@pytest.fixture
def store(tmp_path):
    return SessionStore(tmp_path / "session.bin")


@pytest.fixture
def client(server, store, now):
    return CloudClient(URL, "sb_publishable_x", store, server, clock=lambda: now[0])


def sign_in(client):
    client.request_code(EMAIL)
    return client.verify_code(EMAIL, "123 456")


def test_sign_in_and_stay_signed_in(client, server, store, now):
    sign_in(client)
    again = CloudClient(URL, "k", store, server, clock=lambda: now[0])
    assert again.session == client.session and again.fetch_settings() == []


def test_session_file_is_encrypted_and_never_shown(client, store):
    session = sign_in(client)
    raw = store.path.read_bytes()
    for secret in (EMAIL, session.access_token + '"', session.refresh_token + '"', session.user_id):
        assert secret.encode() not in raw
    assert EMAIL not in repr(session) and "a2" not in repr(session)


def test_damaged_session_means_signed_out(store):
    store.path.write_bytes(b"abc")
    assert store.load() is None
    store.save(Session("", "", "", "", 0))
    assert store.load() is None


def test_wrong_code_or_email(client, server):
    with pytest.raises(CloudError, match="account.error.email"):
        client.request_code("pas une adresse")
    assert server.calls == []
    client.request_code(EMAIL)
    for code in ("000000", "12", "abcdef"):
        with pytest.raises(CloudError, match="account.error.code"):
            client.verify_code(EMAIL, code)
    assert client.session is None and CODE == "123456"


def test_token_is_renewed_before_it_expires_and_saved(client, server, store, now):
    old = sign_in(client)
    now[0] += 3590
    client.fetch_settings()
    assert client.session.refresh_token != old.refresh_token
    assert store.load() == client.session


def test_token_refused_early_is_renewed_once(client, server):
    sign_in(client)
    server.access.clear()
    assert client.fetch_settings() == []


def test_revoked_session_signs_out(client, server, store):
    sign_in(client)
    server.access.clear()
    server.refresh.clear()
    with pytest.raises(SignedOut):
        client.fetch_settings()
    assert client.session is None and not store.path.exists()


def test_offline_or_paused_keeps_the_session(client, server, store, now):
    sign_in(client)
    now[0] += 4000  # même au moment de renouveler le jeton
    server.online = False
    with pytest.raises(Offline):
        client.fetch_settings()
    client._send = lambda *a: (540, None, None)  # projet en pause
    with pytest.raises(Offline):
        client.fetch_settings()
    assert client.session is not None and store.path.exists()


def test_sign_out_works_offline(client, server, store):
    sign_in(client)
    server.online = False
    client.sign_out()
    assert client.session is None and not store.path.exists()


def test_delete_account(client, server, store):
    sign_in(client)
    client.delete_account()
    assert server.users == {} and server.rows == {} and not store.path.exists()


def test_failed_deletion_is_not_hidden(client, server, store):
    sign_in(client)
    server.online = False
    with pytest.raises(Offline):
        client.delete_account()
    assert client.session is not None and store.path.exists()


def test_too_many_attempts(client):
    client._send = lambda *a: (429, {}, None)
    with pytest.raises(CloudError, match="too_many"):
        client.request_code(EMAIL)


def test_wrong_pc_clock_is_measured(client, server, now):
    server.clock = lambda: now[0] + 3600
    client.request_code(EMAIL)
    assert client.clock_offset == 3600


def test_nothing_private_in_the_log(client, server, caplog):
    caplog.set_level(logging.DEBUG)
    session = sign_in(client)
    server.access.clear()
    client.fetch_settings()
    client.sign_out()
    for secret in (EMAIL, CODE, session.user_id):
        assert secret not in caplog.text


def test_real_requests_and_no_redirect(monkeypatch):
    """Vraie requête HTTP, vers un petit serveur sur ce PC."""
    monkeypatch.setattr(cloud, "_open", REAL_OPEN)
    seen = []

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_POST(self):
            body = self.rfile.read(int(self.headers["Content-Length"]))
            seen.append((self.path, self.headers["Authorization"], body))
            if self.path == "/ailleurs":
                self.send_response(302)
                self.send_header("Location", "/voleur")
                self.send_header("Content-Length", "0")
                return self.end_headers()
            self.send_response(201)
            self.send_header("Content-Length", "6")
            self.end_headers()
            self.wfile.write(b'["ok"]')

        do_GET = do_POST

        def log_message(self, *_args):
            pass

    server = http.server.HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{server.server_port}"
    try:
        headers = {"Authorization": "Bearer secret"}
        status, reply, date = cloud.send("POST", base + "/x", headers, {"é": 1})
        assert (status, reply) == (201, ["ok"]) and date > 1_700_000_000
        assert seen == [("/x", "Bearer secret", '{"é": 1}'.encode())]
        assert cloud.send("POST", base + "/ailleurs", headers, {})[0] == 302
        assert [path for path, *_ in seen] == ["/x", "/ailleurs"]
    finally:
        server.shutdown()
        server.server_close()
    with pytest.raises(Offline):
        cloud.send("POST", base + "/x", {}, {})
