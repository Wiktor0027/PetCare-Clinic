"""Współbieżny zapis do SQLite: wielu producentów -> kolejka -> wielu konsumentów.

Architektura
------------
    producenci --submit()--> Queue(maxsize) --get()--> konsumenci --paczka--> SQLite
                                  ^                        |
                     backpressure: gdy kolejka             +-- jedno połączenie
                     jest pełna, submit() czeka            +-- chronione RLock

* Kolejka jest ograniczona (maxsize) - szybcy producenci nie zjedzą pamięci,
  tylko zostaną wstrzymani (albo dostaną queue.Full po przekroczeniu timeoutu).
* Zatrzymanie: close() zamyka bramkę dla nowych elementów, czeka na producentów
  będących w trakcie submit(), po czym wrzuca po jednym wartowniku ``_STOP`` na
  konsumenta. Kolejka jest FIFO, więc wartownik trafia ZA wszystkie elementy -
  konsument opróżnia swoją paczkę dopiero po zobaczeniu ``_STOP``, więc nic nie
  ginie.
* SQLite dopuszcza jednego piszącego naraz. Konsumenci współdzielą więc jedno
  połączenie (check_same_thread=False) i serializują zapis przez threading.RLock;
  zapis idzie paczkami (jedna transakcja = do batch_size elementów), co jest o
  rząd wielkości szybsze niż commit po każdym wierszu.
* "database is locked" (np. inny proces trzyma blokadę) nie kończy się błędem:
  paczka jest ponawiana z rosnącym opóźnieniem, a zamek bazy jest w tym czasie
  zwolniony, żeby nie blokować pozostałych wątków.
* Odporność: błąd paczki nie zabija konsumenta. Najpierw paczka jest rozbijana
  na pojedyncze elementy (żeby jeden "zatruty" rekord nie wyrzucił reszty),
  a nieudane trafiają do ``failed``. Dodatkowo pętla ``_run`` łapie każdy
  nieoczekiwany wyjątek, zapisuje go w logu i restartuje pętlę konsumenta.
"""

import logging
import queue
import random
import sqlite3
import threading
import time
from collections import deque
from concurrent.futures import Future
from contextlib import contextmanager

from database import DEFAULT_DB_PATH, get_connection

logger = logging.getLogger("petcare.pipeline")

_STOP = object()  # wartownik: "nic więcej nie będzie, opróżnij paczkę i zakończ"


class WriterClosedError(RuntimeError):
    """Próba dodania elementu do zamkniętego (lub niezałączonego) zapisu."""


def is_lock_error(error):
    """Czy to przejściowy błąd blokady ("database is locked" / "busy")?"""
    return isinstance(error, sqlite3.OperationalError) and any(
        word in str(error).lower() for word in ("locked", "busy")
    )


class BatchWriter:
    """Pula konsumentów zapisujących elementy z kolejki do SQLite paczkami.

    handler(connection, items) wykonuje zapisy dla listy elementów na podanym
    połączeniu. Nie wywołuje commit/rollback - transakcją zarządza BatchWriter
    (cała paczka albo nic), dzięki czemu handler może zgłosić wyjątek, a paczka
    zostanie wycofana. Jeśli handler zwraca listę wyników (po jednym na element,
    w tej samej kolejności), trafiają one do Future z submit_future().
    """

    def __init__(
        self,
        handler,
        db_path=DEFAULT_DB_PATH,
        *,
        consumers=2,
        queue_size=200,
        batch_size=50,
        batch_timeout=0.2,
        max_retries=5,
        retry_delay=0.05,
        busy_timeout=5.0,
        max_failed_kept=1000,
        name="batch-writer",
    ):
        for label, value in (("consumers", consumers), ("queue_size", queue_size),
                             ("batch_size", batch_size)):
            if value < 1:
                raise ValueError(f"{label} musi być >= 1")
        if batch_timeout <= 0 or retry_delay < 0 or max_retries < 0:
            raise ValueError("Niepoprawne parametry czasu / ponowień.")

        self._handler = handler
        self._batch_size = batch_size
        self._batch_timeout = batch_timeout
        self._max_retries = max_retries
        self._retry_delay = retry_delay

        self._queue = queue.Queue(maxsize=queue_size)
        # Jedno połączenie dla wszystkich konsumentów - dostęp tylko pod _db_lock.
        self._connection = get_connection(
            db_path, check_same_thread=False, timeout=busy_timeout
        )
        self._db_lock = threading.RLock()
        self._stats_lock = threading.Lock()
        self._gate = threading.Condition()   # chroni _closed i _inflight
        self._close_lock = threading.Lock()
        self._closed = False
        self._inflight = 0                   # producenci w trakcie submit()
        self._started = False
        self._finished = False

        self._counters = {"written": 0, "failed": 0, "retries": 0, "crashes": 0}
        self.failed = deque(maxlen=max_failed_kept)  # (element, tekst błędu)
        self._threads = [
            threading.Thread(target=self._run, name=f"{name}-{index}", daemon=True)
            for index in range(consumers)
        ]

    # ------------------------------------------------------------------ API

    def start(self):
        with self._gate:
            if self._closed:
                raise WriterClosedError("Zapis został już zamknięty.")
            if not self._started:
                self._started = True
                for thread in self._threads:
                    thread.start()
        return self

    def submit(self, item, timeout=None):
        """Dodaj element do kolejki; przy pełnej kolejce czeka (backpressure).

        Po przekroczeniu timeout zgłasza queue.Full. Po close() zgłasza
        WriterClosedError. Bezpieczne dla wielu producentów naraz.
        """
        self._enqueue(item, None, timeout)

    def submit_future(self, item, timeout=None):
        """Jak submit(), ale zwraca Future z wynikiem handlera dla tego elementu.

        Future rozwiązuje się DOPIERO po commicie paczki: future.result() zwraca
        wynik (np. ID wiersza) albo zgłasza wyjątek zapisu. Zawsze podawaj
        timeout w result(), żeby nie czekać w nieskończoność.
        """
        future = Future()
        self._enqueue(item, future, timeout)
        return future

    def _enqueue(self, item, future, timeout):
        with self._gate:
            if self._closed or not self._started:
                raise WriterClosedError("Zapis nie przyjmuje nowych elementów.")
            self._inflight += 1
        try:
            self._queue.put((item, future), timeout=timeout)
        finally:
            with self._gate:
                self._inflight -= 1
                self._gate.notify_all()

    def flush(self):
        """Zablokuj do chwili, aż wszystko co dodano zostanie zapisane lub odrzucone."""
        self._queue.join()

    def close(self, timeout=30.0):
        """Zamknij bramkę, opróżnij kolejkę wartownikami i zwolnij zasoby."""
        with self._close_lock:
            if self._finished:
                return self.stats()
            with self._gate:
                self._closed = True
                # producent może być zablokowany na pełnej kolejce - konsumenci
                # nadal pracują, więc się doczeka; dopiero potem wolno wysłać _STOP.
                self._gate.wait_for(lambda: self._inflight == 0, timeout)
            if self._started:
                deadline = time.monotonic() + timeout
                for _ in self._threads:
                    self._queue.put(_STOP, timeout=max(0.0, deadline - time.monotonic()))
                for thread in self._threads:
                    thread.join(max(0.0, deadline - time.monotonic()))
            alive = [t.name for t in self._threads if t.is_alive()]
            if alive:
                logger.error("Konsumenci nie zakończyli pracy w czasie: %s", alive)
            else:
                with self._db_lock:
                    self._connection.close()
            self._finished = True
            return self.stats()

    def stats(self):
        with self._stats_lock:
            result = dict(self._counters)
        result["queued"] = self._queue.qsize()
        return result

    @contextmanager
    def locked_connection(self):
        """Bezpieczny dostęp do współdzielonego połączenia (RLock jest wielokrotny)."""
        with self._db_lock:
            yield self._connection

    def __enter__(self):
        return self.start()

    def __exit__(self, exc_type, exc, traceback):
        self.close()
        return False

    # ----------------------------------------------------------- konsumenci

    def _count(self, **deltas):
        with self._stats_lock:
            for key, value in deltas.items():
                self._counters[key] += value

    def _run(self):
        """Pętla wątku: nic, co się wydarzy w środku, nie może jej zakończyć."""
        batch = []  # poza try - przetrwa restart pętli po nieoczekiwanym wyjątku
        while True:
            try:
                if self._consume(batch):
                    return
            except Exception as error:  # ostatnia linia obrony przed cichą śmiercią wątku
                self._count(crashes=1)
                logger.exception("Konsument %s: nieoczekiwany błąd, restart pętli: %s",
                                 threading.current_thread().name, error)
                time.sleep(0.05)  # nie kręć się w kółko przy trwałej awarii

    def _consume(self, batch):
        """Zbieraj elementy w paczkę; zwróć True po otrzymaniu wartownika."""
        deadline = time.monotonic() + self._batch_timeout if batch else None
        while True:
            wait = None if deadline is None else max(0.0, deadline - time.monotonic())
            try:
                item = self._queue.get(timeout=wait)
            except queue.Empty:
                self._flush(batch)       # minął czas - nie trzymaj niepełnej paczki
                deadline = None
                continue
            if item is _STOP:
                self._flush(batch)       # opróżnij to, co zebrane przed wartownikiem
                self._queue.task_done()
                return True
            batch.append(item)
            if deadline is None:
                deadline = time.monotonic() + self._batch_timeout
            if len(batch) >= self._batch_size:
                self._flush(batch)
                deadline = None

    def _flush(self, batch):
        if not batch:
            return
        jobs = list(batch)  # (element, Future albo None)
        items = [item for item, _ in jobs]
        try:
            try:
                results = self._write_with_retry(items)
                self._count(written=len(items))
                self._resolve(jobs, results)
            except Exception as error:
                if len(jobs) == 1:
                    self._dead_letter(items[0], error, jobs[0][1])
                else:
                    logger.warning("Paczka %d elementów nie przeszła (%s) - zapis pojedynczo.",
                                   len(jobs), error)
                    self._write_individually(jobs)
        finally:
            batch.clear()
            for _ in jobs:
                self._queue.task_done()

    @staticmethod
    def _resolve(jobs, results):
        """Przekaż wyniki handlera do Future (po commicie)."""
        usable = isinstance(results, (list, tuple)) and len(results) == len(jobs)
        for index, (_, future) in enumerate(jobs):
            if future is not None and not future.done():
                future.set_result(results[index] if usable else None)

    def _write_individually(self, jobs):
        for item, future in jobs:
            try:
                results = self._write_with_retry([item])
                self._count(written=1)
                self._resolve([(item, future)], results)
            except Exception as error:
                self._dead_letter(item, error, future)

    def _write_with_retry(self, items):
        for attempt in range(self._max_retries + 1):
            try:
                with self._db_lock:
                    with self._connection:  # commit przy sukcesie, rollback przy wyjątku
                        result = self._handler(self._connection, items)
                return result  # dopiero po commicie
            except sqlite3.OperationalError as error:
                if not is_lock_error(error) or attempt == self._max_retries:
                    raise
                self._count(retries=1)
                # Śpimy POZA _db_lock; jitter rozprasza konsumentów ponawiających naraz.
                delay = min(self._retry_delay * (2 ** attempt), 2.0)
                time.sleep(delay + random.uniform(0, delay / 2))

    def _dead_letter(self, item, error, future=None):
        if future is not None and not future.done():
            future.set_exception(error)
        self._count(failed=1)
        self.failed.append((item, f"{type(error).__name__}: {error}"))
        logger.error("Nie zapisano elementu %r: %s", item, error)
