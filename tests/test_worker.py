"""Deterministyczne testy wątku przypominającego o wizytach."""

import sqlite3
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta

import pytest

from patient_repository import PatientRepository

TODAY = date(2026, 12, 1)  # ta sama data co domyślna w fiksturze make_worker


def visit(visit_id, days=0, diagnosis="Szczepienie", is_completed=False, name="Burek"):
    return {
        "visit_id": visit_id, "patient_id": visit_id, "name": name, "species": "Pies",
        "visit_date": (TODAY + timedelta(days=days)).isoformat(),
        "diagnosis": diagnosis, "is_completed": is_completed,
    }


def test_scans_due_visits_and_deduplicates_alerts(make_worker):
    worker = make_worker([
        visit(1, days=-2, diagnosis="Szczepienie przypominające"),
        visit(2, days=3, diagnosis="Kontrola", is_completed=0),
        visit(3, is_completed=True),
        visit(4, days=30, diagnosis="Wizyta"),
    ], reminder_days=7)

    assert worker.scan_once() == 2
    assert worker.scan_once() == 0
    reminders = {item["visit_id"]: item for item in worker.drain_alerts()}
    assert set(reminders) == {1, 2}
    assert reminders[1]["kind"] == "vaccination"
    assert reminders[1]["status"] == "overdue"


@pytest.mark.parametrize("days, diagnosis, kind, status", [
    (-1, "Szczepienie", "vaccination", "overdue"),
    (0, "Vaccination", "vaccination", "upcoming"),
    (7, "Kontrola", "visit", "upcoming"),
])
def test_classifies_reminder(make_worker, days, diagnosis, kind, status):
    worker = make_worker([visit(1, days=days, diagnosis=diagnosis)], reminder_days=7)

    assert worker.scan_once() == 1
    reminder = worker.drain_alerts()[0]
    assert (reminder["kind"], reminder["status"]) == (kind, status)


def test_lock_prevents_duplicate_alerts_during_parallel_scans(make_worker):
    worker = make_worker([visit(42)])

    with ThreadPoolExecutor(max_workers=12) as executor:
        list(executor.map(lambda _: worker.scan_once(), range(100)))

    assert len(worker.drain_alerts()) == 1
    assert worker.reported_visit_ids == frozenset({42})


def test_sqlite_source_and_background_start_stop(tmp_path, clinic_db, make_worker):
    PatientRepository(clinic_db, tmp_path / "missing_legacy.json").save_patient({
        "name": "Milo", "species": "Kot", "owner_phone": "123456789",
        "medical_visits": [{
            "visit_date": "2026-12-03", "diagnosis": "Szczepienie",
            "cost_pln": 50, "is_completed": False,
        }],
    })
    worker = make_worker(db_path=clinic_db, interval=5, reminder_days=7)

    worker.start()
    assert worker.is_alive()
    reminder = worker.reminders.get(timeout=2)
    assert reminder["patient_name"] == "Milo"

    started = time.monotonic()
    worker.stop()  # nie może czekać na koniec 5-sekundowego interwału
    assert time.monotonic() - started < 0.5
    assert not worker.is_alive()


def test_thread_survives_errors_and_reports_them(make_worker):
    calls = []

    def flaky_snapshot():
        calls.append(1)
        if len(calls) <= 2:
            raise sqlite3.OperationalError("database is locked")
        return [visit(1)]

    worker = make_worker(flaky_snapshot, interval=0.01, max_errors=1)
    worker.start()
    reminder = worker.reminders.get(timeout=2)  # po dwóch awariach wątek nadal działa

    assert reminder["visit_id"] == 1
    assert worker.is_alive()
    assert worker.error_count == 2
    assert worker.errors.qsize() == 1  # kolejka błędów jest ograniczona (maxsize=1)
    assert "locked" in str(worker.drain_errors()[0])
    worker.stop()
    assert not worker.is_alive()


def test_bounded_reminder_queue_loses_nothing(make_worker):
    worker = make_worker(
        [visit(i, diagnosis="Kontrola") for i in range(1, 6)], max_pending=2
    )
    seen = set()
    for _ in range(5):
        worker.scan_once()
        seen |= {item["visit_id"] for item in worker.drain_alerts()}

    assert seen == {1, 2, 3, 4, 5}
