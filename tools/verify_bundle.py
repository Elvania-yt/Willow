"""Vérifie un paquet construit par build.py : toute la suite de tests, lancée par
le Python du paquet, avec ses seules dépendances.

    .venv\\Scripts\\python.exe tools\\verify_bundle.py [build\\Willow-<version>]

Le paquet n'est pas modifié : on travaille sur une copie à laquelle on ajoute
pytest. Une dépendance retirée à tort (PySide6 allégé…) fait échouer un test.
"""

from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from build import BUILD, ROOT, copy_dists, md, norm  # noqa: E402

TEST_ROOTS = ["pytest"]


def test_dists() -> dict:
    seen = {}

    def walk(name: str) -> None:
        key = norm(name)
        if key in seen:
            return
        try:
            dist = md.distribution(name)
        except md.PackageNotFoundError:
            return
        seen[key] = dist
        for requirement in dist.requires or []:
            if "extra ==" not in requirement:
                walk(requirement.replace(";", " ").split()[0].split("<")[0].split(">")[0]
                     .split("=")[0].split("!")[0].split("~")[0])

    for root in TEST_ROOTS:
        walk(root)
    return seen


def main() -> int:
    sys.path.insert(0, str(ROOT))
    from willow import __version__

    bundle = Path(sys.argv[1]) if len(sys.argv) > 1 else BUILD / f"Willow-{__version__}"
    copy = BUILD / f"verify-{bundle.name}"
    if copy.exists():
        shutil.rmtree(copy)
    shutil.copytree(bundle, copy)
    site = copy / "python" / "Lib" / "site-packages"
    copy_dists(test_dists(), site)
    # QtTest ne sert qu'aux tests : absent du paquet, ajouté à la copie.
    pyside = Path(md.distribution("PySide6-Essentials").locate_file("PySide6"))
    for name in ("QtTest.pyd", "Qt6Test.dll"):
        shutil.copy2(pyside / name, site / "PySide6" / name)
    python = copy / "python" / "python.exe"
    command = [str(python), "-m", "pytest", "-q", "-p", "no:cacheprovider", *sys.argv[2:]]
    result = subprocess.run(command, cwd=ROOT)
    shutil.rmtree(copy, ignore_errors=True)
    return result.returncode


if __name__ == "__main__":
    sys.exit(main())
