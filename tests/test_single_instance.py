import subprocess
import sys
import uuid
from pathlib import Path

from tests.conftest import process_events_until
from willow.core.activation import ActivationServer, notify_running_instance
from willow.core.single_instance import SingleInstance, instance_name


PROJECT_ROOT = Path(__file__).resolve().parent.parent


def _unique_name():
    return f"WillowTest-{uuid.uuid4().hex[:8]}"


def test_second_instance_is_refused():
    name = _unique_name()
    first, second = SingleInstance(name), SingleInstance(name)
    try:
        assert first.acquire()
        assert not second.acquire()
    finally:
        first.release()
        second.release()


def test_lock_is_free_again_after_release():
    name = _unique_name()
    first = SingleInstance(name)
    assert first.acquire()
    first.release()
    second = SingleInstance(name)
    try:
        assert second.acquire()
    finally:
        second.release()


def test_instance_name_depends_on_data_dir(monkeypatch, tmp_path):
    from willow.core.paths import ENV_OVERRIDE

    monkeypatch.setenv(ENV_OVERRIDE, str(tmp_path / "a"))
    name_a = instance_name()
    monkeypatch.setenv(ENV_OVERRIDE, str(tmp_path / "b"))
    assert instance_name() != name_a


def test_new_instance_can_wake_the_running_one(qapp):
    name = _unique_name()
    server = ActivationServer(name)
    received = []
    server.activated.connect(lambda: received.append(True))
    # Le client est un vrai second processus, comme une seconde instance de Willow.
    code = (
        "import sys\n"
        "from PySide6.QtCore import QCoreApplication\n"
        "from willow.core.activation import notify_running_instance\n"
        "app = QCoreApplication([])\n"
        f"sys.exit(0 if notify_running_instance({name!r}) else 3)\n"
    )
    client = subprocess.Popen([sys.executable, "-c", code], cwd=PROJECT_ROOT)
    try:
        assert process_events_until(qapp, lambda: received, timeout_ms=10000)
        assert client.wait(10) == 0
    finally:
        if client.poll() is None:
            client.kill()
        server.close()


def test_notify_without_running_instance_returns_false(qapp):
    assert not notify_running_instance(_unique_name(), timeout_ms=200)


def test_waking_does_not_break_signals_from_threads(qapp):
    """Régression : une lambda sur la prise du canal abîmait PySide, et le signal
    suivant venu d'un autre thread (réponse d'une commande, voix) plantait Willow."""
    import threading

    from PySide6.QtCore import QObject, Signal

    name = _unique_name()
    server = ActivationServer(name)
    received = []
    server.activated.connect(lambda: received.append(True))
    code = (
        "import sys\n"
        "from PySide6.QtCore import QCoreApplication\n"
        "from willow.core.activation import notify_running_instance\n"
        "app = QCoreApplication([])\n"
        f"sys.exit(0 if notify_running_instance({name!r}) else 3)\n"
    )
    client = subprocess.Popen([sys.executable, "-c", code], cwd=PROJECT_ROOT)
    try:
        assert process_events_until(qapp, lambda: received, timeout_ms=10000)
        client.wait(10)
        process_events_until(qapp, lambda: False, timeout_ms=300)  # prise détruite

        class Emitter(QObject):
            ping = Signal(int)

        emitter, got = Emitter(), []
        emitter.ping.connect(got.append)
        threading.Thread(target=lambda: [emitter.ping.emit(i) for i in range(500)]).start()
        assert process_events_until(qapp, lambda: len(got) == 500, timeout_ms=5000)
    finally:
        if client.poll() is None:
            client.kill()
        server.close()
