"""Câblage de Willow : instance unique, état, icône, barre, raccourci, boucle Qt."""

import logging
import signal
import sys
import time
import winsound

from PySide6.QtCore import QObject, QTimer, Signal
from PySide6.QtWidgets import QApplication, QSystemTrayIcon

from willow import __version__
from willow.core.activation import ActivationServer, notify_running_instance
from willow.core import autostart, forbidden
from willow.core.dispatcher import NO, YES, Dispatcher
from willow.core.history import History
from willow.core.shortcut_check import ShortcutChecker
from willow.core.shortcuts import ShortcutBook
from willow.core.hotkey import GlobalHotkey, Hotkey, HotkeyError, RegisterResult
from willow.core.i18n import Translator, resolve_language
from willow.core.paths import settings_path
from willow.core.settings import Settings
from willow.core.single_instance import SingleInstance, instance_name
from willow.core.state import StateController
from willow.plugins import create_plugins
from willow.plugins.base import PluginContext, Response, ResponseKind
from willow.services import fullscreen
from willow.ui.account import OFF as ACCOUNT_OFF, AccountService
from willow.ui.command_bar import CommandBar
from willow.ui.command_runner import CommandRunner
from willow.ui.fluent import Theme, setTheme
from willow.ui.icons import app_icon
from willow.ui.panel.window import SettingsWindow
from willow.ui.tray import TrayIcon
from willow.ui.updater import UpdateService
from willow.ui.voice_tools import ModelDownloader
from willow.voice.controller import VoiceController, VoiceState, create_controller
from willow.voice.dialog import DialogReplies, Reply
from willow.voice.tts import spoken_text
from willow.voice.wake import WakeMatcher

log = logging.getLogger("willow.app")

DEFAULT_HOTKEY = "ctrl+alt+space"
# Barre ouverte par « Willow » sans prendre le clavier : elle se referme seule.
WAKE_BAR_SECONDS = 12
FULLSCREEN_CHECK_MS = 2000
WAKE_QUESTION_SECONDS = 120  # une question reste affichée, le temps qu'elle expire
MAX_VOICE_RETRIES = 2  # réponse pas claire : Willow redemande au plus deux fois


def hotkey_label(hotkey: Hotkey, translator: Translator) -> str:
    return hotkey.display(translator.tr("key.space"), translator.tr("key.shift"))


class Notifier(QObject):
    """Notification Windows + petit son, appelable depuis n'importe quel thread.

    Le signal est mis en file vers le thread de l'interface (Qt s'en charge).
    """

    message = Signal(str)

    def __call__(self, text: str) -> None:
        log.info("Notification envoyée")
        self.message.emit(text)


UPDATE_CHECK_DELAY_MS = 60_000  # vérification des mises à jour, une minute après le démarrage

class WillowApp:
    # Remplaçable dans les tests (contrôleur sans micro ni haut-parleurs).
    voice_factory = staticmethod(create_controller)

    def __init__(self, argv: list[str]):
        self.argv = argv
        self._spoken_turn = False  # la commande en cours a été dite à voix haute
        self._question: Response | None = None  # question posée à l'oral (oui/non, choix)
        self._question_tries = 0
        self._listen_after_speech = False
        self._woken_alone = False  # « Willow » dit seul : on attend la commande
        self._fullscreen = False  # jeu, film… : l'écoute permanente attend
        self._closing = False  # Willow s'éteint : le micro ne se rouvre plus
        self._bar_idle = 0  # secondes sans rien, barre ouverte par « Willow »

    def run(self) -> int:
        self.settings = Settings.load(settings_path())
        delay = autostart.startup_delay(self.argv, self.settings.get("general.autostart"),
                                        self.settings.get("general.autostart_delay"))
        if delay is None:
            log.info("Lancement automatique désactivé : fermeture")
            return 0
        if delay:
            log.info("Lancement automatique : attente de %d s", delay)
            time.sleep(delay)  # rien n'est encore chargé : la session s'ouvre sans nous

        name = instance_name()
        guard = SingleInstance(name)

        self.qt_app = QApplication(self.argv)
        self.qt_app.setApplicationName("Willow")
        self.qt_app.setApplicationVersion(__version__)

        if not guard.acquire():
            if autostart.is_autostart(self.argv):
                log.info("Willow tourne déjà (lancé à la main) : fermeture")
                return 0  # surtout ne pas ouvrir la barre au démarrage de Windows
            delivered = notify_running_instance(name)
            log.info("Willow tourne déjà (instance prévenue : %s), fermeture", delivered)
            return 0

        try:
            return self._run_main(name)
        finally:
            guard.release()

    def _run_main(self, name: str) -> int:
        self.setup(name)
        self._allow_ctrl_c()
        if not self.settings.get("general.first_run_done"):
            QTimer.singleShot(300, self.show_first_run)
        log.info("Willow %s prêt", __version__)
        code = self.qt_app.exec()
        self.shutdown()
        log.info("Willow éteint")
        return code

    def setup(self, name: str) -> None:
        """Crée et relie tous les éléments (séparé de exec() pour les tests)."""
        qt_app = self.qt_app
        qt_app.setQuitOnLastWindowClosed(False)  # Willow vit dans l'icône
        qt_app.setWindowIcon(app_icon())
        setTheme(Theme.AUTO)  # suit le thème clair/sombre de Windows

        self.translator = Translator(
            resolve_language(self.settings.get("general.language")),
            self.settings.get("personality.tone"),
        )
        self.state = StateController()
        self.state.changed.connect(lambda s: log.info("État : %s", s.value))

        if not QSystemTrayIcon.isSystemTrayAvailable():
            log.error("Zone de notification indisponible")

        self.bar = CommandBar(self.translator)
        # Chemins des dossiers interdits masqués dans tout le journal.
        self.log_filter = forbidden.RedactingFilter(
            lambda: self.settings.get(forbidden.SETTING))
        for handler in logging.getLogger().handlers:
            handler.addFilter(self.log_filter)

        self.notifier = Notifier()
        self.history = History(self.settings)
        ctx = PluginContext(self.settings, self.translator, notifier=self.notifier,
                            history=self.history)
        self.dispatcher = Dispatcher(create_plugins(), ctx, shortcuts=ShortcutBook(self.settings))
        private = [name for name, spec in self.dispatcher.intents.items() if spec.private]
        self._safely(lambda: self.history.forget_texts(private), "oubli des textes personnels")
        self.runner = CommandRunner(self.dispatcher)
        self.replies = DialogReplies(self.dispatcher.brain, self.dispatcher.intents)
        self.runner.finished.connect(self.show_response)
        self.bar.submitted.connect(self._on_typed)
        self.bar.confirmed.connect(lambda yes: self._typed(self.runner.answer_confirmation, yes))
        self.bar.choice_selected.connect(lambda i: self._typed(self.runner.answer_choice, i))
        # Barre fermée = question abandonnée (un « oui » tardif n'exécute rien).
        self.bar.closed.connect(self.runner.clear_pending)
        self.runner.start_plugins()

        self.voice: VoiceController = self.voice_factory(self.settings, self.translator)
        self.voice.state_changed.connect(self._on_voice_state)
        self.voice.level.connect(self.bar.set_level)
        self.voice.heard.connect(self._on_heard)
        self.voice.failed.connect(self._on_voice_failed)
        self.bar.typing_started.connect(self._on_typing)
        self.bar.closed.connect(self._on_bar_closed)
        self.state.changed.connect(lambda _s: self._mute_if_paused())
        if self.voice_enabled():
            self.voice.warm_up()
        self.wake = self.voice.wake_listener(
            WakeMatcher(self._is_wake_command, lambda: self._question is not None,
                        lambda: self.settings.get("voice.wake_sensitivity")))
        self.wake.called.connect(self._on_wake)
        self.wake_bar_timer = QTimer(self.qt_app)
        self.wake_bar_timer.setInterval(1000)
        self.wake_bar_timer.timeout.connect(self._on_wake_bar_tick)
        self.fullscreen_timer = QTimer(self.qt_app)
        self.fullscreen_timer.setInterval(FULLSCREEN_CHECK_MS)
        self.fullscreen_timer.timeout.connect(self._check_fullscreen)
        # Un seul téléchargeur : lancé dans l'assistant, il se suit dans le panneau.
        self.updater = UpdateService(self.settings, parent=self.qt_app)
        self.updater.found.connect(self._on_update_found)
        # Peu après le démarrage, jamais pendant : Windows et Willow s'installent d'abord.
        QTimer.singleShot(UPDATE_CHECK_DELAY_MS, self.updater.auto_check)
        self.downloader = ModelDownloader(parent=self.qt_app)
        self.downloader.finished.connect(self._on_models_downloaded)

        self.panel: SettingsWindow | None = None
        self.settings.subscribe(self._on_setting_changed)
        # Compte (V4) : éteint tant que personne n'est connecté.
        self.account = AccountService(self.settings, can_apply=self._can_apply_synced,
                                      parent=self.qt_app)
        self.account.applied.connect(self._on_synced_settings)
        self.account.ended.connect(self._on_account_ended)

        self.tray = TrayIcon(self.translator, self.state)
        self.tray.settings_requested.connect(self.open_settings)
        self.tray.open_bar_requested.connect(self.bar.open)
        self.tray.quit_requested.connect(lambda: self.quit())
        self.tray.show()
        self.notifier.message.connect(self._show_notification)

        self.hotkey = GlobalHotkey()
        self.hotkey.pressed.connect(self._on_hotkey)
        self.apply_hotkey_setting()
        self.apply_autostart_setting()

        # Relancer Willow alors qu'il tourne déjà ouvre la barre de texte.
        self.server = ActivationServer(name)
        self.server.activated.connect(self.bar.open)
        self.server.quit_requested.connect(self.quit)
        self._sync_wake()

    def _on_update_found(self, version: str) -> None:
        self._show_notification(self.translator.tr("updates.found", version=version))

    def _can_apply_synced(self) -> bool:
        """Jamais de réglage changé sous une fenêtre ouverte (éditeur, assistant)."""
        return (self.settings.get("general.first_run_done")
                and self.qt_app.activeModalWidget() is None)

    def _on_synced_settings(self) -> None:
        # Les cartes du panneau montrent la valeur lue à leur création.
        QTimer.singleShot(0, self._rebuild_panel)

    def _on_account_ended(self) -> None:
        self._show_notification(self.translator.tr("account.error.signed_out"))

    def _show_notification(self, text: str) -> None:
        self.tray.show_message(text)
        try:
            winsound.MessageBeep(winsound.MB_ICONASTERISK)
        except RuntimeError:
            pass  # pas de carte son : la bulle suffit

    def quit(self) -> None:
        """État « éteint » : le programme se ferme."""
        log.info("Extinction demandée")
        self.qt_app.quit()

    def shutdown(self) -> None:
        self.downloader.cancel()  # le fichier .part est jeté, le prochain essai repart de zéro
        self.updater.cancel()
        self.account.stop()
        self._closing = True  # une réponse parlée qui finit ne relance pas l'écoute
        self.wake_bar_timer.stop()
        self.fullscreen_timer.stop()
        self.wake.stop()
        self.voice.shutdown()
        self.dispatcher.interrupt()  # une attente en cours ne retarde pas la fermeture
        self.runner.wait(2000)
        for plugin in self.dispatcher.ctx.plugins:
            try:
                plugin.stop()
            except Exception:
                log.exception("Arrêt du plugin %s impossible", plugin.id)
        self.hotkey.close()
        self.server.close()
        for handler in logging.getLogger().handlers:
            handler.removeFilter(self.log_filter)
        self.tray.hide()
        self.bar.hide()
        if self.panel is not None:
            self.panel.close()

    # --- Raccourci ------------------------------------------------------------

    def apply_hotkey_setting(self) -> None:
        """Enregistre le raccourci des réglages et prévient en cas de souci."""
        text = self.settings.get("general.hotkey")
        try:
            hotkey = Hotkey.parse(text)
        except HotkeyError:
            log.warning("Raccourci invalide dans les réglages : %r", text)
            hotkey = Hotkey.parse(DEFAULT_HOTKEY)
            self.tray.show_message(self.translator.tr("hotkey.invalid", combo=text))

        label = hotkey_label(hotkey, self.translator)
        result = self.hotkey.register(hotkey)
        if result is RegisterResult.CONFLICT:
            self.tray.show_message(self.translator.tr("hotkey.conflict", combo=label))
        elif result is RegisterResult.FAILED:
            self.tray.show_message(self.translator.tr("hotkey.failed", combo=label))
        elif hotkey.is_known_windows_shortcut:
            self.tray.show_message(self.translator.tr("hotkey.windows_shortcut", combo=label))

    def _on_hotkey(self) -> None:
        # Le raccourci réactive Willow s'il était en pause (cahier des charges).
        if self.state.is_paused:
            self.state.resume()
            self._open_bar_and_listen()
        elif not self.bar.isVisible():
            self._open_bar_and_listen()
        elif self.voice_enabled() and not self.bar.is_listening:
            # Barre déjà ouverte (une question affichée) : on y répond de vive voix.
            self.bar.take_focus()  # ouverte par « Willow », elle n'avait pas le clavier
            self.start_listening()
        else:
            self.bar.hide()

    def _open_bar_and_listen(self) -> None:
        self.bar.open()
        if self.voice_enabled():
            self.start_listening()

    # --- Voix -------------------------------------------------------------------

    def _on_models_downloaded(self, result: str) -> None:
        if result or not self.voice.available():
            return
        self.voice.warm_up()
        self._sync_wake()
        if self.settings.get("voice.mode") != "text":
            current = self.hotkey.current
            combo = hotkey_label(current, self.translator) if current else "?"
            self.tray.show_message(self.translator.tr("voice.ready", combo=combo))

    def voice_enabled(self) -> bool:
        """Écoute au raccourci : mode voix choisi et modèles installés
        (sinon le raccourci ouvre simplement la barre de texte)."""
        return self.settings.get("voice.mode") != "text" and self.voice.available()

    def start_listening(self, source=None) -> None:
        if self.state.is_paused:
            if source is not None:
                source.close()
            return  # en pause, le micro reste fermé
        self.bar.show_listening()
        if not self.voice.listen(source):
            self.bar.stop_listening()

    # --- Écoute permanente (« Willow, … ») ---------------------------------------

    def _wake_wanted(self) -> bool:
        """Le micro n'attend « Willow » que si on l'a demandé, hors pause, et jamais
        pendant que Willow parle ou écoute déjà une phrase."""
        return (not self._closing and self.settings.get("voice.wake")
                and self.settings.get("general.first_run_done")
                and self.voice_enabled() and not self.state.is_paused
                and not self._fullscreen
                and self.voice.state is VoiceState.IDLE)

    def _watch_fullscreen(self) -> None:
        """Surveille l'écran seulement si l'écoute permanente en dépend."""
        if (not self._closing and self.settings.get("voice.wake")
                and self.settings.get("voice.pause_fullscreen")):
            if not self.fullscreen_timer.isActive():
                self.fullscreen_timer.start()
                self._fullscreen = fullscreen.is_fullscreen()  # avant d'ouvrir le micro
        else:
            self.fullscreen_timer.stop()
            self._fullscreen = False

    def _check_fullscreen(self) -> None:
        full = fullscreen.is_fullscreen()
        if full != self._fullscreen:
            self._fullscreen = full
            log.info("Plein écran : %s", "oui" if full else "non")
            self._sync_wake()

    def _sync_wake(self) -> None:
        self._watch_fullscreen()
        if self._wake_wanted():
            self.wake.start()
        else:
            self.wake.stop()

    def _is_wake_command(self, text: str) -> bool:
        """Vraie commande ou raccourci perso ? N'exécute rien (thread de l'écoute)."""
        if self.dispatcher.shortcuts is not None and self.dispatcher.shortcuts.match(text)[0]:
            return True
        if self.dispatcher.split_chain(text):
            return True
        result = self.dispatcher.brain.parse(text)
        # « Willow, oui » sans question posée ne veut rien dire.
        return result.understood and result.intent not in (YES, NO)

    def _on_wake(self, text: str, boosted: bool) -> None:
        source = self.wake.take() if not text else None
        if not self._wake_wanted() or (not text and source is None):
            if source is not None:
                source.close()
            return  # raccourci, pause ou réglage changé entre-temps
        log.info("Willow appelé (%s)", "commande" if text else "nom seul")
        if not self.bar.isVisible():
            self.bar.open(activate=False)
            self._bar_idle = 0
            self.wake_bar_timer.start()
        if self.settings.get("voice.wake_animation"):
            self.bar.pulse()
        if self.settings.get("voice.wake_sound"):
            self.voice.signal_wake()
        if text:
            self.voice.last_was_boosted = boosted
            self._on_heard(text)
        else:
            self._woken_alone = True
            if (self.settings.get("voice.wake_reply")
                    and not self.voice.already_speaking(source)):
                # « Oui ? » : micro fermé pendant que Willow parle, puis il écoute.
                source.close()
                self._listen_after_speech = True
                self.voice.speak(self.translator.tr("voice.wake_reply"))
            else:
                self.start_listening(source)

    def _on_wake_bar_tick(self) -> None:
        if not self.bar.isVisible() or self.bar.isActiveWindow():
            self.wake_bar_timer.stop()  # fermée, ou reprise en main d'un clic
            return
        if self.voice.state is not VoiceState.IDLE or self.bar.edit.isReadOnly():
            self._bar_idle = 0  # Willow parle, écoute ou travaille
            return
        self._bar_idle += 1
        limit = WAKE_BAR_SECONDS if self._question is None else WAKE_QUESTION_SECONDS
        if self._bar_idle >= limit:
            self.bar.hide()

    def _on_voice_state(self, state: VoiceState) -> None:
        self._react_to_voice_state(state)
        self._sync_wake()

    def _react_to_voice_state(self, state: VoiceState) -> None:
        if state is VoiceState.TRANSCRIBING:
            self.bar.show_transcribing()
        elif state is VoiceState.IDLE:
            if self.bar.is_listening:
                self.bar.stop_listening()
            if self._listen_after_speech:
                # Question dite : on écoute la réponse dès que Willow se tait.
                self._listen_after_speech = False
                if self.bar.isVisible() and self.voice_enabled():
                    self.start_listening()

    def _on_heard(self, text: str) -> None:
        if not self.bar.isVisible() or self.state.is_paused:
            return  # barre refermée entre-temps : on n'exécute rien
        self._woken_alone = False
        self.bar.show_heard(text)
        self._spoken_turn = True
        question, self._question = self._question, None
        if question is None:
            self.runner.submit(text)
        elif question.kind is ResponseKind.CONFIRM:
            self._answer_confirmation_by_voice(question, text)
        else:
            self._answer_choice_by_voice(question, text)

    def _answer_confirmation_by_voice(self, question: Response, text: str) -> None:
        reply = self.replies.confirmation(text)
        log.info("Réponse dite à une confirmation : %s", reply.value)
        if reply is Reply.YES and self.voice.last_was_boosted:
            # Son amplifié : Whisper a pu inventer un « oui » dans le souffle
            # (c'est un mot de sa phrase d'exemple). On n'éteint rien là-dessus.
            log.info("Oui trop faible : redemandé")
            self._ask_again(question, "voice.confirm_too_quiet")
        elif reply is Reply.YES:
            self.runner.answer_confirmation(True)
        elif reply is Reply.NO:
            self.runner.answer_confirmation(False)
        elif reply is Reply.OTHER:
            self.runner.submit(text)  # nouvelle commande : la question est abandonnée
        else:
            self._ask_again(question, "voice.confirm_again")

    def _answer_choice_by_voice(self, question: Response, text: str) -> None:
        reply, index = self.replies.choice(text, [c.label for c in question.choices])
        log.info("Réponse dite à un choix : %s", reply.value)
        if reply is Reply.CHOICE:
            self.runner.answer_choice(index)
        elif reply in (Reply.NO, Reply.OTHER):
            self.runner.submit(text)  # « annule » ou autre commande : le répartiteur s'en charge
        else:
            self._ask_again(question, "voice.choice_again")

    def _ask_again(self, question: Response, key: str) -> None:
        """Réponse pas claire : Willow redemande et ne fait rien. Deux fois au plus."""
        self._spoken_turn = False
        self._question_tries += 1
        if self._question_tries > MAX_VOICE_RETRIES:
            self.runner.clear_pending()
            self._question_tries = 0
            text = self.translator.tr("voice.dialog_dropped")
            self.bar.show_answer(text)
            self._say(text)
            return
        again = self.translator.tr(key, count=len(question.choices))
        self._show_question(question, f"{again}\n{question.text}")
        self._question = question
        self._listen_after(self._say(again))

    def _show_question(self, question: Response, text: str) -> None:
        if question.kind is ResponseKind.CONFIRM:
            self.bar.show_confirmation(text)
        else:
            self.bar.show_choices(text, [c.label for c in question.choices])

    def _say(self, text: str) -> bool:
        """Dit un texte si les réponses parlées sont activées. True si Willow parle."""
        if not self.settings.get("voice.speak"):
            return False
        self.voice.speak(text)
        return True

    def _listen_after(self, speaking: bool) -> None:
        """Écoute la réponse : après la phrase de Willow, ou tout de suite s'il se tait."""
        if speaking:
            self._listen_after_speech = True
        elif self.voice_enabled():
            QTimer.singleShot(0, self._listen_for_answer)

    def _listen_for_answer(self) -> None:
        if self.bar.isVisible() and self._question is not None:
            self.start_listening()

    def _on_voice_failed(self, key: str) -> None:
        self.bar.stop_listening()
        woken, self._woken_alone = self._woken_alone, False
        if not self.bar.isVisible():
            return
        question = self._question
        if (woken and key == "voice.no_speech" and question is None
                and self.wake_bar_timer.isActive()):
            self.bar.hide()  # « Willow » entendu à tort, ou plus rien à dire : discret
            return
        if question is not None and key == "voice.no_speech":
            # Silence pendant une question : elle reste affichée (boutons, raccourci).
            self._show_question(question, f"{self.translator.tr(key)}\n{question.text}")
        elif question is not None and key == "voice.not_understood":
            self._question = None
            self._ask_again(question, "voice.confirm_again" if question.kind is ResponseKind.CONFIRM
                            else "voice.choice_again")
        else:
            self.bar.show_error(self.translator.tr(key))
            self._forget_question()

    def _forget_question(self) -> None:
        self._question = None
        self._question_tries = 0
        self._listen_after_speech = False
        self._woken_alone = False

    def _on_typing(self) -> None:
        self._listen_after_speech = False
        if self.bar.is_listening:
            self.voice.cancel()
            self.bar.stop_listening()
        self.voice.stop_speaking()

    def _on_bar_closed(self) -> None:
        self.wake_bar_timer.stop()
        self._forget_question()
        self.voice.cancel()
        self.voice.stop_speaking()

    def _mute_if_paused(self) -> None:
        if self.state.is_paused:
            self._listen_after_speech = False
            self.voice.cancel()
            self.voice.stop_speaking()
        self._sync_wake()

    def _on_typed(self, text: str) -> None:
        self._typed(self.runner.submit, text)

    def _typed(self, action, value) -> None:
        self._spoken_turn = False
        self._forget_question()
        self.voice.stop_speaking()
        action(value)

    def _speak_response(self, response: Response) -> None:
        """Willow ne parle que si on lui a parlé ; une question dite attend sa réponse dite.

        Toute question affichée est retenue, même tapée : une réponse dite plus
        tard (raccourci) passe alors par la règle stricte du « oui » net."""
        spoken, self._spoken_turn = self._spoken_turn, False
        asks = response.kind in (ResponseKind.CONFIRM, ResponseKind.CHOICES)
        if asks:
            self._question = response
            self._question_tries = 0
        else:
            self._forget_question()
        if not spoken or response.kind is ResponseKind.SILENT or response.app_command == "quit":
            return
        labels = [c.label for c in response.choices] if response.kind is ResponseKind.CHOICES else None
        speaking = self._say(spoken_text(response.text, labels))
        if asks:
            self._listen_after(speaking)

    # --- Réponses ----------------------------------------------------------------

    def show_response(self, response: Response) -> None:
        """Affiche la réponse d'une commande (thread de l'interface)."""
        self._speak_response(response)
        command = response.app_command
        if command == "quit":
            self.quit()
            return
        if command == "pause":
            self.state.pause()
        elif command == "resume":
            self.state.resume()
        elif command == "settings":
            self.open_settings()

        kind = response.kind
        if kind is ResponseKind.SILENT:
            # Action réussie : rien à dire, la barre se referme.
            self.bar.set_busy(False)
            self.bar.hide()
        elif kind is ResponseKind.ANSWER:
            self.bar.show_answer(response.text)
        elif kind is ResponseKind.ERROR:
            self.bar.show_error(response.text)
            if not self.bar.isVisible():
                # Barre refermée entre-temps (une appli s'est ouverte devant) : une
                # erreur est toujours signalée.
                self.notifier(response.text)
        elif kind is ResponseKind.CONFIRM:
            self.bar.show_confirmation(response.text)
        elif kind is ResponseKind.CHOICES:
            self.bar.show_choices(response.text, [c.label for c in response.choices])

    # --- Panneau et réglages ---------------------------------------------------

    def open_settings(self, page: str | None = None) -> None:
        if self.panel is None:
            self.panel = SettingsWindow(self.settings, self.translator,
                                        lambda: self.hotkey.current,
                                        clear_history=self.clear_history,
                                        voice=self.voice, downloader=self.downloader,
                                        updater=self.updater, account=self.account,
                                        shortcut_checker=ShortcutChecker(self.dispatcher))
            self.panel.quit_requested.connect(lambda: self.quit())
        if page:
            self.panel.show_page(page)
        self.panel.show()
        self.panel.raise_()
        self.panel.activateWindow()

    def _rebuild_panel(self) -> None:
        """Recrée le panneau (changement de langue ou de ton) à la même page."""
        if self.panel is None:
            return
        was_visible = self.panel.isVisible()
        page = self.panel.current_page_name()
        geometry = self.panel.geometry()
        self.panel.close()
        self.panel.deleteLater()
        self.panel = None
        if was_visible:
            self.open_settings(page)
            self.panel.setGeometry(geometry)

    def _on_setting_changed(self, key: str, value) -> None:
        log.info("Réglage modifié : %s", key)
        if key == "general.language":
            self.translator.language = resolve_language(value)
        elif key == "personality.tone":
            self.translator.tone = value
        elif key == "general.hotkey":
            self.apply_hotkey_setting()
            return
        elif key == "general.autostart":
            self.apply_autostart_setting()
            return
        elif key == "voice.mode":
            if value == "text":
                self.voice.cancel()
            else:
                self.voice.warm_up()
            self._sync_wake()
            return
        elif key in ("voice.wake", "voice.pause_fullscreen", "general.first_run_done"):
            self._sync_wake()
            return
        elif key == "voice.microphone":
            self.wake.stop()  # rouvert avec le nouveau micro
            self._sync_wake()
            return
        elif key == forbidden.SETTING:
            self._safely(self.history.purge_forbidden, "oubli des dossiers interdits")
            return
        else:
            return
        self.tray.retranslate()
        self.bar.retranslate()
        # Différé : on est peut-être dans un signal d'une liste du panneau, qu'on
        # ne peut pas détruire pendant qu'elle émet.
        QTimer.singleShot(0, self._rebuild_panel)

    def show_first_run(self) -> None:
        """Premier lancement : quelques réglages, puis comment ouvrir la barre."""
        from willow.ui.first_run import FirstRunDialog

        self.voice.cancel()
        self.first_run = FirstRunDialog(self.settings, self.translator,
                                        lambda: self.hotkey.current,
                                        downloader=self.downloader,
                                        with_account=self.account.state != ACCOUNT_OFF)
        self.first_run.account_requested.connect(lambda: self.open_settings("account"))
        self.first_run.finished.connect(lambda *_: self._first_run_done())
        self.first_run.show()
        self.first_run.raise_()
        self.first_run.activateWindow()

    def _first_run_done(self) -> None:
        current = self.hotkey.current
        combo = hotkey_label(current, self.translator) if current else "?"
        key = "first_run.ready_voice" if self.voice_enabled() else "first_run.ready"
        if self.voice_enabled() and self.settings.get("voice.wake"):
            key = "first_run.ready_wake"
        self.tray.show_message(self.translator.tr(key, combo=combo))

    def apply_autostart_setting(self) -> None:
        """Registre en accord avec le réglage (et chemin à jour si le projet a bougé)."""
        self._safely(lambda: autostart.apply(self.settings.get("general.autostart")),
                     "démarrage avec Windows")

    def clear_history(self) -> None:
        self._safely(self.history.clear, "effacement de l'historique")
        self.bar.clear_history()

    @staticmethod
    def _safely(action, label: str) -> None:
        try:
            action()
        except Exception:
            log.exception("Échec : %s", label)

    # --- Divers ---------------------------------------------------------------

    def _allow_ctrl_c(self) -> None:
        """Ctrl+C dans la console ferme Willow proprement (utile en développement)."""
        if sys.stderr is None:
            return
        signal.signal(signal.SIGINT, lambda *_: self.qt_app.quit())
        # Qt bloque Python dans sa boucle : un minuteur lui rend la main pour voir le signal.
        timer = QTimer(self.qt_app)
        timer.timeout.connect(lambda: None)
        timer.start(250)
