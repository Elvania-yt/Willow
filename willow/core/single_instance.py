"""Une seule instance de Willow à la fois.

Un mutex Windows nommé garantit l'exclusivité. Le nom dépend du dossier de
données : une copie de test (WILLOW_DATA_DIR) peut tourner à côté de la vraie.
"""

import ctypes
import hashlib
from ctypes import wintypes

from willow.core.paths import data_dir

ERROR_ALREADY_EXISTS = 183

_kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
_kernel32.CreateMutexW.argtypes = (wintypes.LPVOID, wintypes.BOOL, wintypes.LPCWSTR)
_kernel32.CreateMutexW.restype = wintypes.HANDLE
_kernel32.CloseHandle.argtypes = (wintypes.HANDLE,)
_kernel32.CloseHandle.restype = wintypes.BOOL


def instance_name() -> str:
    """Nom propre à cette installation (utilisé pour le mutex et le canal local)."""
    digest = hashlib.sha1(str(data_dir()).lower().encode("utf-8")).hexdigest()[:12]
    return f"Willow-{digest}"


class SingleInstance:
    """Verrou d'instance unique, libéré à la fermeture de Willow."""

    def __init__(self, name: str):
        # « Local\ » : un verrou par session Windows (chaque utilisateur a le sien).
        self._mutex_name = f"Local\\{name}"
        self._handle = None

    def acquire(self) -> bool:
        """True si on est la seule instance, False si Willow tourne déjà."""
        if self._handle is not None:
            return True
        handle = _kernel32.CreateMutexW(None, False, self._mutex_name)
        error = ctypes.get_last_error()
        if not handle:
            raise ctypes.WinError(error)
        if error == ERROR_ALREADY_EXISTS:
            _kernel32.CloseHandle(handle)
            return False
        self._handle = handle
        return True

    def release(self) -> None:
        if self._handle is not None:
            _kernel32.CloseHandle(self._handle)
            self._handle = None
