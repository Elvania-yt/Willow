"""Point d'entrée : python -m willow."""

import logging
import sys

from willow import __version__
from willow.core.logging_setup import setup_logging


def main() -> int:
    setup_logging()
    log = logging.getLogger("willow")
    log.info("Démarrage de Willow %s", __version__)
    if "--install" in sys.argv or "--uninstall" in sys.argv:
        try:
            from willow.ui import installer

            return installer.run(sys.argv)
        except Exception:
            log.exception("Erreur de l'installation")
            return 1
    try:
        from willow.app import WillowApp

        return WillowApp(sys.argv).run()
    except Exception:
        log.exception("Erreur fatale au démarrage")
        return 1


if __name__ == "__main__":
    sys.exit(main())
