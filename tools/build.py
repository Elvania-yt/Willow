"""Construit le paquet de Willow (V3) : un dossier prêt à installer.

    .venv\\Scripts\\python.exe tools\\build.py

Résultat : build\\Willow-<version>\\
    python\\                Python embarqué officiel (pythonw.exe signé par la PSF)
    python\\Lib\\site-packages\\  dépendances, copiées depuis .venv (versions testées)
    app\\willow\\           le code de Willow

Pourquoi pas PyInstaller : le Contrôle intelligent des applications bloque les
exe non signés (voir docs/decisions/v3-installation.md). Ici, le seul exe lancé est celui
de Python, signé.

Le script n'accède au réseau que pour télécharger le Python embarqué, une fois
(gardé dans build\\cache), et vérifie son empreinte et sa signature.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.metadata as md
import json
import platform
import re
import shutil
import subprocess
import sys
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BUILD = ROOT / "build"
CACHE = BUILD / "cache"

# Python embarqué : même version que l'environnement de développement (les
# modules compilés en dépendent). Empreintes recopiées de python.org.
EMBED_SHA256 = {
    "3.14.7": "d297e5ff019966817ad8502465176139f2d3d840fa4ed84b13bed399a6ab1f15",
}
EMBED_URL = "https://www.python.org/ftp/python/{v}/python-{v}-embed-amd64.zip"
SIGNER = "Python Software Foundation"

# Dépendances de Willow (pyproject.toml), sans les outils de développement.
ROOTS = ["PySide6-Essentials", "PySide6-Fluent-Widgets", "rapidfuzz", "pycaw",
         "screen-brightness-control", "pywin32", "numpy", "sounddevice", "onnxruntime",
         "onnx-asr", "piper-tts"]
# Tirés par PySide6-Fluent-Widgets mais inutiles à Willow (≈ 460 Mo) : Willow
# n'utilise que Core, Gui, Network, Svg, SvgWidgets, Widgets et Xml.
SKIP_DISTS = {"pyside6", "pyside6-addons", "pyside6-webengine", "pyside6-pdf"}

# PySide6 : modules Qt gardés (relevé des DLL chargées, toutes fenêtres ouvertes).
QT_MODULES = ("Core", "Gui", "Network", "Svg", "SvgWidgets", "Widgets", "Xml")
QT_SKIP_DIRS = {"qml", "translations", "metatypes", "include", "typesystems", "glue",
                "scripts", "sboms", "doc", "resources", "lib"}
QT_SKIP_PLUGINS = {"qmltooling", "designer", "sqldrivers", "tls", "networkinformation",
                   "generic", "position", "sensors", "multimedia", "help", "printsupport",
                   "renderers", "scenegraph", "qmllint", "assetimporters", "sceneparsers",
                   "geometryloaders", "canbus", "texttospeech", "webview",
                   "platforminputcontexts", "vectorimageformats"}  # Qt Quick : absent
QT_SKIP_PLUGIN_FILES = {"qpdf.dll"}  # demande Qt Pdf : absent

# Jamais utilisé par Willow, et aux chemins très longs (limite Windows de 260
# caractères : le paquet s'installe sous %LOCALAPPDATA%\Programs\Willow\versions\…).
SKIP_PREFIXES = ("onnxruntime/tools/", "onnxruntime/transformers/", "onnxruntime/quantization/",
                 "win32/Demos/", "pythonwin/pywin/Demos/", "win32comext/axscript/Demos/")
# Dossiers de tests des bibliothèques (jamais importés par Willow).
TEST_DIR_PACKAGES = {"numpy", "onnxruntime", "win32", "win32com", "win32comext", "pythonwin",
                     "comtypes", "rapidfuzz", "psutil", "pycparser", "cffi"}
MAX_RELATIVE_PATH = 120  # caractères, à l'intérieur du paquet


def norm(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


# --- Python embarqué ---------------------------------------------------------------


def embedded_zip(version: str) -> Path:
    if version not in EMBED_SHA256:
        sys.exit(f"Pas d'empreinte connue pour Python {version} : ajoute-la dans EMBED_SHA256.")
    path = CACHE / f"python-{version}-embed-amd64.zip"
    if not path.exists():
        CACHE.mkdir(parents=True, exist_ok=True)
        print(f"Téléchargement de Python {version} embarqué…")
        with urllib.request.urlopen(EMBED_URL.format(v=version), timeout=60) as response:
            path.write_bytes(response.read())
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    if digest != EMBED_SHA256[version]:
        path.unlink()
        sys.exit("Empreinte du Python embarqué incorrecte : fichier supprimé.")
    return path


def signer_of(path: Path) -> str:
    """Signataire Authenticode valide d'un exe, ou ""."""
    script = (f"$s = Get-AuthenticodeSignature -LiteralPath '{path}'; "
              "if ($s.Status -eq 'Valid') { $s.SignerCertificate.Subject }")
    out = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", script],
                         capture_output=True, text=True, timeout=60)
    return out.stdout.strip()


def write_pth(python_dir: Path) -> None:
    """Chemins de recherche : bibliothèque standard, dépendances, code de Willow.

    « import site » fait lire les .pth (pywin32 en a besoin)."""
    pth = next(python_dir.glob("python3*._pth"))
    stdlib = next(python_dir.glob("python3*.zip")).name
    pth.write_text("\n".join([stdlib, ".", r"Lib\site-packages", r"..\app", "import site", ""]),
                   encoding="utf-8")


# --- Dépendances --------------------------------------------------------------------


def runtime_dists() -> dict[str, md.Distribution]:
    seen: dict[str, md.Distribution] = {}

    def walk(name: str) -> None:
        key = norm(name)
        if key in seen or key in SKIP_DISTS:
            return
        try:
            dist = md.distribution(name)
        except md.PackageNotFoundError:
            return  # dépendance d'une autre plateforme ou d'une vieille version de Python
        seen[key] = dist
        for requirement in dist.requires or []:
            if "extra ==" in requirement:
                continue
            walk(re.split(r"[ ;<>=!~\[(]", requirement.strip(), maxsplit=1)[0])

    for root in ROOTS:
        walk(root)
    return seen


def keep_file(rel: str) -> bool:
    """Faut-il copier ce fichier (chemin relatif à site-packages) ?"""
    parts = rel.split("/")
    if rel.startswith("../") or "__pycache__" in parts or rel.startswith(SKIP_PREFIXES):
        return False
    if parts[0] in TEST_DIR_PACKAGES and ({"tests", "test"} & set(parts[1:-1])):
        return False
    if parts[0] != "PySide6" or len(parts) == 1:
        return True
    if len(parts) == 2:  # racine de PySide6
        name = parts[1]
        qt = re.match(r"(?:Qt6(\w+)\.dll|Qt(\w+)\.(?:pyd|pyi))$", name)
        if qt:
            return (qt.group(1) or qt.group(2)) in QT_MODULES and not name.endswith(".pyi")
        return not name.endswith(".exe")  # designer, linguist… : outils de développement
    if parts[1] in QT_SKIP_DIRS:
        return False
    if parts[1] == "plugins" and len(parts) > 3 and (parts[2] in QT_SKIP_PLUGINS
                                                     or parts[-1] in QT_SKIP_PLUGIN_FILES):
        return False
    return True


def copy_dists(dists: dict[str, md.Distribution], target: Path) -> tuple[int, int]:
    copied = skipped = 0
    for dist in dists.values():
        base = Path(dist.locate_file(""))
        for file in dist.files or []:
            rel = str(file).replace("\\", "/")
            if not keep_file(rel):
                skipped += 1
                continue
            source = base / file
            if not source.is_file():
                continue
            destination = target / rel
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, destination)
            copied += 1
    return copied, skipped


# --- Assemblage ---------------------------------------------------------------------


def folder_size(path: Path) -> int:
    return sum(f.stat().st_size for f in path.rglob("*") if f.is_file())


def build(out: Path | None = None) -> Path:
    sys.path.insert(0, str(ROOT))
    from willow import __version__

    version = platform.python_version()
    out = out or BUILD / f"Willow-{__version__}"
    if out.exists():
        shutil.rmtree(out)
    python_dir, app_dir = out / "python", out / "app"

    with zipfile.ZipFile(embedded_zip(version)) as archive:
        archive.extractall(python_dir)
    for exe in ("python.exe", "pythonw.exe"):
        if SIGNER not in signer_of(python_dir / exe):
            sys.exit(f"{exe} n'est pas signé par la {SIGNER} : arrêt.")
    write_pth(python_dir)

    copied, skipped = copy_dists(runtime_dists(), python_dir / "Lib" / "site-packages")
    shutil.copytree(ROOT / "willow", app_dir / "willow",
                    ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))

    # Précompilation : démarrage plus rapide, et rien à écrire au premier lancement.
    subprocess.run([str(python_dir / "python.exe"), "-W", "ignore", "-m", "compileall", "-q",
                    "-j", "0",
                    str(app_dir), str(python_dir / "Lib" / "site-packages")], check=False)

    longest = max((str(p.relative_to(out)) for p in out.rglob("*")), key=len)
    if len(longest) > MAX_RELATIVE_PATH:
        sys.exit(f"Chemin trop long dans le paquet ({len(longest)} caractères) : {longest}")

    manifest = {"name": "Willow", "version": __version__, "python": version}
    (out / "willow.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print(f"Paquet : {out}")
    print(f"  {copied} fichiers de dépendances copiés, {skipped} laissés de côté")
    print(f"  taille : {folder_size(out) / 1e6:.0f} Mo")
    return out


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", type=Path, help="dossier de sortie (défaut : build\\Willow-<version>)")
    args = parser.parse_args()
    build(args.out)


if __name__ == "__main__":
    main()
