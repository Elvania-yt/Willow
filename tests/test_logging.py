import logging
import sys
import threading

from willow import __version__
from willow.core.logging_setup import setup_logging


def _read(path):
    for handler in logging.getLogger().handlers:
        handler.flush()
    return path.read_text(encoding="utf-8")


def test_log_file_contains_version(isolated_data_dir):
    log_file = setup_logging(console=False)
    logging.getLogger("willow.test").info("bonjour")
    assert log_file == isolated_data_dir / "logs" / "willow.log"
    content = _read(log_file)
    assert "bonjour" in content
    assert f"v{__version__}" in content


def test_setup_twice_does_not_duplicate_lines():
    setup_logging(console=False)
    log_file = setup_logging(console=False)
    logging.getLogger("willow.test").info("une seule fois")
    assert _read(log_file).count("une seule fois") == 1


def test_uncaught_exception_is_logged():
    log_file = setup_logging(console=False)
    try:
        raise RuntimeError("boum")
    except RuntimeError:
        sys.excepthook(*sys.exc_info())
    content = _read(log_file)
    assert "Exception non attrapée" in content
    assert "RuntimeError: boum" in content


def test_uncaught_exception_in_thread_is_logged():
    log_file = setup_logging(console=False)

    def crash():
        raise ValueError("plantage du thread")

    thread = threading.Thread(target=crash, name="thread-test")
    thread.start()
    thread.join()
    content = _read(log_file)
    assert "thread-test" in content
    assert "ValueError: plantage du thread" in content
