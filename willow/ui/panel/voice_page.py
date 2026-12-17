"""Page « Voix » du panneau : modèles, mode d'écoute, micro, voix de Willow.

Le bouton « Télécharger » est le consentement au téléchargement des modèles
(une seule fois, depuis Hugging Face). Le test du micro n'affiche qu'un
niveau : le son n'est ni gardé ni enregistré.
"""

from __future__ import annotations

import logging
import threading
from typing import Callable

from PySide6.QtCore import QObject, QTimer, Signal

from willow.core.i18n import Translator
from willow.core.settings import Settings
from willow.ui.fluent import FluentIcon, ProgressBar
from willow.ui.panel.cards import ButtonCard, ComboCard, SettingsPage, SwitchCard
from willow.voice import audio, models

log = logging.getLogger("willow.panel")

SPEEDS = (70, 85, 100, 115, 130, 150)
MIC_TEST_MS = 15_000


class _Relay(QObject):
    """Passe les nouvelles d'un thread (téléchargement, micro) à l'interface."""

    progress = Signal(int, int)
    finished = Signal(str)  # "" = réussi, sinon "failed" ou "cancelled"
    level = Signal(float)


class VoicePage(SettingsPage):
    def __init__(self, settings: Settings, translator: Translator, voice=None,
                 download: Callable | None = None,
                 microphones: Callable[[], list] | None = None,
                 mic_factory=None, parent=None):
        super().__init__("voice", parent)
        self._settings = settings
        self._tr = translator
        self._voice = voice
        # Résolus à l'appel (et non à la définition) : les tests peuvent les remplacer.
        self._download = download or (lambda **kw: models.download(**kw))
        self._mic_factory = mic_factory or (lambda *a: audio.Microphone(*a))
        microphones = microphones or (lambda: audio.list_microphones())
        self._relay = _Relay(self)
        self._relay.progress.connect(self._on_progress)
        self._relay.finished.connect(self._on_download_finished)
        self._relay.level.connect(self._on_test_level)
        self._downloading = False
        self._cancel = threading.Event()
        self._test_mic = None
        self._test_timer = QTimer(self)
        self._test_timer.setSingleShot(True)
        self._test_timer.timeout.connect(self.stop_mic_test)

        tr = translator.tr
        self.models_card = ButtonCard(FluentIcon.DOWNLOAD, tr("panel.voice.models"),
                                      "", tr("panel.voice.models.download"),
                                      self.toggle_download)
        self.models_bar = ProgressBar(self.models_card)
        self.models_bar.setFixedWidth(160)
        self.models_bar.hide()
        self.models_card.hBoxLayout.insertWidget(self.models_card.hBoxLayout.count() - 2,
                                                 self.models_bar)
        self._refresh_models()

        self.mode_card = ComboCard(
            FluentIcon.MICROPHONE, tr("panel.voice.mode"), tr("panel.voice.mode.desc"),
            [(tr("panel.voice.mode.hotkey"), "hotkey", True),
             (tr("panel.voice.mode.text"), "text", True)],
            settings.get("voice.mode"), lambda v: settings.set("voice.mode", v))

        current_mic = settings.get("voice.microphone")
        names = self._microphone_names(microphones)
        if current_mic and current_mic not in names:
            names.append(current_mic)  # micro débranché : on garde le choix
        self.sounds_card = SwitchCard(
            FluentIcon.RINGER, tr("panel.voice.sounds"), tr("panel.voice.sounds.desc"),
            bool(settings.get("voice.sounds")), lambda v: settings.set("voice.sounds", v),
            tr("panel.on"), tr("panel.off"))
        self.mic_card = ComboCard(
            FluentIcon.MICROPHONE, tr("panel.voice.mic"), tr("panel.voice.mic.desc"),
            [(tr("panel.voice.mic.default"), "", True)] + [(n, n, True) for n in names],
            current_mic, lambda v: settings.set("voice.microphone", v))

        self.mic_test_card = ButtonCard(
            FluentIcon.SPEAKERS, tr("panel.voice.mic_test"), tr("panel.voice.mic_test.desc"),
            tr("panel.voice.mic_test.start"), self.toggle_mic_test)
        self.mic_level = ProgressBar(self.mic_test_card)
        self.mic_level.setRange(0, 100)
        self.mic_level.setFixedWidth(160)
        self.mic_level.hide()
        self.mic_test_card.hBoxLayout.insertWidget(
            self.mic_test_card.hBoxLayout.count() - 2, self.mic_level)

        self.speak_card = SwitchCard(
            FluentIcon.CHAT, tr("panel.voice.speak"), tr("panel.voice.speak.desc"),
            bool(settings.get("voice.speak")), lambda v: settings.set("voice.speak", v),
            tr("panel.on"), tr("panel.off"))
        self.voice_card = ComboCard(
            FluentIcon.PEOPLE, tr("panel.voice.voice"), tr("panel.voice.voice.desc"),
            [(tr("panel.voice.voice.siwis"), "fr_FR-siwis-medium", True),
             (tr("panel.voice.voice.tom"), "fr_FR-tom-medium", True)],
            settings.get("voice.fr_voice"), lambda v: settings.set("voice.fr_voice", v))
        speeds = sorted(set(SPEEDS) | {settings.get("voice.speed")})
        self.speed_card = ComboCard(
            FluentIcon.SPEED_HIGH, tr("panel.voice.speed"), tr("panel.voice.speed.desc"),
            [(tr("panel.voice.percent", n=n), n, True) for n in speeds],
            settings.get("voice.speed"), lambda v: settings.set("voice.speed", v))
        self.preview_card = ButtonCard(
            FluentIcon.PLAY, tr("panel.voice.preview"), tr("panel.voice.preview.desc"),
            tr("panel.voice.preview.button"), self.preview)
        self.preview_card.setEnabled(voice is not None)

        self.add_group(tr("panel.voice"), [self.models_card, self.mode_card, self.sounds_card])
        self.add_group(tr("panel.voice.mic"), [self.mic_card, self.mic_test_card])
        self.add_group(tr("panel.voice.speak"), [self.speak_card, self.voice_card,
                                                 self.speed_card, self.preview_card])

    @staticmethod
    def _microphone_names(microphones) -> list[str]:
        try:
            return [m.name for m in microphones()]
        except Exception as exc:
            log.error("Liste des micros impossible (%s)", type(exc).__name__)
            return []

    # --- Modèles ----------------------------------------------------------------

    def _refresh_models(self) -> None:
        tr = self._tr.tr
        todo = models.missing()
        size = round(sum(m.size for m in (todo or models.CATALOG)) / 1e6)
        if todo:
            self.models_card.setContent(tr("panel.voice.models.missing", size=size))
            self.models_card.button.show()
        else:
            self.models_card.setContent(tr("panel.voice.models.installed", size=size))
            self.models_card.button.hide()

    def toggle_download(self) -> None:
        if self._downloading:
            self._cancel.set()
            return
        self._downloading = True
        self._cancel.clear()
        self.models_card.button.setText(self._tr.tr("panel.cancel"))
        self.models_bar.setValue(0)
        self.models_bar.show()
        log.info("Téléchargement des modèles de la voix demandé")
        threading.Thread(target=self._download_worker, name="voice-download",
                         daemon=True).start()

    def _download_worker(self) -> None:
        try:
            self._download(progress=self._relay.progress.emit,
                           cancelled=self._cancel.is_set)
        except models.DownloadCancelled:
            result = "cancelled"
        except Exception as exc:
            log.error("Téléchargement des modèles échoué (%s)", exc)
            result = "failed"
        else:
            result = ""
        self._relay.finished.emit(result)

    def _on_progress(self, done: int, total: int) -> None:
        if total:
            self.models_bar.setValue(int(done * 100 / total))
            self.models_card.setContent(self._tr.tr(
                "panel.voice.models.progress", done=round(done / 1e6), total=round(total / 1e6)))

    def _on_download_finished(self, result: str) -> None:
        self._downloading = False
        self.models_bar.hide()
        self.models_card.button.setText(self._tr.tr("panel.voice.models.download"))
        self._refresh_models()
        if result == "failed":
            self.models_card.setContent(self._tr.tr("panel.voice.models.failed"))
        elif not result and self._voice is not None:
            self._voice.warm_up()

    # --- Test du micro ------------------------------------------------------------

    @property
    def mic_testing(self) -> bool:
        return self._test_mic is not None

    def toggle_mic_test(self) -> None:
        if self.mic_testing:
            self.stop_mic_test()
        else:
            self.start_mic_test()

    def start_mic_test(self) -> None:
        if self._voice is not None:
            self._voice.cancel()  # un seul usage du micro à la fois
        mic = self._mic_factory(self._settings.get("voice.microphone"),
                                lambda frame: self._relay.level.emit(audio.level(frame)))
        try:
            mic.start()
        except Exception as exc:
            log.error("Test du micro impossible (%s)", type(exc).__name__)
            self.mic_test_card.setContent(self._tr.tr("voice.mic_error"))
            return
        self._test_mic = mic
        self.mic_level.setValue(0)
        self.mic_level.show()
        self.mic_test_card.button.setText(self._tr.tr("panel.voice.mic_test.stop"))
        self.mic_test_card.setContent(self._tr.tr("panel.voice.mic_test.desc"))
        self._test_timer.start(MIC_TEST_MS)

    def stop_mic_test(self) -> None:
        mic, self._test_mic = self._test_mic, None
        self._test_timer.stop()
        if mic is not None:
            try:
                mic.stop()
            except Exception:
                log.exception("Arrêt du test du micro impossible")
        self.mic_level.hide()
        self.mic_test_card.button.setText(self._tr.tr("panel.voice.mic_test.start"))

    def _on_test_level(self, value: float) -> None:
        if self.mic_testing:
            self.mic_level.setValue(int(value * 100))

    # --- Exemple ------------------------------------------------------------------

    def preview(self) -> None:
        if self._voice is not None:
            self._voice.speak(self._tr.tr("panel.voice.sample"))

    def close_page(self) -> None:
        """Fenêtre fermée : micro coupé, téléchargement laissé en cours."""
        self.stop_mic_test()
