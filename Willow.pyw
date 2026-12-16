"""Lance Willow sans fenêtre de console (double-clic, ou démarrage avec Windows).

Un double-clic utilise le Python de Windows : s'il n'est pas celui de
l'environnement du projet (.venv), on relance avec le bon.
"""

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
VENV_PYTHONW = ROOT / ".venv" / "Scripts" / "pythonw.exe"

if VENV_PYTHONW.exists() and Path(sys.prefix).resolve() != VENV_PYTHONW.parents[1].resolve():
    subprocess.Popen([str(VENV_PYTHONW), str(Path(__file__).resolve()), *sys.argv[1:]],
                     cwd=str(ROOT))
    sys.exit(0)

sys.path.insert(0, str(ROOT))
from willow.__main__ import main  # noqa: E402

sys.exit(main())
