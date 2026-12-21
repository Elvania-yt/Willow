"""Publie sur GitHub une version préparée par tools/release.py (V3, étape 5).

    $env:GITHUB_TOKEN = "<jeton>"
    .venv\\Scripts\\python.exe tools\\publish.py [--repo pseudo/Willow] [--notes notes.md]

Le jeton : github.com > Settings > Developer settings > Fine-grained tokens,
accès au seul dépôt Willow, permission « Contents : Read and write ». Il n'est
jamais affiché, journalisé ni écrit sur disque par ce script.

Avant d'envoyer quoi que ce soit, le script vérifie :
- que dist\\ contient le zip, son .sha256 et install.ps1, et qu'ils concordent
  (empreinte, version, adresse du dépôt) ;
- que le Willow du zip connaît ce dépôt (GITHUB_REPO), sinon la version
  installée ne saurait pas chercher ses mises à jour ;
- que le dossier git est propre et que le commit courant est déjà poussé
  (l'étiquette v<version> y est posée) ;
- que le dépôt est public et que cette version n'y est pas déjà.
Puis il affiche un résumé et attend « oui ».

La version est créée en brouillon, les fichiers y sont envoyés, et elle n'est
rendue publique qu'à la fin : personne ne voit une version incomplète. En cas
d'échec, le brouillon est supprimé.
"""

from __future__ import annotations

import argparse
import ast
import json
import os
import re
import shutil
import subprocess
import sys
import urllib.error
import urllib.request
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

sys.path.insert(0, str(Path(__file__).resolve().parent))
from release import DIST, ROOT, sha256  # noqa: E402

API = "https://api.github.com"
TIMEOUT = 30
UPLOAD_TIMEOUT = 600
REPO_RE = re.compile(r"^[A-Za-z0-9-]{1,39}/[A-Za-z0-9._-]{1,100}$")


class PublishError(Exception):
    """Publication refusée ou ratée ; le message dit quoi faire."""


@dataclass(frozen=True)
class Release:
    version: str
    zip: Path
    sha: Path
    install: Path
    digest: str

    @property
    def files(self) -> list[tuple[Path, str]]:
        return [(self.zip, "application/zip"), (self.sha, "text/plain"),
                (self.install, "text/plain")]

    @property
    def tag(self) -> str:
        return f"v{self.version}"


def repo_in_bundle(archive: zipfile.ZipFile) -> str | None:
    """GITHUB_REPO tel que l'écrit le willow/__init__.py du zip."""
    init = next((n for n in archive.namelist() if n.endswith("/app/willow/__init__.py")), None)
    if init is None:
        return None
    for node in ast.parse(archive.read(init).decode("utf-8")).body:
        if (isinstance(node, ast.Assign) and len(node.targets) == 1
                and getattr(node.targets[0], "id", None) == "GITHUB_REPO"
                and isinstance(node.value, ast.Constant)):
            return node.value.value
    return None


def collect(repo: str, version: str, dist: Path = DIST) -> Release:
    """Les trois fichiers de dist\\, vérifiés entre eux."""
    if not REPO_RE.match(repo or ""):
        raise PublishError("Dépôt GitHub manquant ou invalide (--repo pseudo/Willow).")
    zip_name = f"Willow-{version}-win64.zip"
    zip_path, sha_path, ps1 = dist / zip_name, dist / f"{zip_name}.sha256", dist / "install.ps1"
    missing = [p.name for p in (zip_path, sha_path, ps1) if not p.is_file()]
    if missing:
        raise PublishError(f"Fichiers absents de dist : {', '.join(missing)}. "
                           "Lance d'abord tools\\release.py.")
    digest = sha256(zip_path)
    if sha_path.read_text(encoding="ascii").split()[:2] != [digest, zip_name]:
        raise PublishError("Le .sha256 ne correspond pas au zip : relance tools\\release.py.")
    script = ps1.read_text(encoding="ascii")
    url = f"https://github.com/{repo}/releases/download/v{version}/{zip_name}"
    if f"'{url}'" not in script or f"'{digest}'" not in script:
        raise PublishError("install.ps1 ne pointe pas vers ce zip ou ce dépôt : "
                           "relance tools\\release.py --repo " + repo)
    with zipfile.ZipFile(zip_path) as archive:
        manifest = json.loads(archive.read(f"Willow-{version}/willow.json"))
        if manifest.get("version") != version:
            raise PublishError("La version du zip ne correspond pas à celle de Willow.")
        if repo_in_bundle(archive) != repo:
            raise PublishError(f'Le Willow du zip ne connaît pas ce dépôt : mets GITHUB_REPO = "{repo}" '
                               "dans willow/__init__.py, commite, puis relance tools\\release.py.")
    return Release(version, zip_path, sha_path, ps1, digest)


def git_exe() -> str:
    """git, même quand il n'est pas dans le PATH (installation par utilisateur)."""
    found = shutil.which("git")
    if found:
        return found
    local = Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Git" / "cmd" / "git.exe"
    if local.is_file():
        return str(local)
    raise PublishError("git est introuvable.")


def git(*args: str) -> str:
    return subprocess.run([git_exe(), *args], cwd=ROOT, capture_output=True, text=True,
                          check=True).stdout.strip()


def default_notes(repo: str, version: str) -> str:
    return (f"Willow {version} pour Windows 10 et 11 (64 bits).\n\n"
            "Installation, dans PowerShell :\n\n"
            "```powershell\n"
            f"irm https://github.com/{repo}/releases/latest/download/install.ps1 | iex\n"
            "```\n\n"
            "Ou télécharger le zip, le débloquer (clic droit > Propriétés > Débloquer), "
            "le décompresser et lancer « Installer Willow.cmd ». "
            f"Guide complet : https://github.com/{repo}/blob/main/docs/installation.md\n\n"
            "Une version déjà installée propose elle-même la mise à jour.\n")


class GitHub:
    """Les quelques appels à l'API REST dont la publication a besoin."""

    def __init__(self, token: str, opener: Callable[..., Any] | None = None):
        self._token = token
        self._opener = opener

    def call(self, method: str, url: str, body: Any = None, data=None,
             content_type: str = "application/json", length: int | None = None,
             timeout: float = TIMEOUT) -> tuple[int, Any]:
        if not url.startswith(("https://api.github.com/", "https://uploads.github.com/")):
            raise PublishError("Adresse inattendue : publication annulée.")
        if body is not None:
            data = json.dumps(body).encode("utf-8")
        headers = {"Authorization": f"Bearer {self._token}",
                   "Accept": "application/vnd.github+json",
                   "X-GitHub-Api-Version": "2022-11-28",
                   "User-Agent": "Willow-publisher"}
        if data is not None:
            headers["Content-Type"] = content_type
            headers["Content-Length"] = str(length if length is not None else len(data))
        request = urllib.request.Request(url, data=data, method=method, headers=headers)
        opener = self._opener or urllib.request.urlopen
        try:
            with opener(request, timeout=timeout) as response:
                raw = response.read()
                return response.status, json.loads(raw) if raw else None
        except urllib.error.HTTPError as error:
            if error.code == 401:
                raise PublishError("GitHub ne reconnaît pas le jeton (401) : il est mal collé, "
                                   "expiré ou supprimé.") from None
            if error.code == 403:
                try:
                    detail = str(json.loads(error.read() or b"{}").get("message", ""))[:200]
                except ValueError:
                    detail = ""
                raise PublishError("GitHub refuse l'accès (403) : le jeton doit viser le dépôt "
                                   "Willow avec « Contents : Read and write »."
                                   + (f" Réponse de GitHub : {detail}" if detail else "")) from None
            return error.code, None
        except urllib.error.URLError:
            raise PublishError("GitHub est injoignable : vérifie la connexion.") from None


def check_remote(api: GitHub, repo: str, release: Release, head: str) -> None:
    status, info = api.call("GET", f"{API}/repos/{repo}")
    if status == 404:
        raise PublishError(f"Le dépôt {repo} est introuvable (ou le jeton n'y a pas accès).")
    if status != 200 or not isinstance(info, dict):
        raise PublishError(f"Réponse inattendue de GitHub ({status}).")
    if info.get("private"):
        raise PublishError("Le dépôt est privé : l'installation en une ligne et les mises à jour "
                           "ont besoin d'un dépôt public.")
    status, _ = api.call("GET", f"{API}/repos/{repo}/commits/{head}")
    if status != 200:
        raise PublishError("Le commit courant n'est pas sur GitHub : fais d'abord git push.")
    status, _ = api.call("GET", f"{API}/repos/{repo}/releases/tags/{release.tag}")
    if status != 404:
        raise PublishError(f"La version {release.tag} existe déjà sur GitHub.")


def publish(api: GitHub, repo: str, release: Release, head: str, notes: str,
            say: Callable[[str], None] = print) -> str:
    """Brouillon, fichiers, puis publication. Renvoie l'adresse de la version."""
    status, created = api.call("POST", f"{API}/repos/{repo}/releases", body={
        "tag_name": release.tag, "target_commitish": head, "name": f"Willow {release.version}",
        "body": notes, "draft": True, "prerelease": False})
    if status != 201 or not isinstance(created, dict):
        raise PublishError(f"GitHub n'a pas créé la version ({status}).")
    release_id = created["id"]
    upload = created["upload_url"].split("{", 1)[0]
    try:
        for path, content_type in release.files:
            say(f"Envoi de {path.name} ({path.stat().st_size / 1e6:.1f} Mo)...")
            with path.open("rb") as handle:
                status, asset = api.call("POST", f"{upload}?name={path.name}", data=handle,
                                         content_type=content_type, length=path.stat().st_size,
                                         timeout=UPLOAD_TIMEOUT)
            if status != 201 or not isinstance(asset, dict) or asset.get("size") != path.stat().st_size:
                raise PublishError(f"L'envoi de {path.name} a échoué ({status}).")
        status, published = api.call("PATCH", f"{API}/repos/{repo}/releases/{release_id}",
                                     body={"draft": False, "make_latest": "true"})
        if status != 200 or not isinstance(published, dict):
            raise PublishError(f"GitHub n'a pas rendu la version publique ({status}).")
    except BaseException:
        try:
            api.call("DELETE", f"{API}/repos/{repo}/releases/{release_id}")
        except PublishError:
            say("Le brouillon n'a pas pu être supprimé : efface-le sur la page Releases du dépôt.")
        raise
    return published.get("html_url", f"https://github.com/{repo}/releases/tag/{release.tag}")


def main(argv: list[str] | None = None) -> int:
    sys.path.insert(0, str(ROOT))
    from willow import GITHUB_REPO, __version__

    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--repo", default=GITHUB_REPO, help="dépôt GitHub public, pseudo/Willow")
    parser.add_argument("--notes", type=Path, help="notes de version (Markdown)")
    parser.add_argument("--yes", action="store_true", help="ne pas demander confirmation")
    args = parser.parse_args(argv)
    try:
        release = collect(args.repo, __version__)
        if git("status", "--porcelain"):
            raise PublishError("Le dossier git a des changements non commités.")
        head = git("rev-parse", "HEAD")
        token = os.environ.get("GITHUB_TOKEN", "").strip()
        if not token:
            raise PublishError("Jeton absent : $env:GITHUB_TOKEN = \"...\" (voir l'aide en tête du script).")
        api = GitHub(token)
        check_remote(api, args.repo, release, head)
        notes = args.notes.read_text(encoding="utf-8") if args.notes else default_notes(args.repo, release.version)
        print(f"Dépôt     : https://github.com/{args.repo} (public)")
        print(f"Version   : {release.tag}, sur le commit {head[:10]}")
        for path, _ in release.files:
            print(f"Fichier   : {path.name} ({path.stat().st_size / 1e6:.1f} Mo)")
        print(f"Empreinte : {release.digest}")
        if not args.yes and input("Publier cette version ? Tape oui : ").strip().lower() != "oui":
            print("Rien n'a été publié.")
            return 1
        url = publish(api, args.repo, release, head, notes)
    except PublishError as error:
        print(f"Publication impossible : {error}", file=sys.stderr)
        return 2
    print(f"Publié : {url}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
