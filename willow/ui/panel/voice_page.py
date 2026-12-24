"""Page « Voix » du panneau : modèles, mode d'écoute, micro, voix de Willow.

Le bouton « Télécharger » est le consentement au téléchargement des modèles
(une seule fois, depuis Hugging Face). Le test du micro n'affiche qu'un
niveau : le son n'est ni gardé ni enregistré.
"""

from __future__ import annotations

import logging
from typing import Callable

from willow.core.i18n import Translator
from willow.core.settings import Settings
from willow.ui.fluent import FluentIcon, ProgressBar
from willow.ui.panel.cards import ButtonCard, ComboCard, SettingsPage, SwitchCard
from willow.ui.voice_tools import MicLevelTest, ModelDownloader
from willow.voice import audio, models
from willow.voice.wake import LISTEN_MODES, listen_mode, set_listen_mode

log = logging.getLogger("willow.panel")

SPEEDS = (70, 85, 100, 115, 130, 150)


class VoicePage(SettingsPage):
    def __init__(self, settings: Settings, translator: Translator, voice=None,
                 download: Callable | None = None,
                 microphones: Callable[[], list] | None = None,
                 mic_factory=None, downloader: ModelDownloader | None = None, parent=None):
        super().__init__("voice", parent)
        self._settings = settings
        self._tr = translator
        self._voice = voice
        # Le téléchargeur de l'application (partagé avec l'assistant), sinon le nôtre.
        self._owns_downloader = downloader is None
        self._downloader = downloader or ModelDownloader(download, self)
        self._downloader.progress.connect(self._on_progress)
        self._downloader.finished.connect(self._on_download_finished)
        self._mic_test = MicLevelTest(mic_factory, self)
        self._mic_test.level.connect(self._on_test_level)
        self._mic_test.stopped.connect(self._on_mic_test_stopped)
        microphones = microphones or (lambda: audio.list_microphones())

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
        if self._downloader.running:  # lancé depuis l'assistant
            self._show_downloading()
            if self._downloader.last_progress:
                self._on_progress(*self._downloader.last_progress)

        self.mode_card = ComboCard(
            FluentIcon.MICROPHONE, tr("panel.voice.mode"), tr("panel.voice.mode.desc"),
            [(tr(f"panel.voice.mode.{key}"), key, True) for key in LISTEN_MODES],
            listen_mode(settings), self._set_mode)
        self._build_wake_cards()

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
        self.add_group(tr("panel.voice.wake"), self.wake_cards)
        self.add_group(tr("panel.voice.mic"), [self.mic_card, self.mic_test_card])
        self.add_group(tr("panel.voice.speak"), [self.speak_card, self.voice_card,
                                                 self.speed_card, self.preview_card])

    # --- Écoute permanente ---------------------------------------------------------

    def _build_wake_cards(self) -> None:
        tr, settings = self._tr.tr, self._settings

        def switch(icon, name: str) -> SwitchCard:
            key = f"voice.{name}"
            return SwitchCard(icon, tr(f"panel.voice.{name}"), tr(f"panel.voice.{name}.desc"),
                              bool(settings.get(key)), lambda v: settings.set(key, v),
                              tr("panel.on"), tr("panel.off"))

        self.sensitivity_card = ComboCard(
            FluentIcon.MICROPHONE, tr("panel.voice.wake_sensitivity"),
            tr("panel.voice.wake_sensitivity.desc"),
            [(tr(f"panel.voice.wake_sensitivity.{level}"), level, True)
             for level in ("low", "medium", "high")],
            settings.get("voice.wake_sensitivity"),
            lambda v: settings.set("voice.wake_sensitivity", v))
        self.fullscreen_card = switch(FluentIcon.FULL_SCREEN, "pause_fullscreen")
        self.wake_animation_card = switch(FluentIcon.BRUSH, "wake_animation")
        self.wake_sound_card = switch(FluentIcon.RINGER, "wake_sound")
        self.wake_reply_card = switch(FluentIcon.CHAT, "wake_reply")
        self.wake_cards = [self.sensitivity_card, self.fullscreen_card, self.wake_animation_card,
                           self.wake_sound_card, self.wake_reply_card]
        self._enable_wake_cards()

    def _set_mode(self, mode: str) -> None:
        set_listen_mode(self._settings, mode)
        self._enable_wake_cards()

    def _enable_wake_cards(self) -> None:
        """Grisés tant que Willow n'est pas toujours à l'écoute : ils ne servent qu'à ça."""
        for card in self.wake_cards:
            card.setEnabled(listen_mode(self._settings) == "wake")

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

    @property
    def _downloading(self) -> bool:
        return self._downloader.running

    def toggle_download(self) -> None:
        if self._downloader.running:
            self._downloader.cancel()
            return
        if self._downloader.start():
            self._show_downloading()

    def _show_downloading(self) -> None:
        self.models_card.button.setText(self._tr.tr("panel.cancel"))
        self.models_bar.setValue(0)
        self.models_bar.show()

    def _on_progress(self, done: int, total: int) -> None:
        if total:
            self.models_bar.setValue(int(done * 100 / total))
            self.models_card.setContent(self._tr.tr(
                "panel.voice.models.progress", done=round(done / 1e6), total=round(total / 1e6)))

    def _on_download_finished(self, result: str) -> None:
        self.models_bar.hide()
        self.models_card.button.setText(self._tr.tr("panel.voice.models.download"))
        self._refresh_models()
        if result == "failed":
            self.models_card.setContent(self._tr.tr("panel.voice.models.failed"))
        elif not result and self._owns_downloader and self._voice is not None:
            self._voice.warm_up()  # sinon c'est l'application qui s'en charge


    # --- Test du micro ------------------------------------------------------------

    @property
    def mic_testing(self) -> bool:
        return self._mic_test.running

    def toggle_mic_test(self) -> None:
        if self.mic_testing:
            self.stop_mic_test()
        else:
            self.start_mic_test()

    def start_mic_test(self) -> None:
        if self._voice is not None:
            self._voice.cancel()  # un seul usage du micro à la fois
        if not self._mic_test.start(self._settings.get("voice.microphone")):
            self.mic_test_card.setContent(self._tr.tr("voice.mic_error"))
            return
        self.mic_level.setValue(0)
        self.mic_level.show()
        self.mic_test_card.button.setText(self._tr.tr("panel.voice.mic_test.stop"))
        self.mic_test_card.setContent(self._tr.tr("panel.voice.mic_test.desc"))

    def stop_mic_test(self) -> None:
        self._mic_test.stop()

    def _on_mic_test_stopped(self) -> None:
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
