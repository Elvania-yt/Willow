"""Mises à jour de Willow (V3), depuis GitHub Releases.

C'est le seul accès réseau de Willow en dehors du téléchargement des modèles :
- une requête à l'API publique de GitHub pour connaître la dernière version
  (au démarrage, au plus une fois par jour, désactivable dans les réglages) ;
- le téléchargement du zip, seulement quand l'utilisateur clique sur « Installer ».

Le zip est vérifié (empreinte SHA-256 publiée avec la version), décompressé
à côté de la version en service (versions\\<nouvelle>), puis c'est la nouvelle
version qui termine l'installation (willow --install --update) : elle ferme
l'ancienne, bascule la jonction et revient en arrière si elle ne démarre pas.

Rien de personnel n'est envoyé : la requête ne contient que le nom générique
du programme.
"""

from __future__ import annotations

import hashlib
import json
import logging
import re
import shutil
import urllib.request
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from willow.core.install import Layout, read_manifest

log = logging.getLogger("willow.updates")

USER_AGENT = "Willow-updater"
TIMEOUT = 15  # secondes
CHECK_INTERVAL = 24 * 3600  # au plus une vérification automatique par jour
CHUNK = 1 << 16
MAX_SHA_FILE = 1024


class UpdateError(Exception):
    """Échec ; le message est une clé de texte."""


class UpdateCancelled(Exception):
    pass


@dataclass(frozen=True)
class UpdateInfo:
    version: str
    zip_url: str
    sha_url: str
    size: int  # octets
    notes: str = ""


def parse_version(text: str) -> tuple[int, ...] | None:
    """« v3.1.0 » → (3, 1, 0) ; None si ce n'est pas une version."""
    match = re.fullmatch(r"v?(\d+(?:\.\d+){0,3})", text.strip())
    return tuple(int(p) for p in match.group(1).split(".")) if match else None


def is_newer(candidate: str, current: str) -> bool:
    new, old = parse_version(candidate), parse_version(current)
    if new is None or old is None:
        return False
    width = max(len(new), len(old))
    return new + (0,) * (width - len(new)) > old + (0,) * (width - len(old))


def latest_url(repo: str) -> str:
    return f"https://api.github.com/repos/{repo}/releases/latest"


def _open(url: str, timeout: float = TIMEOUT):
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT,
                                                   "Accept": "application/vnd.github+json"})
    return urllib.request.urlopen(request, timeout=timeout)


def fetch_text(url: str, limit: int = 1 << 20) -> str:
    """Petit document (réponse de l'API, fichier d'empreinte)."""
    with _open(url) as response:
        return response.read(limit).decode("utf-8", "replace")


def parse_release(data: dict) -> UpdateInfo | None:
    """La version publiée et son zip, ou None si la réponse ne convient pas."""
    if not isinstance(data, dict) or data.get("draft") or data.get("prerelease"):
        return None
    version = str(data.get("tag_name", "")).lstrip("v")
    if parse_version(version) is None:
        return None
    assets = {a.get("name"): a for a in data.get("assets") or [] if isinstance(a, dict)}
    zip_name = f"Willow-{version}-win64.zip"
    zip_asset, sha_asset = assets.get(zip_name), assets.get(f"{zip_name}.sha256")
    if not zip_asset or not sha_asset:
        return None
    zip_url, sha_url = zip_asset.get("browser_download_url"), sha_asset.get("browser_download_url")
    if not all(isinstance(u, str) and u.startswith("https://github.com/") for u in (zip_url, sha_url)):
        return None
    return UpdateInfo(version, zip_url, sha_url, int(zip_asset.get("size") or 0),
                      str(data.get("body") or "")[:2000])


def check(repo: str, current: str, fetch: Callable[[str], str] | None = None) -> UpdateInfo | None:
    """La version plus récente que current, ou None. Lève UpdateError si GitHub
    ne répond pas comme prévu."""
    if not repo:
        return None
    fetch = fetch or fetch_text  # résolu à l'appel (remplacé dans les tests)
    try:
        data = json.loads(fetch(latest_url(repo)))
    except Exception as exc:
        log.warning("Vérification des mises à jour impossible (%s)", type(exc).__name__)
        raise UpdateError("updates.error.check") from None
    info = parse_release(data)
    if info is None or not is_newer(info.version, current):
        log.info("Pas de mise à jour (version %s)", current)
        return None
    log.info("Mise à jour disponible : %s", info.version)
    return info


def expected_sha256(info: UpdateInfo, fetch: Callable[[str], str] | None = None) -> str:
    fetch = fetch or fetch_text
    try:
        text = fetch(info.sha_url)
    except Exception:
        raise UpdateError("updates.error.download") from None
    digest = text.strip().split()[0].lower() if text.strip() else ""
    if not re.fullmatch(r"[0-9a-f]{64}", digest):
        raise UpdateError("updates.error.download")
    return digest


def download(info: UpdateInfo, folder: Path, progress: Callable[[int, int], None],
             cancelled: Callable[[], bool], fetch: Callable[[str], str] | None = None,
             opener=None) -> Path:
    """Télécharge le zip dans folder et vérifie son empreinte. Un fichier
    incomplet ou abîmé est toujours effacé."""
    digest = expected_sha256(info, fetch)
    opener = opener or _open
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / f"Willow-{info.version}-win64.zip"
    partial = target.with_suffix(".part")
    hasher = hashlib.sha256()
    try:
        with opener(info.zip_url) as response, partial.open("wb") as out:
            total = int(response.headers.get("Content-Length") or info.size or 0)
            done = 0
            while True:
                if cancelled():
                    raise UpdateCancelled()
                block = response.read(CHUNK)
                if not block:
                    break
                out.write(block)
                hasher.update(block)
                done += len(block)
                progress(done, total)
    except UpdateCancelled:
        partial.unlink(missing_ok=True)
        raise
    except Exception as exc:
        partial.unlink(missing_ok=True)
        log.warning("Téléchargement de la mise à jour échoué (%s)", type(exc).__name__)
        raise UpdateError("updates.error.download") from None
    if hasher.hexdigest() != digest:
        partial.unlink(missing_ok=True)
        log.warning("Mise à jour refusée : empreinte incorrecte")
        raise UpdateError("updates.error.corrupt")
    partial.replace(target)
    return target


def _checked_members(archive: zipfile.ZipFile, top: str, folder: Path) -> list[tuple[zipfile.ZipInfo, Path]]:
    """Fichiers du zip et leur destination. Tous les noms sont contrôlés avant que
    le premier fichier soit écrit : un seul nom qui sort du dossier refuse le zip."""
    root = folder.resolve()
    members = []
    for member in archive.infolist():
        name = member.filename
        rel = name[len(top):]
        # « C:/x » et « /x » : collés à un dossier, ils le remplaceraient.
        if (not name.startswith(top) or ".." in Path(name).parts
                or ":" in rel or rel.startswith(("/", "\\"))
                or not (root / rel).resolve().is_relative_to(root)):
            raise UpdateError("updates.error.corrupt")
        if rel and not member.is_dir():
            members.append((member, folder / rel))
    return members


def unpack(zip_path: Path, layout: Layout, version: str) -> Path:
    """Décompresse la nouvelle version à côté de celle en service.

    Décompressée par Python : les fichiers n'ont pas la marque « vient
    d'Internet ». Renvoie versions\\<version>."""
    target = layout.versions / version
    partial = layout.versions / f"{version}.partial"
    shutil.rmtree(partial, ignore_errors=True)
    top = f"Willow-{version}/"
    try:
        with zipfile.ZipFile(zip_path) as archive:
            for member, destination in _checked_members(archive, top, partial):
                destination.parent.mkdir(parents=True, exist_ok=True)
                with archive.open(member) as source, destination.open("wb") as out:
                    shutil.copyfileobj(source, out, CHUNK)
        if read_manifest(partial)["version"] != version:
            raise UpdateError("updates.error.corrupt")
        if layout.current.exists() and layout.current.resolve() == target.resolve():
            raise UpdateError("updates.error.same")
        shutil.rmtree(target, ignore_errors=True)
        partial.rename(target)
    except UpdateError:
        shutil.rmtree(partial, ignore_errors=True)
        raise
    except Exception as exc:
        shutil.rmtree(partial, ignore_errors=True)
        log.warning("Décompression de la mise à jour échouée (%s)", type(exc).__name__)
        raise UpdateError("updates.error.corrupt") from None
    finally:
        zip_path.unlink(missing_ok=True)
    return target


def downloads_dir(layout: Layout) -> Path:
    return layout.root / "downloads"
