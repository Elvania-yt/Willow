import hashlib
import io
import re

import pytest

from willow.voice import models
from willow.voice.models import Model, ModelFile


def test_catalog_is_pinned_and_checked():
    assert {m.id for m in models.CATALOG} >= {"whisper-small", "silero-vad",
                                             *models.DEFAULT_VOICES.values()}
    for m in models.CATALOG:
        for f in m.files:
            # Révision figée (pas « main ») : on sait exactement ce qu'on télécharge.
            assert re.fullmatch(r"[0-9a-f]{40}", f.revision)
            assert re.fullmatch(r"[0-9a-f]{64}", f.sha256)
            assert f.size > 0
            assert f.url.startswith("https://huggingface.co/") and "/resolve/" in f.url


def test_models_live_in_willow_data_dir(isolated_data_dir):
    assert models.models_dir() == isolated_data_dir / "models"
    assert models.missing() == list(models.CATALOG)
    assert not models.voice_ready()


def test_network_is_blocked_in_tests():
    with pytest.raises(AssertionError):
        models._open("https://huggingface.co/")


DATA = b"modele de test " * 1000


def fake_model(data=DATA, size=None, sha=None):
    f = ModelFile("x/y", "0" * 40, "dir/m.onnx", "m.onnx", len(data) if size is None else size,
                  sha or hashlib.sha256(data).hexdigest())
    return Model("fake", "stt", (f,))


class Opener:
    def __init__(self, data):
        self.data = data
        self.urls = []

    def __call__(self, url):
        self.urls.append(url)
        return io.BytesIO(self.data)


def test_download_writes_verified_file():
    m = fake_model()
    seen = []
    models.download([m], progress=lambda d, t: seen.append((d, t)), opener=Opener(DATA))
    assert (m.folder / "m.onnx").read_bytes() == DATA
    assert models.is_installed(m)
    assert seen[0] == (0, len(DATA)) and seen[-1] == (len(DATA), len(DATA))
    # Déjà là : rien n'est retéléchargé.
    opener = Opener(DATA)
    models.download([m], opener=opener)
    assert opener.urls == []


def test_corrupt_download_is_rejected_and_cleaned():
    m = fake_model()
    with pytest.raises(models.DownloadError):
        models.download([m], opener=Opener(DATA[:-1] + b"!"))
    assert not list(m.folder.iterdir())  # ni fichier, ni .part


def test_oversized_download_is_rejected():
    m = fake_model(size=10)
    with pytest.raises(models.DownloadError):
        models.download([m], opener=Opener(DATA))
    assert not list(m.folder.iterdir())


def test_cancelled_download_leaves_nothing():
    m = fake_model()
    with pytest.raises(models.DownloadCancelled):
        models.download([m], cancelled=lambda: True, opener=Opener(DATA))
    assert not list(m.folder.iterdir())


def test_network_error_becomes_download_error():
    def broken(url):
        raise OSError("réseau coupé")

    with pytest.raises(models.DownloadError):
        models.download([fake_model()], opener=broken)
