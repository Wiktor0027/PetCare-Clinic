"""Deterministyczne testy wątku przypominającego o wizytach."""

from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
import tempfile
import time
from pathlib import Path

from database import initialize_schema
from patient_repository import PatientRepository
from worker import VaccinationReminderWorker


def test_scans_due_visits_and_deduplicates_alerts():
    today = date(2026, 12, 1)
    snapshot = [
        {
            "visit_id": 1, "patient_id": 10, "name": "Luna", "species": "Kot",
            "visit_date": (today - timedelta(days=2)).isoformat(),
            "diagnosis": "Szczepienie przypominające", "is_completed": False,
        },
        {
            "visit_id": 2, "patient_id": 11, "name": "Reksio", "species": "Pies",
            "visit_date": (today + timedelta(days=3)).isoformat(),
            "diagnosis": "Kontrola", "is_completed": 0,
        },
        {
            "visit_id": 3, "patient_id": 12, "name": "Mika", "species": "Kot",
            "visit_date": today.isoformat(), "diagnosis": "Szczepienie",
            "is_completed": True,
        },
        {
            "visit_id": 4, "patient_id": 13, "name": "Figa", "species": "Kot",
            "visit_date": (today + timedelta(days=30)).isoformat(),
            "diagnosis": "Wizyta", "is_completed": False,
        },
    ]
    worker = VaccinationReminderWorker(
        snapshot, interval=5, reminder_days=7, today_provider=lambda: today
    )

    assert worker.scan_once() == 2
    assert worker.scan_once() == 0
    reminders = worker.drain_alerts()
    assert {reminder["visit_id"] for reminder in reminders} == {1, 2}
    assert next(item for item in reminders if item["visit_id"] == 1)["kind"] == "vaccination"
    assert next(item for item in reminders if item["visit_id"] == 1)["status"] == "overdue"


def test_lock_prevents_duplicate_alerts_during_parallel_scans():
    today = date(2026, 12, 1)
    snapshot = [{
        "visit_id": 42, "patient_id": 7, "name": "Burek", "species": "Pies",
        "visit_date": today.isoformat(), "diagnosis": "Szczepienie",
        "is_completed": False,
    }]
    worker = VaccinationReminderWorker(snapshot, today_provider=lambda: today)

    with ThreadPoolExecutor(max_workers=12) as executor:
        list(executor.map(lambda _: worker.scan_once(), range(100)))

    assert len(worker.drain_alerts()) == 1
    assert worker.reported_visit_ids == frozenset({42})


def test_sqlite_source_and_background_start_stop():
    with tempfile.TemporaryDirectory() as folder:
        db_path = Path(folder) / "clinic.sqlite3"
        initialize_schema(db_path, Path(folder) / "missing.json")
        PatientRepository(db_path, Path(folder) / "missing.json").save_patient({
            "name": "Milo", "species": "Kot", "owner_phone": "123456789",
            "medical_visits": [{
                "visit_date": "2026-12-03", "diagnosis": "Szczepienie",
                "cost_pln": 50, "is_completed": False,
            }],
        })
        worker = VaccinationReminderWorker.from_sqlite(
            db_path, interval=5, reminder_days=7,
            today_provider=lambda: date(2026, 12, 1),
        )
        worker.start()
        assert worker.is_alive()
        reminder = worker.reminders.get(timeout=0.5)
        assert reminder["patient_name"] == "Milo"

        started = time.monotonic()
        worker.stop()
        elapsed = time.monotonic() - started
        assert elapsed < 0.5
        assert not worker.is_alive()


if __name__ == "__main__":
    tests = [
        test_scans_due_visits_and_deduplicates_alerts,
        test_lock_prevents_duplicate_alerts_during_parallel_scans,
        test_sqlite_source_and_background_start_stop,
    ]
    for test in tests:
        test()
        print(f"OK  {test.__name__}")
    print("Wszystkie testy workera przeszły.")
