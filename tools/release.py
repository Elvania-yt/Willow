"""Prépare une version à publier (V3) : zip, empreinte et installeur PowerShell.

    .venv\\Scripts\\python.exe tools\\release.py [--repo pseudo/Willow] [--no-build]

Résultat dans dist\\ :
    Willow-<version>-win64.zip          le paquet (tools\\build.py) + « Installer Willow.cmd »
    Willow-<version>-win64.zip.sha256   son empreinte
    install.ps1                         installation en une ligne :
        irm https://github.com/<dépôt>/releases/latest/download/install.ps1 | iex

install.ps1 contient l'adresse exacte du zip et son empreinte : il refuse un
fichier abîmé ou modifié. Un fichier téléchargé par PowerShell n'a pas la
marque « vient d'Internet », que le Contrôle intelligent des applications
traite avec méfiance.

Rien n'est publié ici : la publication sur GitHub est l'étape suivante.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from build import BUILD, ROOT, build  # noqa: E402

DIST = ROOT / "dist"
CMD_NAME = "Installer Willow.cmd"
CMD = ('@echo off\r\n'
       'rem Installe Willow depuis ce dossier (voir docs\\installation.md).\r\n'
       'start "" "%~dp0python\\pythonw.exe" -m willow --install\r\n')

# Texte en ASCII : PowerShell 5.1 lit mal les accents d'un script reçu par « irm | iex ».
INSTALL_PS1 = r"""# Installe Willow {version}.
#   irm https://github.com/{repo}/releases/latest/download/install.ps1 | iex
# Telecharge le zip de la version, verifie son empreinte, puis lance
# l'installation de Willow (sans droits administrateur).
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12

$version = '{version}'
$url = 'https://github.com/{repo}/releases/download/v{version}/{zip}'
$expected = '{sha256}'

$work = Join-Path $env:TEMP ('Willow-' + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $work | Out-Null
try {{
    $zip = Join-Path $work '{zip}'
    if ($env:WILLOW_ZIP) {{
        Copy-Item -LiteralPath $env:WILLOW_ZIP -Destination $zip
    }} else {{
        Write-Host "Willow $version : telechargement (environ {size_mb} Mo)..."
        Invoke-WebRequest -Uri $url -OutFile $zip -UseBasicParsing
    }}
    $actual = (Get-FileHash -LiteralPath $zip -Algorithm SHA256).Hash.ToLower()
    if ($actual -ne $expected) {{
        throw 'Le fichier telecharge est abime ou a ete modifie : installation annulee.'
    }}
    Write-Host 'Decompression...'
    Expand-Archive -LiteralPath $zip -DestinationPath $work
    $pythonw = Join-Path $work '{top}\python\pythonw.exe'
    if ($env:WILLOW_INSTALL_DRYRUN) {{
        Write-Host "PRET $pythonw"
        return
    }}
    Write-Host 'Installation...'
    # Pas de -Wait : il attendrait aussi le Willow que l'installeur vient de lancer.
    $process = Start-Process -FilePath $pythonw -ArgumentList '-m', 'willow', '--install' -PassThru
    $null = $process.Handle  # sans quoi ExitCode reste vide
    $process.WaitForExit()
    if ($process.ExitCode -eq 0) {{
        Write-Host 'Termine.'
    }} else {{
        Write-Host "L'installation n'a pas abouti : relance la meme ligne pour reessayer."
    }}
}} finally {{
    Remove-Item -LiteralPath $work -Recurse -Force -ErrorAction SilentlyContinue
}}
"""


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def make_zip(bundle: Path, zip_path: Path) -> None:
    """Le paquet dans un dossier Willow-<version>, avec le .cmd d'installation."""
    top = bundle.name
    zip_path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
        for file in sorted(bundle.rglob("*")):
            if file.is_file():
                archive.write(file, f"{top}/{file.relative_to(bundle).as_posix()}")
        archive.writestr(f"{top}/{CMD_NAME}", CMD)


def install_script(version: str, repo: str, zip_name: str, digest: str, size: int,
                   top: str) -> str:
    return INSTALL_PS1.format(version=version, repo=repo, zip=zip_name, sha256=digest,
                              size_mb=max(1, round(size / 1e6)), top=top)


def release(repo: str, rebuild: bool = True, out: Path = DIST) -> dict[str, Path]:
    sys.path.insert(0, str(ROOT))
    from willow import __version__

    if not repo or "/" not in repo:
        sys.exit("Dépôt GitHub manquant (--repo pseudo/Willow, ou GITHUB_REPO dans willow/__init__.py).")
    bundle = build() if rebuild else BUILD / f"Willow-{__version__}"
    # La version vient du paquet lui-même : zip, dossier et install.ps1 concordent.
    version = json.loads((bundle / "willow.json").read_text(encoding="utf-8"))["version"]
    zip_name = f"Willow-{version}-win64.zip"
    zip_path = out / zip_name
    make_zip(bundle, zip_path)
    digest = sha256(zip_path)
    sha_path = out / f"{zip_name}.sha256"
    sha_path.write_text(f"{digest}  {zip_name}\n", encoding="ascii")
    ps1_path = out / "install.ps1"
    ps1_path.write_text(install_script(version, repo, zip_name, digest,
                                       zip_path.stat().st_size, bundle.name), encoding="ascii")
    print(f"Version {version} prête dans {out} ({zip_path.stat().st_size / 1e6:.0f} Mo)")
    return {"zip": zip_path, "sha256": sha_path, "install": ps1_path}


def main() -> None:
    sys.path.insert(0, str(ROOT))
    from willow import GITHUB_REPO

    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--repo", default=GITHUB_REPO, help="dépôt GitHub public, pseudo/Willow")
    parser.add_argument("--no-build", action="store_true", help="réutiliser build\\Willow-<version>")
    args = parser.parse_args()
    release(args.repo, rebuild=not args.no_build)


if __name__ == "__main__":
    main()
