"""Canal local entre une instance de Willow déjà lancée et une nouvelle.

Quand on relance Willow (raccourci du bureau…) alors qu'il tourne déjà, la
nouvelle instance prévient l'ancienne puis se ferme. Rien ne sort du PC :
c'est un tube nommé Windows (QLocalServer).
"""

import ctypes
import logging

from PySide6.QtCore import QObject, Signal
from PySide6.QtNetwork import QLocalServer, QLocalSocket

log = logging.getLogger("willow.activation")

MESSAGE = b"activate\n"
QUIT = b"quit\n"  # installation, mise à jour ou désinstallation : Willow doit se fermer
ASFW_ANY = -1


class ActivationServer(QObject):
    """Écoute les demandes d'activation venant d'une nouvelle instance."""

    activated = Signal()
    quit_requested = Signal()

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
            # Méthodes de cet objet, jamais de lambda : une lambda branchée sur
            # une prise détruite ensuite (deleteLater) abîme PySide, qui plante
            # au signal suivant venu d'un autre thread (réponses, voix…).
            socket.readyRead.connect(self._on_ready_read)
            socket.disconnected.connect(socket.deleteLater)
            if socket.bytesAvailable():
                self._read(socket)

    def _on_ready_read(self) -> None:
        socket = self.sender()
        if isinstance(socket, QLocalSocket):
            self._read(socket)

    def _read(self, socket: QLocalSocket) -> None:
        lines = bytes(socket.readAll().data()).split()
        if QUIT.strip() in lines:
            self.quit_requested.emit()
        elif MESSAGE.strip() in lines:
            self.activated.emit()

    def close(self) -> None:
        self._server.close()


def notify_running_instance(name: str, timeout_ms: int = 1000, message: bytes = MESSAGE) -> bool:
    """Demande à l'instance déjà lancée de se montrer (ou de se fermer, avec QUIT).
    True si elle a reçu le message."""
    # Windows ne laisse prendre le premier plan qu'au programme que l'utilisateur
    # vient d'utiliser : c'est nous (il vient de lancer Willow). On cède ce droit
    # à l'instance déjà lancée, sinon sa barre s'ouvre sans recevoir le clavier.
    try:
        ctypes.windll.user32.AllowSetForegroundWindow(ASFW_ANY)
    except (AttributeError, OSError):
        pass
    socket = QLocalSocket()
    socket.connectToServer(name)
    if not socket.waitForConnected(timeout_ms):
        return False
    socket.write(message)
    ok = socket.waitForBytesWritten(timeout_ms)
    socket.disconnectFromServer()
    return ok
