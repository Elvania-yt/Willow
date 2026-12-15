"""Point d'entrée : python -m willow."""

import logging
import sys

from willow import __version__
from willow.core.logging_setup import setup_logging
from willow.core.paths import data_dir, settings_path
from willow.core.settings import Settings


def main() -> int:
    log_file = setup_logging()
    log = logging.getLogger("willow")
    log.info("Démarrage de Willow %s", __version__)
    log.info("Données : %s", data_dir())
    log.info("Journal : %s", log_file)

    settings = Settings.load(settings_path())
    log.info("Réglages chargés : %s", settings.path)

    # L'interface (icône, barre de texte) arrive à l'étape 2.
    log.info("Arrêt normal (pas encore d'interface à cette étape)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
