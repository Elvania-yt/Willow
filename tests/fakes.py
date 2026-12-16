"""Faux services pour les tests : enregistrent les appels au lieu d'agir."""

from __future__ import annotations


class FakeSystem:
    """Remplace willow.services.system_control."""

    def __init__(self, volume: int = 40, brightness: int | None = 70, muted: bool = False):
        self.calls: list[tuple] = []
        self.volume = volume
        self.brightness = brightness
        self.muted = muted
        self.fail: set[str] = set()

    def _record(self, name, *args):
        if name in self.fail:
            raise OSError(f"{name} a échoué (faux)")
        self.calls.append((name, *args))

    def press_media_key(self, name):
        self._record("press_media_key", name)

    def get_volume(self):
        return self.volume

    def set_volume(self, percent):
        self._record("set_volume", percent)
        self.volume = max(0, min(100, percent))
        if percent > 0:
            self.muted = False

    def is_muted(self):
        return self.muted

    def set_mute(self, muted):
        self._record("set_mute", muted)
        self.muted = muted

    def get_brightness(self):
        from willow.services.system_control import BrightnessUnavailable

        if self.brightness is None:
            raise BrightnessUnavailable("pas d'écran réglable (faux)")
        return self.brightness

    def set_brightness(self, percent):
        from willow.services.system_control import BrightnessUnavailable

        if self.brightness is None:
            raise BrightnessUnavailable("pas d'écran réglable (faux)")
        self._record("set_brightness", percent)
        self.brightness = max(0, min(100, percent))

    def lock_workstation(self):
        self._record("lock_workstation")

    def shutdown_computer(self):
        self._record("shutdown_computer")

    def restart_computer(self):
        self._record("restart_computer")
