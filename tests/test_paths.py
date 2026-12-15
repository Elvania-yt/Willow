from pathlib import Path

from willow.core import paths


def test_data_dir_uses_override_and_is_created(isolated_data_dir):
    assert not isolated_data_dir.exists()
    assert paths.data_dir() == isolated_data_dir
    assert isolated_data_dir.is_dir()


def test_logs_dir_is_inside_data_dir(isolated_data_dir):
    logs = paths.logs_dir()
    assert logs == isolated_data_dir / "logs"
    assert logs.is_dir()


def test_default_location_is_appdata_willow(monkeypatch, tmp_path):
    monkeypatch.delenv(paths.ENV_OVERRIDE)
    monkeypatch.setenv("APPDATA", str(tmp_path))
    assert paths.data_dir() == Path(tmp_path) / "Willow"
