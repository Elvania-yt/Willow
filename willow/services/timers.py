"""Minuteurs en mémoire.

Ils sont perdus si Willow ou le PC s'arrête (cahier des charges) : seuls les
rappels sont sauvegardés.
"""

from __future__ import annotations

import itertools
import threading
import time
from dataclasses import dataclass
from typing import Callable


@dataclass
class Timer:
    id: int
    seconds: int
    ends_at: float  # horloge monotone
    handle: object = None

    def remaining(self, now: float) -> int:
        return max(0, round(self.ends_at - now))


def _thread_scheduler(seconds: float, callback: Callable[[], None]):
    timer = threading.Timer(seconds, callback)
    timer.daemon = True  # ne retient pas Willow à la fermeture
    timer.start()
    return timer


class TimerService:
    def __init__(self, on_done: Callable[[Timer], None] | None = None,
                 scheduler=_thread_scheduler, clock=time.monotonic):
        self.on_done = on_done or (lambda timer: None)
        self._scheduler = scheduler
        self._clock = clock
        self._lock = threading.Lock()
        self._timers: dict[int, Timer] = {}
        self._ids = itertools.count(1)

    def start(self, seconds: int) -> Timer:
        with self._lock:
            timer = Timer(next(self._ids), seconds, self._clock() + seconds)
            self._timers[timer.id] = timer
        timer.handle = self._scheduler(seconds, lambda: self._finish(timer.id))
        return timer

    def _finish(self, timer_id: int) -> None:
        with self._lock:
            timer = self._timers.pop(timer_id, None)
        if timer is not None:  # pas annulé entre-temps
            self.on_done(timer)

    def active(self) -> list[Timer]:
        with self._lock:
            return sorted(self._timers.values(), key=lambda t: t.ends_at)

    def cancel_all(self) -> int:
        with self._lock:
            timers = list(self._timers.values())
            self._timers.clear()
        for timer in timers:
            cancel = getattr(timer.handle, "cancel", None)
            if cancel:
                cancel()
        return len(timers)

    def now(self) -> float:
        return self._clock()
