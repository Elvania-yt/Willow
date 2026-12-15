"""Configuration commune des tests : jamais de vraies données touchées."""

import logging
import sys
import threading

import pytest

from willow.core.paths import ENV_OVERRIDE


@pytest.fixture(autouse=True)
def isolated_data_dir(tmp_path, monkeypatch):
    """Chaque test travaille dans un dossier temporaire, pas dans %APPDATA%."""
    data = tmp_path / "WillowData"
    monkeypatch.setenv(ENV_OVERRIDE, str(data))
    return data


@pytest.fixture(autouse=True)
def restore_logging_and_hooks():
    """Retire les handlers et hooks posés par setup_logging après chaque test."""
    root = logging.getLogger()
    handlers_before = list(root.handlers)
    level_before = root.level
    excepthook, thread_excepthook = sys.excepthook, threading.excepthook
    yield
    for handler in list(root.handlers):
        if handler not in handlers_before:
            root.removeHandler(handler)
            handler.close()
    root.setLevel(level_before)
    sys.excepthook, threading.excepthook = excepthook, thread_excepthook
