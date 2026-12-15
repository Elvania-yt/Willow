"""« Signaler un problème » : e-mail prérempli + dossier des journaux.

Un lien mailto: ne peut pas joindre de fichier. On préremplit donc l'e-mail
(version, Windows) et on ouvre le dossier des journaux pour que l'utilisateur y
glisse willow.log lui-même. Rien n'est envoyé automatiquement.
"""

import platform
from urllib.parse import quote

from willow import REPORT_EMAIL, __version__


def report_mailto(subject: str, body_intro: str) -> str:
    """Lien mailto: prérempli, prêt à ouvrir dans le logiciel de messagerie."""
    body = (
        f"{body_intro}\n\n\n"
        f"---\n"
        f"Willow {__version__}\n"
        f"{platform.platform()}\n"
    )
    return f"mailto:{quote(REPORT_EMAIL)}?subject={quote(subject)}&body={quote(body)}"
