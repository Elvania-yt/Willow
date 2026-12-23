"""Installation de Willow sur le PC (V3), sans droits administrateur.

Disposition, dans %LOCALAPPDATA%\\Programs\\Willow :
    versions\\<version>\\     un paquet complet (python\\ + app\\), voir tools\\build.py
    current\\                jonction vers la version en service
    willow.ico              icône du menu Démarrer et de « Applications installées »

Le raccourci du menu Démarrer, l'entrée « Applications installées » et le
démarrage avec Windows passent tous par current\\python\\pythonw.exe : une mise
à jour ne change que la jonction.

Willow n'écrit rien dans les dossiers de l'utilisateur (Documents, Bureau…),
sauf le raccourci du bureau si on coche la case à l'installation (décochée par
défaut). Son emplacement est noté dans desktop-shortcut.txt pour que la
désinstallation retire ce fichier-là, et aucun autre. Le journal ne contient
aucun chemin.
"""

from __future__ import annotations

import json
import logging
import os
import shutil
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path

log = logging.getLogger("willow.install")

APP_NAME = "Willow"
MANIFEST = "willow.json"
UNINSTALL_KEY = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\Willow"
DESKTOP_MARKER = "desktop-shortcut.txt"
KEEP_VERSIONS = 2  # la version en service et la précédente (retour arrière)


class InstallError(Exception):
    """Échec d'installation ; le message est une clé de texte."""


# --- Paquet -------------------------------------------------------------------------


def bundle_dir(module_file: str = __file__) -> Path | None:
    """Le paquet dont vient le code en cours d'exécution, ou None (développement)."""
    # <paquet>\app\willow\core\install.py : le paquet est 4 niveaux au-dessus.
    here = Path(module_file).resolve().parents[3]
    if (here / MANIFEST).is_file() and (here / "python" / "pythonw.exe").is_file():
        return here
    return None


def read_manifest(bundle: Path) -> dict:
    try:
        data = json.loads((bundle / MANIFEST).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise InstallError("install.error.bundle") from None
    if not isinstance(data, dict) or not isinstance(data.get("version"), str):
        raise InstallError("install.error.bundle")
    return data


# --- Emplacements -------------------------------------------------------------------


@dataclass(frozen=True)
class Layout:
    root: Path  # %LOCALAPPDATA%\Programs\Willow
    start_menu: Path  # dossier « Programmes » du menu Démarrer
    desktop: Path | None = None  # bureau de l'utilisateur (raccourci facultatif)

    @classmethod
    def default(cls) -> Layout:
        local = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
        roaming = os.environ.get("APPDATA") or str(Path.home() / "AppData" / "Roaming")
        return cls(Path(local) / "Programs" / APP_NAME,
                   Path(roaming) / "Microsoft" / "Windows" / "Start Menu" / "Programs",
                   user_desktop())

    @property
    def versions(self) -> Path:
        return self.root / "versions"

    @property
    def current(self) -> Path:
        return self.root / "current"

    @property
    def pythonw(self) -> Path:
        """L'exe stable, qui suit les mises à jour."""
        return self.current / "python" / "pythonw.exe"

    @property
    def icon(self) -> Path:
        return self.root / "willow.ico"

    @property
    def shortcut(self) -> Path:
        return self.start_menu / f"{APP_NAME}.lnk"

    @property
    def desktop_marker(self) -> Path:
        return self.root / DESKTOP_MARKER

    def is_installed(self) -> bool:
        return self.pythonw.is_file()

    def contains(self, path: Path) -> bool:
        try:
            path.resolve().relative_to(self.versions.resolve())
            return True
        except ValueError:
            return False

    def installed_version(self) -> str | None:
        try:
            return read_manifest(self.current)["version"]
        except InstallError:
            return None


def user_desktop() -> Path | None:
    """Le vrai bureau, même déplacé dans OneDrive. None s'il est introuvable."""
    try:
        from win32com.shell import shell, shellcon

        return Path(shell.SHGetFolderPath(0, shellcon.CSIDL_DESKTOPDIRECTORY, None, 0))
    except Exception:
        return None


def launch_args(pythonw: Path) -> list[str]:
    return [str(pythonw), "-m", "willow"]


# --- Accès au système (remplacé dans les tests) ---------------------------------------


class System:
    """Ce qui touche à Windows : jonctions, raccourcis, registre, processus."""

    def make_junction(self, link: Path, target: Path) -> None:
        import _winapi

        _winapi.CreateJunction(str(target), str(link))

    def remove_junction(self, link: Path) -> None:
        if link.exists() or os.path.lexists(link):
            os.rmdir(link)  # retire le lien seulement, jamais la cible

    def create_shortcut(self, path: Path, target: Path, arguments: str, workdir: Path,
                        icon: Path, description: str) -> None:
        import pythoncom
        from win32com.client import Dispatch

        pythoncom.CoInitialize()
        try:
            link = Dispatch("WScript.Shell").CreateShortcut(str(path))
            link.TargetPath = str(target)
            link.Arguments = arguments
            link.WorkingDirectory = str(workdir)
            link.IconLocation = f"{icon},0"
            link.Description = description
            link.Save()
            del link  # libéré avant CoUninitialize
        finally:
            pythoncom.CoUninitialize()

    def write_uninstall_entry(self, values: dict) -> None:
        import winreg

        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, UNINSTALL_KEY) as key:
            for name, value in values.items():
                kind = winreg.REG_DWORD if isinstance(value, int) else winreg.REG_SZ
                winreg.SetValueEx(key, name, 0, kind, value)

    def delete_uninstall_entry(self) -> None:
        import winreg

        try:
            winreg.DeleteKey(winreg.HKEY_CURRENT_USER, UNINSTALL_KEY)
        except FileNotFoundError:
            pass

    def launch(self, args: list[str], cwd: Path):
        """Lance Willow installé ; renvoie le processus (pour vérifier qu'il tient)."""
        flags = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
        return subprocess.Popen(args, cwd=str(cwd), creationflags=flags, close_fds=True)

    def delete_later(self, folder: Path) -> None:
        """Efface un dossier quelques secondes après la fin de ce programme
        (ses propres fichiers sont encore ouverts jusque-là)."""
        import tempfile

        flags = subprocess.DETACHED_PROCESS | subprocess.CREATE_NO_WINDOW
        # Ligne passée telle quelle : une liste ferait échapper les guillemets en \",
        # que cmd ne comprend pas (le dossier n'était jamais effacé, 3.0.0).
        subprocess.Popen(delete_later_command(folder), creationflags=flags, close_fds=True,
                         cwd=tempfile.gettempdir())


def delete_later_command(folder: Path) -> str:
    """Ligne de cmd qui attend ~3 s, efface le dossier, et réessaie une fois s'il en reste."""
    quoted = f'"{folder}"'
    wait = "ping -n 4 127.0.0.1 > nul"
    script = (f"{wait} & rmdir /s /q {quoted} & "
              f"if exist {quoted} ({wait} & {wait} & rmdir /s /q {quoted})")
    return f'cmd.exe /d /s /c "{script}"'


# --- Installation ----------------------------------------------------------------------


def _folder_size_kb(path: Path) -> int:
    return sum(f.stat().st_size for f in path.rglob("*") if f.is_file()) // 1024


def install(bundle: Path, layout: Layout, system: System, icon: bytes,
            description: str, desktop_shortcut: bool = False) -> Path:
    """Copie le paquet dans versions\\<version>, le met en service et l'inscrit
    dans Windows. Renvoie le dossier installé. Willow doit être fermé."""
    version = read_manifest(bundle)["version"]
    target = layout.versions / version
    layout.versions.mkdir(parents=True, exist_ok=True)
    if bundle.resolve() != target.resolve():
        partial = layout.versions / f"{version}.partial"
        shutil.rmtree(partial, ignore_errors=True)
        try:
            shutil.copytree(bundle, partial)
            if target.exists():  # réinstallation de la même version
                if layout.current.exists() and layout.current.resolve() == target.resolve():
                    system.remove_junction(layout.current)
                shutil.rmtree(target)
            partial.rename(target)
        except OSError:
            shutil.rmtree(partial, ignore_errors=True)
            raise InstallError("install.error.copy") from None
    switch_to(target, layout, system)
    layout.icon.write_bytes(icon)
    register(layout, system, version, description, _folder_size_kb(target))
    if desktop_shortcut:
        add_desktop_shortcut(layout, system, description)
    prune(layout, keep=target)
    log.info("Willow %s installé", version)
    return target


def switch_to(target: Path, layout: Layout, system: System) -> None:
    """Met une version en service (jonction current)."""
    system.remove_junction(layout.current)
    system.make_junction(layout.current, target)


def register(layout: Layout, system: System, version: str, description: str,
             size_kb: int) -> None:
    layout.start_menu.mkdir(parents=True, exist_ok=True)
    system.create_shortcut(layout.shortcut, layout.pythonw, "-m willow", layout.current,
                           layout.icon, description)
    system.write_uninstall_entry({
        "DisplayName": APP_NAME,
        "DisplayVersion": version,
        "Publisher": APP_NAME,
        "DisplayIcon": str(layout.icon),
        "InstallLocation": str(layout.root),
        "UninstallString": f'"{layout.pythonw}" -m willow --uninstall',
        "InstallDate": time.strftime("%Y%m%d"),
        "EstimatedSize": size_kb,
        "NoModify": 1,
        "NoRepair": 1,
    })


def add_desktop_shortcut(layout: Layout, system: System, description: str) -> None:
    """Raccourci sur le bureau (case cochée à l'installation). Sans bureau connu,
    on n'en crée pas : l'installation n'échoue jamais pour ça."""
    if layout.desktop is None or not layout.desktop.is_dir():
        log.warning("Bureau introuvable : pas de raccourci sur le bureau")
        return
    path = layout.desktop / f"{APP_NAME}.lnk"
    try:
        system.create_shortcut(path, layout.pythonw, "-m willow", layout.current, layout.icon,
                               description)
    except Exception as exc:
        log.warning("Raccourci du bureau impossible (%s)", type(exc).__name__)
        return
    layout.desktop_marker.write_text(str(path), encoding="utf-8")
    log.info("Raccourci sur le bureau créé")


def remove_desktop_shortcut(layout: Layout) -> None:
    """Retire seulement le raccourci que Willow a créé lui-même."""
    try:
        path = Path(layout.desktop_marker.read_text(encoding="utf-8").strip())
    except OSError:
        return  # case non cochée : rien à retirer
    if path.name == f"{APP_NAME}.lnk":
        try:
            path.unlink()
        except FileNotFoundError:
            pass  # déjà supprimé par l'utilisateur
        except OSError as exc:
            log.warning("Raccourci du bureau non supprimé (%s)", type(exc).__name__)


def prune(layout: Layout, keep: Path) -> None:
    """Garde la version en service et la plus récente des autres."""
    others = [p for p in layout.versions.iterdir()
              if p.is_dir() and p.resolve() != keep.resolve()]
    others.sort(key=lambda p: p.stat().st_mtime, reverse=True)
    for old in others[KEEP_VERSIONS - 1:]:
        shutil.rmtree(old, ignore_errors=True)


def started_fine(process, wait: float, sleep=time.sleep) -> bool:
    """Faux si Willow s'est arrêté en erreur dans les premières secondes."""
    deadline = time.monotonic() + wait
    while time.monotonic() < deadline:
        code = process.poll()
        if code is not None:
            return code == 0
        sleep(0.2)
    return True


def roll_back(previous: Path, layout: Layout, system: System, description: str) -> str:
    """Remet en service la version précédente. Renvoie son numéro."""
    switch_to(previous, layout, system)
    version = read_manifest(previous)["version"]
    register(layout, system, version, description, _folder_size_kb(previous))
    log.warning("Mise à jour annulée : retour à la version %s", version)
    return version


# --- Désinstallation ----------------------------------------------------------------


def uninstall(layout: Layout, system: System, remove_autostart,
              delete_folder: bool = True) -> None:
    """Retire Willow de Windows. Le dossier d'installation est effacé juste après
    la fin de ce programme (il en fait partie). La fenêtre de désinstallation passe
    delete_folder=False et appelle delete_later à sa fermeture (fichiers encore ouverts)."""
    remove_autostart()
    try:
        layout.shortcut.unlink()
    except FileNotFoundError:
        pass
    remove_desktop_shortcut(layout)
    system.delete_uninstall_entry()
    try:
        system.remove_junction(layout.current)
    except OSError:
        pass  # encore utilisée : effacée avec le reste
    if delete_folder:
        system.delete_later(layout.root)
    log.info("Willow désinstallé")
