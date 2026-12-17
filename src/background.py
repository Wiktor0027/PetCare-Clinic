"""Zadania w tle + bezpieczna kolejka powiadomień dla pętli menu.

Wątki robocze nie wypisują nic na ekran same (psułoby to wpisywanie w menu).
Zamiast tego wysyłają komunikaty do ograniczonej kolejki, a pętla menu
odbiera je przez drain_notifications() przy każdym odświeżeniu menu.
"""

import logging
import queue
import threading
from concurrent.futures import ThreadPoolExecutor
from functools import partial

logger = logging.getLogger("petcare.background")


class BackgroundTasks:
    def __init__(self, max_workers=4, max_notifications=200):
        self._pool = ThreadPoolExecutor(
            max_workers=max_workers, thread_name_prefix="task"
        )
        self._notifications = queue.Queue(maxsize=max_notifications)
        self._lock = threading.Lock()
        self._next_id = 1
        self._active = 0

    @property
    def active(self):
        """Liczba zadań uruchomionych i jeszcze niezakończonych."""
        with self._lock:
            return self._active

    def notify(self, message):
        """Wątkowo-bezpieczne, nieblokujące; przy pełnej kolejce wypada najstarszy."""
        while True:
            try:
                self._notifications.put_nowait(message)
                return
            except queue.Full:
                try:
                    self._notifications.get_nowait()
                except queue.Empty:
                    pass

    def drain_notifications(self):
        messages = []
        while True:
            try:
                messages.append(self._notifications.get_nowait())
            except queue.Empty:
                return messages

    def run(self, label, func, *args, describe=str, **kwargs):
        """Uruchom func w tle i zwróć numer zadania; wynik przyjdzie jako powiadomienie.

        describe(wynik) -> tekst sukcesu. Wyjątek zadania nie ginie: staje się
        powiadomieniem o błędzie.
        """
        with self._lock:
            task_id = self._next_id
            self._next_id += 1
            self._active += 1
        try:
            future = self._pool.submit(func, *args, **kwargs)
        except RuntimeError:  # pula już zamknięta
            with self._lock:
                self._active -= 1
            raise
        future.add_done_callback(partial(self._finished, task_id, label, describe))
        return task_id

    def _finished(self, task_id, label, describe, future):
        try:
            error = future.exception()
            if error is not None:
                logger.error("Zadanie #%d (%s) nie powiodło się: %r", task_id, label, error)
                self.notify(f"[ZADANIE #{task_id}] {label} - BŁĄD: {error}")
            else:
                self.notify(f"[ZADANIE #{task_id}] {label} - zakończone.\n{describe(future.result())}")
        except Exception:  # callback nie może rzucać
            logger.exception("Błąd w podsumowaniu zadania #%d", task_id)
        finally:
            with self._lock:
                self._active -= 1

    def shutdown(self, wait=True):
        """Nie przyjmuj nowych zadań i (domyślnie) poczekaj na trwające."""
        self._pool.shutdown(wait=wait)
