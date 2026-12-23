"""Compte en ligne de Willow (V4) : connexion et accès aux réglages, chez Supabase.

Facultatif : sans connexion, rien ici n'est appelé. Python pur (urllib), sans
dépendance. Seule la clé publique est dans Willow ; ce sont les règles de la
base (tools/supabase.sql) qui réservent à chacun ses propres données.

La session (jetons) est chiffrée par Windows (DPAPI) dans session.bin : elle
est illisible depuis un autre compte Windows ou un autre PC. Ni les jetons, ni
les codes, ni l'adresse e-mail ne vont dans le journal.

CloudClient n'est pas prévu pour plusieurs threads : AccountService
(ui/account.py) fait passer tous les appels par un seul.
"""

from __future__ import annotations

import http.client
import json
import logging
import os
import re
import time
import urllib.error
import urllib.request
from dataclasses import asdict, dataclass, field
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Any, Callable

log = logging.getLogger("willow.cloud")

TIMEOUT = 15  # secondes
MAX_REPLY = 8 << 20
REFRESH_MARGIN = 60  # secondes : jeton renouvelé un peu avant sa fin
MIN_CLOCK_OFFSET = 5  # secondes : en dessous, l'horloge du PC est jugée juste
EMAIL_RE = re.compile(r"[^@\s]+@[^@\s]+\.[^@\s]+")
CODE_RE = re.compile(r"\d{6,10}")

# (statut, corps décodé, date du serveur en secondes ou None)
Reply = tuple[int, Any, float | None]
Send = Callable[[str, str, dict, Any], Reply]


class CloudError(Exception):
    """Échec ; le message est une clé de texte."""


class Offline(CloudError):
    """Supabase injoignable ou en panne : à réessayer plus tard."""

    def __init__(self):
        super().__init__("account.error.offline")


class SignedOut(CloudError):
    """La session n'est plus valable (expirée, révoquée, compte supprimé)."""

    def __init__(self):
        super().__init__("account.error.signed_out")


@dataclass(frozen=True)
class Session:
    user_id: str = field(repr=False)
    email: str = field(repr=False)
    access_token: str = field(repr=False)
    refresh_token: str = field(repr=False)
    expires_at: float


class SessionStore:
    """session.bin, chiffré pour le compte Windows en cours."""

    def __init__(self, path: Path):
        self.path = Path(path)

    def load(self) -> Session | None:
        import win32crypt

        try:
            blob = self.path.read_bytes()
        except FileNotFoundError:
            return None
        except OSError as exc:
            log.warning("Session illisible (%s)", type(exc).__name__)
            return None
        try:
            _, raw = win32crypt.CryptUnprotectData(blob, None, None, None, 1)
            data = json.loads(raw)
            session = Session(**data)
            if not all(isinstance(v, str) and v for k, v in data.items() if k != "expires_at"):
                raise ValueError
            return session
        except Exception as exc:  # autre PC, autre compte Windows, fichier abîmé
            log.warning("Session illisible (%s) : il faudra se reconnecter", type(exc).__name__)
            return None

    def save(self, session: Session) -> None:
        import win32crypt

        raw = json.dumps(asdict(session)).encode("utf-8")
        blob = win32crypt.CryptProtectData(raw, "Willow", None, None, None, 1)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_name(self.path.name + ".tmp")
        tmp.write_bytes(blob)
        os.replace(tmp, self.path)

    def clear(self) -> None:
        self.path.unlink(missing_ok=True)


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """Une redirection emporterait le jeton vers une autre adresse : refusée."""

    def redirect_request(self, *_args, **_kwargs):
        return None


def _open(request: urllib.request.Request):
    return urllib.request.build_opener(_NoRedirect).open(request, timeout=TIMEOUT)


def send(method: str, url: str, headers: dict, body: Any) -> Reply:
    data = None if body is None else json.dumps(body, ensure_ascii=False).encode("utf-8")
    request = urllib.request.Request(url, data=data, method=method, headers=headers)
    try:
        try:
            with _open(request) as response:
                status, raw, date = (response.status, response.read(MAX_REPLY),
                                     response.headers.get("Date"))
        except urllib.error.HTTPError as error:
            with error:
                status, raw, date = error.code, error.read(MAX_REPLY), error.headers.get("Date")
    except (OSError, http.client.HTTPException) as exc:
        log.info("Supabase injoignable (%s)", type(exc).__name__)
        raise Offline() from None
    try:
        decoded = json.loads(raw) if raw else None
    except ValueError:
        decoded = None
    try:
        server_time = parsedate_to_datetime(date).timestamp() if date else None
    except (TypeError, ValueError):
        server_time = None
    return status, decoded, server_time


class CloudClient:
    def __init__(self, url: str, key: str, store: SessionStore, transport: Send | None = None,
                 clock: Callable[[], float] = time.time):
        self._url, self._key, self._store = url.rstrip("/"), key, store
        self._send = transport or send
        self._clock = clock
        self.clock_offset = 0.0  # heure du serveur moins heure du PC
        self.session = store.load()

    # --- Requêtes ---------------------------------------------------------------

    def _call(self, method: str, path: str, body: Any = None, token: str = "",
              prefer: str = "") -> tuple[int, Any]:
        headers = {"apikey": self._key, "Content-Type": "application/json",
                   "User-Agent": "Willow"}
        if token:
            headers["Authorization"] = f"Bearer {token}"
        if prefer:
            headers["Prefer"] = prefer
        status, reply, server_time = self._send(method, self._url + path, headers, body)
        if server_time is not None:
            offset = server_time - self._clock()
            self.clock_offset = offset if abs(offset) >= MIN_CLOCK_OFFSET else 0.0
        if status >= 500:
            log.info("Supabase en panne ou en pause (code %d)", status)
            raise Offline()
        if status == 429:
            raise CloudError("account.error.too_many")
        return status, reply

    def _call_signed(self, method: str, path: str, body: Any = None,
                     prefer: str = "") -> tuple[int, Any]:
        """Requête du compte connecté ; renouvelle le jeton s'il le faut."""
        if self.session is None:
            raise SignedOut()
        renewed = False
        if self.session.expires_at - self._clock() < REFRESH_MARGIN:
            self._refresh()
            renewed = True
        status, reply = self._call(method, path, body, self.session.access_token, prefer)
        if status == 401 and not renewed:
            self._refresh()
            status, reply = self._call(method, path, body, self.session.access_token, prefer)
        if status == 401:
            self._end_session()
        return status, reply

    def _end_session(self) -> None:
        self.forget()
        raise SignedOut()

    def forget(self) -> None:
        """Oublie la session sur ce PC."""
        self.session = None
        self._store.clear()

    def _keep(self, reply: Any) -> Session:
        try:
            session = Session(str(reply["user"]["id"]), str(reply["user"]["email"]),
                              str(reply["access_token"]), str(reply["refresh_token"]),
                              self._clock() + float(reply["expires_in"]))
        except (KeyError, TypeError, ValueError):
            raise CloudError("account.error.unexpected") from None
        self.session = session
        self._store.save(session)
        return session

    def _refresh(self) -> None:
        status, reply = self._call("POST", "/auth/v1/token?grant_type=refresh_token",
                                   {"refresh_token": self.session.refresh_token})
        if status in (400, 401, 403, 404):
            log.info("Session terminée par le serveur (code %d)", status)
            self._end_session()
        if status != 200:
            raise CloudError("account.error.unexpected")
        self._keep(reply)

    # --- Connexion ----------------------------------------------------------------

    def request_code(self, email: str) -> None:
        """Envoie un code par e-mail (et crée le compte s'il n'existe pas)."""
        email = email.strip()
        if not EMAIL_RE.fullmatch(email):
            raise CloudError("account.error.email")
        status, _ = self._call("POST", "/auth/v1/otp", {"email": email, "create_user": True})
        if status != 200:
            log.warning("Code de connexion non envoyé (code %d)", status)
            raise CloudError("account.error.not_sent")

    def verify_code(self, email: str, code: str) -> Session:
        code = re.sub(r"\s", "", code)
        if not CODE_RE.fullmatch(code):
            raise CloudError("account.error.code")
        status, reply = self._call("POST", "/auth/v1/verify",
                                   {"type": "email", "email": email.strip(), "token": code})
        if status != 200:
            raise CloudError("account.error.code")
        return self._keep(reply)

    def sign_out(self) -> None:
        """Déconnecte ce PC seulement. Même hors ligne, la session est oubliée ici."""
        try:
            if self.session is not None:
                self._call("POST", "/auth/v1/logout?scope=local", token=self.session.access_token)
        except CloudError:
            log.info("Déconnexion faite sur ce PC, sans réponse du serveur")
        finally:
            self.forget()

    def delete_account(self) -> None:
        """Supprime le compte et tout ce qu'il contient en ligne."""
        status, _ = self._call_signed("POST", "/rest/v1/rpc/delete_my_account", {})
        if status not in (200, 204):
            log.warning("Suppression du compte refusée (code %d)", status)
            raise CloudError("account.error.delete")
        self.forget()

    # --- Réglages -------------------------------------------------------------------

    def fetch_settings(self) -> list[dict]:
        status, rows = self._call_signed(
            "GET", "/rest/v1/settings?select=key,value,changed_at")
        if status != 200 or not isinstance(rows, list):
            log.warning("Lecture des réglages en ligne refusée (code %d)", status)
            raise CloudError("account.error.unexpected")
        return rows

    def push_settings(self, rows: list[dict]) -> list[dict]:
        """Envoie des réglages. Renvoie ceux que la base a pris : elle ignore un
        changement plus ancien que le sien."""
        status, reply = self._call_signed(
            "POST", "/rest/v1/settings?on_conflict=user_id,key&select=key,value,changed_at",
            rows, "resolution=merge-duplicates,return=representation")
        if status == 409:  # le compte n'existe plus (supprimé depuis un autre PC)
            self._end_session()
        if status not in (200, 201) or not isinstance(reply, list):
            log.warning("Envoi des réglages refusé (code %d)", status)
            raise CloudError("account.error.unexpected")
        return reply
