"""V3 étape 1 : construction du paquet (tools/build.py), sans réseau."""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import build  # noqa: E402


@pytest.mark.parametrize("rel, kept", [
    ("numpy/__init__.py", True),
    ("numpy-2.5.5.dist-info/RECORD", True),
    ("numpy/__pycache__/x.cpython-314.pyc", False),
    ("../../Scripts/f2py.exe", False),
    ("PySide6/__init__.py", True),
    ("PySide6/Qt6Core.dll", True),
    ("PySide6/QtWidgets.pyd", True),
    ("PySide6/QtWidgets.pyi", False),
    ("PySide6/Qt6Quick.dll", False),
    ("PySide6/QtQml.pyd", False),
    ("PySide6/designer.exe", False),
    ("PySide6/msvcp140.dll", True),
    ("PySide6/opengl32sw.dll", True),
    ("PySide6/qml/QtQuick/qmldir", False),
    ("PySide6/translations/qtbase_fr.qm", False),
    ("PySide6/plugins/platforms/qwindows.dll", True),
    ("PySide6/plugins/styles/qmodernwindowsstyle.dll", True),
    ("PySide6/plugins/imageformats/qsvg.dll", True),
    ("PySide6/plugins/imageformats/qpdf.dll", False),
    ("PySide6/plugins/platforminputcontexts/qtvirtualkeyboardplugin.dll", False),
    ("PySide6/plugins/qmltooling/x.dll", False),
    ("onnxruntime/tools/ort_format_model/x.py", False),
    ("onnxruntime/capi/onnxruntime_pybind11_state.pyd", True),
    ("numpy/_core/tests/test_x.py", False),
    ("numpy/testing/__init__.py", True),
    ("win32comext/axscript/test/leakTest.py", False),
    ("comtypes/test/test_x.py", False),
])
def test_keep_file(rel, kept):
    assert build.keep_file(rel) is kept


def test_runtime_dists_skip_unused_qt():
    names = set(build.runtime_dists())
    assert {"pyside6-essentials", "pywin32", "onnxruntime", "numpy", "piper-tts"} <= names
    assert not names & build.SKIP_DISTS
    assert "pytest" not in names


def test_pth_reads_dependencies_and_app(tmp_path):
    (tmp_path / "python314._pth").write_text("python314.zip\n.\n#import site\n")
    (tmp_path / "python314.zip").write_bytes(b"")
    build.write_pth(tmp_path)
    assert (tmp_path / "python314._pth").read_text().splitlines() == [
        "python314.zip", ".", r"Lib\site-packages", r"..\app", "import site"]


def test_embedded_python_hash_is_pinned_for_this_python():
    import platform

    assert platform.python_version() in build.EMBED_SHA256
