"""Wątek przypominający o nadchodzących i zaległych wizytach."""

import queue
import sqlite3
import threading
from datetime import date, datetime
from pathlib import Path

from sqlite_storage import DEFAULT_DB_PATH


class VaccinationReminderWorker(threading.Thread):
    def __init__(
        self,
        snapshot=None,
        interval=60.0,
        reminder_days=7,
        today_provider=date.today,
        db_path=None,
    ):
        super().__init__(name="vaccination-reminder-worker", daemon=True)
        if interval <= 0:
            raise ValueError("Interwał musi być większy od zera.")
        if reminder_days < 0:
            raise ValueError("Liczba dni przypomnienia nie może być ujemna.")
        if db_path is not None and snapshot is not None:
            raise ValueError("Podaj migawkę albo ścieżkę bazy, nie oba naraz.")

        self.interval = float(interval)
        self.reminder_days = int(reminder_days)
        self._today_provider = today_provider
        self._stop_event = threading.Event()
        self._lock = threading.Lock()
        self._reported_visit_ids = set()
        self.reminders = queue.Queue()
        self.errors = queue.Queue()

        if db_path is not None:
            self._snapshot_provider = self._sqlite_snapshot_provider(db_path)
        elif callable(snapshot):
            self._snapshot_provider = snapshot
        else:
            frozen_snapshot = tuple(dict(row) for row in (snapshot or ()))
            self._snapshot_provider = lambda: frozen_snapshot

    @classmethod
    def from_sqlite(cls, db_path=DEFAULT_DB_PATH, **kwargs):
        """Utwórz worker korzystający z własnego połączenia SQLite tylko do odczytu."""
        return cls(db_path=db_path, **kwargs)

    @staticmethod
    def _sqlite_snapshot_provider(db_path):
        db_uri = f"{Path(db_path).resolve().as_uri()}?mode=ro"

        def read_visits():
            # Każde skanowanie otwiera i zamyka połączenie w wątku roboczym.
            connection = sqlite3.connect(db_uri, uri=True, timeout=0.2)
            connection.row_factory = sqlite3.Row
            try:
                rows = connection.execute("""
                    SELECT v.visit_id, v.patient_id, p.name, p.species,
                           v.visit_date, v.diagnosis, v.is_completed
                    FROM medical_visits AS v
                    JOIN patients AS p ON p.patient_id = v.patient_id
                    WHERE v.is_completed = 0
                    ORDER BY v.visit_date, v.visit_id
                """).fetchall()
                return [dict(row) for row in rows]
            finally:
                connection.close()

        return read_visits

    @property
    def reported_visit_ids(self):
        with self._lock:
            return frozenset(self._reported_visit_ids)

    def scan_once(self):
        """Wykonaj jedno skanowanie i zwróć liczbę nowych przypomnień."""
        today = self._today_provider()
        if isinstance(today, datetime):
            today = today.date()

        new_reminders = 0
        for row in self._snapshot_provider():
            visit = dict(row)
            visit_id = visit.get("visit_id")
            if visit_id is None or bool(visit.get("is_completed", False)):
                continue

            raw_date = visit.get("visit_date")
            try:
                if isinstance(raw_date, datetime):
                    visit_date = raw_date.date()
                elif isinstance(raw_date, date):
                    visit_date = raw_date
                else:
                    visit_date = date.fromisoformat(str(raw_date))
            except (TypeError, ValueError):
                continue

            days_until = (visit_date - today).days
            if days_until > self.reminder_days:
                continue

            diagnosis = str(visit.get("diagnosis", ""))
            is_vaccination = "szczep" in diagnosis.casefold() or "vaccin" in diagnosis.casefold()
            status = "overdue" if days_until < 0 else "upcoming"
            kind = "vaccination" if is_vaccination else "visit"
            label = "szczepienie" if is_vaccination else "wizyta"
            timing = "zaległe" if status == "overdue" else "nadchodzące"
            reminder = {
                "visit_id": visit_id,
                "patient_id": visit.get("patient_id"),
                "patient_name": visit.get("name"),
                "species": visit.get("species"),
                "visit_date": visit_date.isoformat(),
                "diagnosis": diagnosis,
                "kind": kind,
                "status": status,
                "days_until": days_until,
                "message": (
                    f"Przypomnienie: {timing} {label} "
                    f"({diagnosis}) dla {visit.get('name', 'pacjenta')} "
                    f"na {visit_date.isoformat()}"
                ),
            }

            # Sprawdzenie i oznaczenie ID są atomowe względem innych skanów.
            with self._lock:
                if visit_id in self._reported_visit_ids:
                    continue
                self._reported_visit_ids.add(visit_id)
                self.reminders.put(reminder)
            new_reminders += 1

        return new_reminders

    def drain_alerts(self):
        """Odbierz wszystkie aktualnie oczekujące przypomnienia."""
        items = []
        while True:
            try:
                items.append(self.reminders.get_nowait())
            except queue.Empty:
                return items

    def run(self):
        while not self._stop_event.is_set():
            try:
                self.scan_once()
            except Exception as error:
                self.errors.put(error)
            if self._stop_event.wait(self.interval):
                break

    def stop(self):
        """Zatrzymaj worker i obudź go natychmiast z oczekiwania."""
        self._stop_event.set()
        if self.ident is not None and threading.current_thread() is not self:
            self.join(timeout=0.4)
