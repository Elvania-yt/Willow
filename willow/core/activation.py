"""Canal local entre une instance de Willow déjà lancée et une nouvelle.

Quand on relance Willow (raccourci du bureau…) alors qu'il tourne déjà, la
nouvelle instance prévient l'ancienne puis se ferme. Rien ne sort du PC :
c'est un tube nommé Windows (QLocalServer).
"""

import logging

from PySide6.QtCore import QObject, Signal
from PySide6.QtNetwork import QLocalServer, QLocalSocket

log = logging.getLogger("willow.activation")

MESSAGE = b"activate\n"


class ActivationServer(QObject):
    """Écoute les demandes d'activation venant d'une nouvelle instance."""

    activated = Signal()

    def __init__(self, name: str, parent: QObject | None = None):
        super().__init__(parent)
        self._server = QLocalServer(self)
        # Le serveur n'accepte que l'utilisateur courant.
        self._server.setSocketOptions(QLocalServer.SocketOption.UserAccessOption)
        self._server.newConnection.connect(self._on_new_connection)
        if not self._server.listen(name):
            log.warning("Canal d'activation indisponible : %s", self._server.errorString())

    def _on_new_connection(self) -> None:
        while self._server.hasPendingConnections():
            socket = self._server.nextPendingConnection()
            socket.readyRead.connect(lambda s=socket: self._read(s))
            socket.disconnected.connect(socket.deleteLater)
            if socket.bytesAvailable():
                self._read(socket)

    def _read(self, socket: QLocalSocket) -> None:
        if MESSAGE.strip() in bytes(socket.readAll().data()):
            self.activated.emit()

    def close(self) -> None:
        self._server.close()


def notify_running_instance(name: str, timeout_ms: int = 1000) -> bool:
    """Demande à l'instance déjà lancée de se montrer. True si elle a reçu le message."""
    socket = QLocalSocket()
    socket.connectToServer(name)
    if not socket.waitForConnected(timeout_ms):
        return False
    socket.write(MESSAGE)
    ok = socket.waitForBytesWritten(timeout_ms)
    socket.disconnectFromServer()
    return ok
