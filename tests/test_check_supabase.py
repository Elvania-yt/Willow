"""Outil de vérification de la base en ligne : il doit repérer chaque fuite.
Faux Supabase en mémoire ; le vrai SQL est vérifié en ligne par l'outil lui-même."""

import base64
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import check_supabase as check  # noqa: E402

URL = "https://abcdefghijklmnopqrst.supabase.co"
KEY = "sb_publishable_test"


class FakeSupabase:
    def __init__(self, *faults):
        self.faults, self.users, self.rows, self.calls = set(faults), {}, {}, []

    def __call__(self, method, url, headers, body):
        parts = urlsplit(url)
        path, query = parts.path, parse_qs(parts.query)
        self.calls.append((method, path))
        assert headers["apikey"] == KEY
        me = headers.get("Authorization", "").removeprefix("Bearer ")
        if path == "/auth/v1/otp":
            if "smtp" in self.faults:
                return 400, {"error_code": "email_address_not_authorized"}
            self.users[body["email"]] = True
            return 200, {}
        if path == "/auth/v1/verify":
            if body["token"] != "123456":
                return 403, {"error_code": "otp_expired"}
            return 200, {"access_token": body["email"], "user": {"id": body["email"]}}
        if path == "/auth/v1/user":
            return (200, {}) if me in self.users else (403, {})
        if "no_table" in self.faults:
            return 404, {}
        if not me and "anonymous" not in self.faults:
            return 401, {}
        if path.endswith("delete_my_account"):
            if "delete" in self.faults:
                return 500, {}
            self.users.pop(me, None)
            self.rows.pop(me, None)
            return 204, None
        target = query.get("user_id", [""])[0].removeprefix("eq.")
        if method == "GET":
            owners = self.rows if "read" in self.faults else [me]
            return 200, [self.rows[o] for o in owners
                         if o in self.rows and target in ("", o)]
        if method == "POST":
            owner = body.get("user_id", me)
            if owner != me and "write" not in self.faults:
                return 403, {}
            when = datetime.fromisoformat(body["changed_at"])
            if "future" not in self.faults:
                when = min(when, datetime.now(timezone.utc))
            old = self.rows.get(owner)
            if (old and when < datetime.fromisoformat(old["changed_at"])
                    and "older" not in self.faults):
                return 201, None
            self.rows[owner] = {"value": body["value"], "changed_at": when.isoformat()}
            return 201, None
        if target != me and "write" in self.faults:
            self.rows.pop(target, None)
        return 204, None


def run(fake, *extra, code="123 456"):
    return check.main(["--url", URL, "--key", KEY, *extra], send=fake, ask=lambda _: code)


def test_good_project_passes_and_leaves_nothing(capsys):
    fake = FakeSupabase()
    assert run(fake, "--email", "moi@gmail.com") == 0
    assert "Tout est bon" in capsys.readouterr().out
    assert fake.users == {} and fake.rows == {}


def test_without_email_no_account_is_created():
    fake = FakeSupabase()
    assert run(fake) == 0
    assert not any(path.startswith("/auth") for _, path in fake.calls)


@pytest.mark.parametrize("fault, message", [
    ("anonymous", "impossible de lire"),
    ("no_table", "supabase.sql"),
    ("smtp", "email_address_not_authorized"),
    ("read", "ne les voit pas"),
    ("write", "ni les modifier"),
    ("older", "plus ancien"),
    ("future", "date future"),
    ("delete", "comptes d'essai"),
])
def test_every_fault_is_detected(fault, message, capsys):
    fake = FakeSupabase(fault)
    assert run(fake, "--email", "moi@gmail.com") == 1
    assert message in capsys.readouterr().err
    if fault in ("read", "write", "older", "future"):
        assert fake.users == {}  # comptes d'essai supprimés même en cas d'échec


def test_wrong_code(capsys):
    assert run(FakeSupabase(), "--email", "moi@gmail.com", code="000000") == 1
    assert "Code refusé" in capsys.readouterr().err


def legacy_key(role):
    payload = base64.urlsafe_b64encode(json.dumps({"role": role}).encode()).decode().rstrip("=")
    return f"x.{payload}.y"


def test_secret_keys_are_refused_before_any_request(capsys):
    fake = FakeSupabase()
    for key in ("sb_secret_abc", legacy_key("service_role"), "", "n'importe quoi"):
        assert check.main(["--url", URL, "--key", key], send=fake) == 1
        out = capsys.readouterr()
        assert "clé publique" in out.err and "abc" not in out.err + out.out
    assert fake.calls == []
    check.check_config(URL, legacy_key("anon"))


def test_only_supabase_addresses():
    for url in ("http://abcdefghijklmnopqrst.supabase.co", "https://evil.com", ""):
        with pytest.raises(check.CheckError):
            check.check_config(url, KEY)
    assert check.test_addresses("moi+x@gmail.com") == ["moi+willow1@gmail.com",
                                                       "moi+willow2@gmail.com"]
