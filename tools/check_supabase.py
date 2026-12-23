"""Vérifie la base en ligne de Willow (V4, étape 1).

    .venv\\Scripts\\python.exe tools\\check_supabase.py --url https://xxxx.supabase.co
        --key sb_publishable_... [--email moi@gmail.com]

Sans --email : vérifie seulement que rien n'est accessible sans connexion.
Avec --email : crée deux comptes d'essai (moi+willow1@…, moi+willow2@…), demande
les deux codes reçus, vérifie qu'un compte ne peut ni lire ni modifier les
données de l'autre, puis supprime les deux comptes d'essai.

N'utilise que la clé publique : une clé secrète est refusée.
"""

from __future__ import annotations

import argparse
import base64
import json
import re
import sys
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import willow  # noqa: E402

TIMEOUT = 30
URL_RE = re.compile(r"^https://[a-z0-9]{10,40}\.supabase\.co$")
TEST_KEY = "check.isolation"
Http = Callable[[str, str, dict, Any], tuple[int, Any]]


class CheckError(Exception):
    """Vérification ratée ; le message dit quoi faire."""


def http(method: str, url: str, headers: dict, body: Any) -> tuple[int, Any]:
    data = None if body is None else json.dumps(body).encode("utf-8")
    request = urllib.request.Request(url, data=data, method=method, headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT) as response:
            status, raw = response.status, response.read()
    except urllib.error.HTTPError as error:
        status, raw = error.code, error.read()
    except OSError as error:
        raise CheckError(f"Supabase est injoignable ({type(error).__name__}). "
                         "Vérifie l'adresse, et que le projet n'est pas en pause.") from None
    try:
        return status, json.loads(raw) if raw else None
    except ValueError:
        return status, None


def check_config(url: str, key: str) -> None:
    if not URL_RE.match(url):
        raise CheckError("Adresse invalide : attendu https://xxxx.supabase.co")
    if key.startswith("sb_publishable_"):
        return
    try:  # ancienne clé « anon » : un jeton dont le rôle est lisible
        payload = key.split(".")[1]
        role = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))["role"]
    except (IndexError, KeyError, TypeError, ValueError):
        role = ""
    if role != "anon":
        raise CheckError("Ce n'est pas la clé publique (sb_publishable_...). N'utilise jamais "
                         "la clé secrète ici ; si tu l'as montrée, remplace-la dans Supabase.")


class Client:
    def __init__(self, url: str, key: str, send: Http = http):
        self._url, self._key, self._send = url, key, send

    def call(self, method: str, path: str, body: Any = None, token: str = "",
             prefer: str = "") -> tuple[int, Any]:
        headers = {"apikey": self._key, "Content-Type": "application/json"}
        if token:
            headers["Authorization"] = f"Bearer {token}"
        if prefer:
            headers["Prefer"] = prefer
        return self._send(method, self._url + path, headers, body)

    def put(self, token: str, value: Any, when: datetime, user_id: str = "") -> tuple[int, Any]:
        row = {"key": TEST_KEY, "value": value, "changed_at": when.isoformat()}
        if user_id:
            row["user_id"] = user_id
        return self.call("POST", "/rest/v1/settings?on_conflict=user_id,key", row, token,
                         "resolution=merge-duplicates,return=minimal")

    def rows(self, token: str, query: str = "") -> list[dict]:
        status, rows = self.call("GET", "/rest/v1/settings?select=*" + query, token=token)
        if status != 200 or not isinstance(rows, list):
            raise CheckError(f"Lecture des réglages refusée (code {status}).")
        return rows


def expect(ok: bool, text: str) -> None:
    if not ok:
        raise CheckError("ÉCHEC : " + text)
    print("  ok  " + text)


def check_anonymous(client: Client) -> None:
    status, _ = client.call("GET", "/rest/v1/settings?select=*")
    if status == 404:
        raise CheckError("La table n'existe pas : colle d'abord tools\\supabase.sql dans "
                         "Supabase (SQL Editor).")
    expect(status in (401, 403), "sans connexion, impossible de lire")
    status, _ = client.put("", 1, datetime.now(timezone.utc))
    expect(status in (401, 403), "sans connexion, impossible d'écrire")
    status, _ = client.call("POST", "/rest/v1/rpc/delete_my_account", {})
    expect(status in (401, 403), "sans connexion, impossible de supprimer un compte")


def test_addresses(email: str) -> list[str]:
    name, _, domain = email.partition("@")
    if not name or not domain:
        raise CheckError("Adresse e-mail invalide.")
    name = name.split("+")[0]
    return [f"{name}+willow{n}@{domain}" for n in (1, 2)]


def sign_in(client: Client, email: str, ask: Callable[[str], str]) -> tuple[str, str]:
    status, reply = client.call("POST", "/auth/v1/otp", {"email": email, "create_user": True})
    if status != 200:
        reason = reply.get("error_code") or reply.get("msg") if isinstance(reply, dict) else ""
        raise CheckError(f"E-mail non envoyé (code {status}, {reason or 'sans détail'}). "
                         "Vérifie le service d'envoi dans Supabase.")
    code = re.sub(r"\s", "", ask(f"Code reçu pour {email} : "))
    status, reply = client.call("POST", "/auth/v1/verify",
                                {"type": "email", "email": email, "token": code})
    if status != 200 or not isinstance(reply, dict) or "access_token" not in reply:
        raise CheckError(f"Code refusé (code {status}). Relance la vérification.")
    return reply["access_token"], reply["user"]["id"]


def delete_account(client: Client, token: str) -> bool:
    status, _ = client.call("POST", "/rest/v1/rpc/delete_my_account", {}, token)
    return status in (200, 204)


def check_accounts(client: Client, email: str, ask: Callable[[str], str] = input) -> None:
    sessions: list[tuple[str, str]] = []
    left: list[str] = []
    try:
        for address in test_addresses(email):
            sessions.append(sign_in(client, address, ask))
        (a, a_id), (b, _) = sessions
        now = datetime.now(timezone.utc)

        def stored() -> Any:
            rows = client.rows(a)
            return rows[0]["value"] if len(rows) == 1 else None

        old = now - timedelta(minutes=10)
        status, _ = client.put(a, "A", old)
        expect(status in (200, 201, 204) and stored() == "A", "un compte écrit et relit ses réglages")
        expect(client.rows(b) == [] and client.rows(b, f"&user_id=eq.{a_id}") == [],
               "un autre compte ne les voit pas")
        client.put(b, "pirate", now, a_id)
        client.call("PATCH", f"/rest/v1/settings?user_id=eq.{a_id}", {"value": "pirate"}, b)
        client.call("DELETE", f"/rest/v1/settings?user_id=eq.{a_id}", token=b)
        expect(stored() == "A", "un autre compte ne peut ni les modifier ni les effacer")
        client.put(a, "plus vieux", old - timedelta(minutes=10))
        expect(stored() == "A", "un changement plus ancien est ignoré")
        client.put(a, "récent", now + timedelta(days=365))
        when = datetime.fromisoformat(client.rows(a)[0]["changed_at"])
        expect(stored() == "récent" and when < now + timedelta(days=1),
               "le plus récent gagne, et une date future est corrigée")
    finally:
        for token, _ in sessions:
            try:
                deleted = delete_account(client, token)
            except CheckError:
                deleted = False
            if not deleted:
                left.append("compte")
    expect(not left, "les comptes d'essai sont supprimés")
    expect(client.call("GET", "/auth/v1/user", token=a)[0] in (401, 403, 404)
           and client.rows(a) == [], "leurs données ont disparu avec eux")


def main(argv: list[str] | None = None, send: Http = http,
         ask: Callable[[str], str] = input) -> int:
    parser = argparse.ArgumentParser(description="Vérifie la base en ligne de Willow.")
    parser.add_argument("--url", default=getattr(willow, "SUPABASE_URL", ""))
    parser.add_argument("--key", default=getattr(willow, "SUPABASE_KEY", ""))
    parser.add_argument("--email", default="")
    args = parser.parse_args(argv)
    try:
        url = args.url.rstrip("/")
        check_config(url, args.key)
        client = Client(url, args.key, send)
        check_anonymous(client)
        if args.email:
            check_accounts(client, args.email, ask)
    except CheckError as problem:
        print(problem, file=sys.stderr)
        return 1
    print("Tout est bon." if args.email else "Accès sans connexion : bien fermé. "
          "Relance avec --email pour vérifier les comptes.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
