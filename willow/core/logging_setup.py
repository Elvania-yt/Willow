"""Journal d'erreurs de Willow.

Le journal va dans %APPDATA%\\Willow\\logs\\willow.log (rotation : 5 fichiers
de 1 Mo). Chaque ligne porte la version de Willow, pour les rapports de bug.
Les exceptions non attrapées, dans tous les threads, y sont aussi écrites.
"""

import logging
import sys
import threading
from logging.handlers import RotatingFileHandler
from pathlib import Path

from willow import __version__
from willow.core.paths import logs_dir

LOG_FILE_NAME = "willow.log"
LOG_FORMAT = f"%(asctime)s [%(levelname)s] v{__version__} %(name)s : %(message)s"
MAX_BYTES = 1_000_000
BACKUP_COUNT = 5

# Marqueur posé sur nos handlers, pour pouvoir les remplacer sans doublons.
_MARK = "_willow_handler"


def setup_logging(console: bool = True) -> Path:
    """Configure le journal et renvoie le chemin du fichier.

    Peut être rappelé sans créer de handlers en double. La console n'est
    utilisée que si elle existe (elle n'existe pas sous pythonw.exe).
    """
    root = logging.getLogger()
    for handler in list(root.handlers):
        if getattr(handler, _MARK, False):
            root.removeHandler(handler)
            handler.close()

    formatter = logging.Formatter(LOG_FORMAT)
    log_file = logs_dir() / LOG_FILE_NAME

    file_handler = RotatingFileHandler(
        log_file, maxBytes=MAX_BYTES, backupCount=BACKUP_COUNT, encoding="utf-8"
    )
    file_handler.setLevel(logging.INFO)
    file_handler.setFormatter(formatter)
    setattr(file_handler, _MARK, True)
    root.addHandler(file_handler)

    if console and sys.stderr is not None:
        console_handler = logging.StreamHandler(sys.stderr)
        console_handler.setLevel(logging.INFO)
        console_handler.setFormatter(formatter)
        setattr(console_handler, _MARK, True)
        root.addHandler(console_handler)

    root.setLevel(logging.INFO)
    _install_exception_hooks()
    return log_file


def _install_exception_hooks() -> None:
    """Écrit dans le journal toute exception que personne n'a attrapée."""
    log = logging.getLogger("willow.crash")

    def excepthook(exc_type, exc_value, exc_tb):
        if issubclass(exc_type, KeyboardInterrupt):
            sys.__excepthook__(exc_type, exc_value, exc_tb)
            return
        log.critical("Exception non attrapée", exc_info=(exc_type, exc_value, exc_tb))

    def thread_excepthook(args: threading.ExceptHookArgs):
        if args.exc_type is SystemExit:
            return
        name = args.thread.name if args.thread else "?"
        log.critical(
            "Exception non attrapée dans le thread %s",
            name,
            exc_info=(args.exc_type, args.exc_value, args.exc_traceback),
        )

    sys.excepthook = excepthook
    threading.excepthook = thread_excepthook
