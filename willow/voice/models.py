"""Modèles de la voix : liste figée, téléchargement unique, vérification.

C'est le SEUL module de Willow qui accède au réseau (cahier des charges :
aucun envoi réseau en V1 à V3), et seulement quand l'utilisateur l'a demandé
(bouton du panneau, assistant). Les fichiers viennent de Hugging Face, à une
révision figée, et sont vérifiés (taille + SHA-256) avant d'être gardés.

Les modèles vivent dans %APPDATA%\\Willow\\models.
"""

from __future__ import annotations

import hashlib
import logging
import os
import sys
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from willow.core.paths import data_dir

log = logging.getLogger("willow.models")

HF = "https://huggingface.co"
CHUNK = 1 << 20
TIMEOUT = 30

_WHISPER = ("onnx-community/whisper-small", "36050c46d777d46dc4b5f43f6d90574fc38f8732")
_PIPER = ("rhasspy/piper-voices", "58a8b9408e89ae616f72cdef2df05ebce43aa58d")
_SILERO = ("istupakov/silero-vad-onnx", "4eb445749f1adca3812a6a971e870c7d344d733d")


@dataclass(frozen=True)
class ModelFile:
    repo: str
    revision: str
    source: str  # chemin dans le dépôt
    target: str  # chemin dans le dossier du modèle
    size: int
    sha256: str

    @property
    def url(self) -> str:
        return f"{HF}/{self.repo}/resolve/{self.revision}/{self.source}"


@dataclass(frozen=True)
class Model:
    id: str
    kind: str  # stt, vad, voice
    files: tuple[ModelFile, ...]
    language: str | None = None  # voix : fr, en

    @property
    def size(self) -> int:
        return sum(f.size for f in self.files)

    @property
    def folder(self) -> Path:
        return models_dir() / self.id


def _whisper(source: str, size: int, sha: str) -> ModelFile:
    return ModelFile(*_WHISPER, source, source.rsplit("/", 1)[-1], size, sha)


def _piper(source: str, size: int, sha: str) -> ModelFile:
    return ModelFile(*_PIPER, source, source.rsplit("/", 1)[-1], size, sha)


WHISPER_SMALL = Model("whisper-small", "stt", (
    _whisper("onnx/encoder_model_int8.onnx", 92_326_127,
             "2601c9eb2d345c5916d4576d36f663a7c96589740fb2273828c48c3fc2c7db75"),
    _whisper("onnx/decoder_model_merged_int8.onnx", 156_750_845,
             "ec07c3cbb64172c39791e26ee870a65ac22b458c36722bfe2776b3dbf741e0c9"),
    _whisper("vocab.json", 1_036_584,
             "50d6a919f0a0601d56a04eb583c780d18553aa388254ba3158eb6a00f13e2c1a"),
    _whisper("added_tokens.json", 34_604,
             "9715fd2243b6f06a5858b5e32950d2853f73dd5bc201aafcf76f5082a2d8acd1"),
))
SILERO_VAD = Model("silero-vad", "vad", (
    ModelFile(*_SILERO, "silero_vad.onnx", "silero_vad.onnx", 2_204_103,
              "f6f4407b41e05e277e7f5cfd9b9ae957b1dfe763c6076a934734c0b448e09b31"),
))
VOICES = (
    Model("fr_FR-siwis-medium", "voice", (
        _piper("fr/fr_FR/siwis/medium/fr_FR-siwis-medium.onnx", 63_221_984,
               "b1d946fd68d0347155fa59bce0a018924abbef3c1561181db45ca463d83963ef"),
        _piper("fr/fr_FR/siwis/medium/fr_FR-siwis-medium.onnx.json", 6_369,
               "3b3efdbcdcae930c40d8255527170ec5c87bf05e510b67f53d75fd028df40f43"),
    ), language="fr"),
    Model("fr_FR-tom-medium", "voice", (
        _piper("fr/fr_FR/tom/medium/fr_FR-tom-medium.onnx", 63_511_038,
               "bf65074ccdeeeeaa832e75edb1c0a513c01c9a972bdf085ff8a6e71ea234fd41"),
        _piper("fr/fr_FR/tom/medium/fr_FR-tom-medium.onnx.json", 4_959,
               "2f7f885ad5a0aad802e3cc24e4f57239febdcb142b4876de5d238094674361cc"),
    ), language="fr"),
    Model("en_US-lessac-medium", "voice", (
        _piper("en/en_US/lessac/medium/en_US-lessac-medium.onnx", 63_201_294,
               "5efe09e69902187827af646e1a6e9d269dee769f9877d17b16b1b46eeaaf019f"),
        _piper("en/en_US/lessac/medium/en_US-lessac-medium.onnx.json", 4_885,
               "efe19c417bed055f2d69908248c6ba650fa135bc868b0e6abb3da181dab690a0"),
    ), language="en"),
)
CATALOG: tuple[Model, ...] = (WHISPER_SMALL, SILERO_VAD, *VOICES)
DEFAULT_VOICES = {"fr": "fr_FR-siwis-medium", "en": "en_US-lessac-medium"}


def models_dir() -> Path:
    path = data_dir() / "models"
    path.mkdir(parents=True, exist_ok=True)
    return path


def model(model_id: str) -> Model | None:
    return next((m for m in CATALOG if m.id == model_id), None)


def file_path(m: Model, target: str) -> Path:
    return m.folder / target


def is_installed(m: Model) -> bool:
    """Contrôle rapide (présence et taille) ; l'empreinte est vérifiée au téléchargement."""
    for f in m.files:
        path = file_path(m, f.target)
        if not path.is_file() or path.stat().st_size != f.size:
            return False
    return True


def missing(models: tuple[Model, ...] = CATALOG) -> list[Model]:
    return [m for m in models if not is_installed(m)]


def voice_ready() -> bool:
    """La voix marche : transcription + détecteur de parole présents."""
    return is_installed(WHISPER_SMALL) and is_installed(SILERO_VAD)


class DownloadError(Exception):
    pass


class DownloadCancelled(Exception):
    pass


Opener = Callable[[str], object]  # url → objet fichier (read, close)


def _open(url: str):
    request = urllib.request.Request(url, headers={"User-Agent": "Willow"})
    return urllib.request.urlopen(request, timeout=TIMEOUT)  # noqa: S310 (https figé)


def download(models: list[Model] | None = None,
             progress: Callable[[int, int], None] = lambda done, total: None,
             cancelled: Callable[[], bool] = lambda: False,
             opener: Opener | None = None) -> None:
    """Télécharge les modèles manquants. Lève DownloadError ou DownloadCancelled."""
    opener = opener or _open
    todo = [(m, f) for m in (missing() if models is None else models) for f in m.files
            if not _file_ok(m, f)]
    total = sum(f.size for _, f in todo)
    done = 0
    progress(done, total)
    for m, f in todo:
        done = _download_file(m, f, opener, done, total, progress, cancelled)
    if todo:
        log.info("Modèles de la voix téléchargés (%d fichiers, %.0f Mo)", len(todo), total / 1e6)


def _file_ok(m: Model, f: ModelFile) -> bool:
    path = file_path(m, f.target)
    return path.is_file() and path.stat().st_size == f.size


def _download_file(m, f, opener, done, total, progress, cancelled) -> int:
    path = file_path(m, f.target)
    path.parent.mkdir(parents=True, exist_ok=True)
    partial = path.with_name(path.name + ".part")
    digest = hashlib.sha256()
    received = 0
    try:
        response = opener(f.url)
        try:
            with open(partial, "wb") as out:
                while True:
                    if cancelled():
                        raise DownloadCancelled
                    chunk = response.read(CHUNK)
                    if not chunk:
                        break
                    out.write(chunk)
                    digest.update(chunk)
                    received += len(chunk)
                    if received > f.size:
                        raise DownloadError(f"{f.target} : plus gros que prévu")
                    progress(done + received, total)
        finally:
            response.close()
        if received != f.size or digest.hexdigest() != f.sha256:
            raise DownloadError(f"{f.target} : fichier abîmé (empreinte inattendue)")
        os.replace(partial, path)
    except (DownloadCancelled, DownloadError):
        partial.unlink(missing_ok=True)
        raise
    except OSError as exc:  # réseau coupé, disque plein…
        partial.unlink(missing_ok=True)
        raise DownloadError(f"{f.target} : {type(exc).__name__}") from exc
    return done + received


def main(argv: list[str]) -> int:
    """python -m willow.voice.models [download|status]"""
    if argv[:1] == ["download"]:
        def show(done, total):
            print(f"\r{done / 1e6:7.1f} / {total / 1e6:.1f} Mo", end="", flush=True)
        download(progress=show)
        print()
    for m in CATALOG:
        print(f"{m.id:24} {m.size / 1e6:7.1f} Mo  {'installé' if is_installed(m) else 'absent'}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
