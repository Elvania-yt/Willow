"""V3 étape 3 : zip, empreinte et installeur PowerShell (sans réseau ni installation)."""

import hashlib
import json
import sys
import zipfile
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import release  # noqa: E402


@pytest.fixture
def bundle(tmp_path):
    root = tmp_path / "Willow-3.0.0"
    (root / "python").mkdir(parents=True)
    (root / "python" / "pythonw.exe").write_bytes(b"MZ")
    (root / "app" / "willow").mkdir(parents=True)
    (root / "app" / "willow" / "__init__.py").write_text('__version__ = "3.0.0"')
    (root / "willow.json").write_text(json.dumps({"name": "Willow", "version": "3.0.0"}))
    return root


def test_zip_has_one_top_folder_and_the_cmd(bundle, tmp_path):
    zip_path = tmp_path / "out" / "Willow-3.0.0-win64.zip"
    release.make_zip(bundle, zip_path)
    with zipfile.ZipFile(zip_path) as archive:
        names = archive.namelist()
        cmd = archive.read("Willow-3.0.0/Installer Willow.cmd").decode()
    assert all(n.startswith("Willow-3.0.0/") for n in names)
    assert "Willow-3.0.0/python/pythonw.exe" in names and "Willow-3.0.0/willow.json" in names
    assert '"%~dp0python\\pythonw.exe" -m willow --install' in cmd and "\r\n" in cmd


def test_sha256(tmp_path):
    file = tmp_path / "f.bin"
    file.write_bytes(b"x" * 3_000_000)
    assert release.sha256(file) == hashlib.sha256(b"x" * 3_000_000).hexdigest()


def test_install_script():
    text = release.install_script("3.0.0", "pseudo/Willow", "Willow-3.0.0-win64.zip",
                                  "ab" * 32, 126_000_000, "Willow-3.0.0")
    assert text.isascii()  # lu correctement par PowerShell 5.1 via « irm | iex »
    assert ("$url = 'https://github.com/pseudo/Willow/releases/download/v3.0.0/"
            "Willow-3.0.0-win64.zip'") in text
    assert f"$expected = '{'ab' * 32}'" in text
    assert "Get-FileHash" in text and "-ne $expected" in text
    assert "Willow-3.0.0\\python\\pythonw.exe" in text
    assert "'-m', 'willow', '--install'" in text
    # -Wait attendrait la fermeture de Willow, lancé par l'installeur (2.9.0).
    assert "-PassThru" in text and "$process.WaitForExit()" in text
    assert not any("Start-Process" in line and "-Wait" in line for line in text.splitlines())
    assert "environ 126 Mo" in text
    assert "{version}" not in text and "{repo}" not in text and "{top}" not in text


def test_release_needs_a_repo():
    with pytest.raises(SystemExit):
        release.release("", rebuild=False)


def test_release_writes_three_files(bundle, tmp_path, monkeypatch):
    monkeypatch.setattr(release, "build", lambda: bundle)
    files = release.release("pseudo/Willow", rebuild=True, out=tmp_path / "dist")
    assert files["zip"].name == "Willow-3.0.0-win64.zip"  # version lue dans le paquet
    digest = release.sha256(files["zip"])
    assert files["sha256"].read_text() == f"{digest}  {files['zip'].name}\n"
    assert digest in files["install"].read_text()


def test_guide_explains_both_ways():
    guide = (release.ROOT / "docs" / "installation.md").read_text(encoding="utf-8")
    assert "install.ps1 | iex" in guide and "Débloquer" in guide and "Installer Willow.cmd" in guide
    assert "Désinstaller" in guide and "Mettre à jour" in guide
