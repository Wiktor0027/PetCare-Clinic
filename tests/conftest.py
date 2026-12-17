"""Wspólne fikstury i funkcje pomocnicze dla testów PetCare."""

from datetime import date
from pathlib import Path

import pytest

from database import get_connection, initialize_schema
from patient_repository import insert_patients
from worker import VaccinationReminderWorker
from write_pipeline import BatchWriter


@pytest.fixture
def clinic_db(tmp_path):
    """Czysta baza SQLite w osobnym katalogu tymczasowym dla każdego testu.

    Po teście usuwa plik bazy wraz z plikami WAL (sam tmp_path pytest
    przechowuje jeszcze przez kilka kolejnych uruchomień).
    """
    db_path = tmp_path / "petcare.sqlite3"
    initialize_schema(db_path, tmp_path / "missing_legacy.json")
    yield db_path
    for suffix in ("", "-wal", "-shm"):
        Path(f"{db_path}{suffix}").unlink(missing_ok=True)


@pytest.fixture
def make_writer(clinic_db):
    """Fabryka BatchWriterów; po teście zamyka wszystkie, także po błędzie."""
    writers = []

    def factory(handler=insert_patients, **options):
        writer = BatchWriter(handler, clinic_db, **options)
        writers.append(writer)
        return writer

    yield factory
    for writer in writers:
        writer.close()


@pytest.fixture
def make_worker():
    """Fabryka workerów; po teście zatrzymuje uruchomione wątki."""
    workers = []

    def factory(snapshot=None, **options):
        options.setdefault("today_provider", lambda: date(2026, 12, 1))
        worker = VaccinationReminderWorker(snapshot, **options)
        workers.append(worker)
        return worker

    yield factory
    for worker in workers:
        worker.stop()


@pytest.fixture
def make_patient():
    """Fabryka poprawnych rekordów pacjenta z jedną wizytą."""

    def factory(i, species="Pies"):
        return {
            "name": f"P{i}", "species": species, "owner_phone": str(i),
            "medical_visits": [{"visit_date": "2026-01-01", "diagnosis": "x",
                                "cost_pln": 1.0, "is_completed": True}],
        }

    return factory


@pytest.fixture
def count_rows(clinic_db):
    """Zwróć funkcję liczącą wiersze w tabeli testowej bazy."""

    def count(table="patients"):
        connection = get_connection(clinic_db)
        try:
            return connection.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
        finally:
            connection.close()

    return count
