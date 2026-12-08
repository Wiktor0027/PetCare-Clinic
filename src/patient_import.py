"""Wsadowy import pacjentów z JSON: wielu producentów -> BatchWriter -> SQLite."""

import json
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path

from database import DEFAULT_DB_PATH, LEGACY_JSON_PATH, initialize_schema
from patient_repository import insert_patients
from write_pipeline import BatchWriter

SPECIES = {"Pies", "Kot", "Gryzon"}


def validate_patient(patient):
    """Sprawdź rekord zanim trafi do kolejki; zgłasza ValueError z opisem."""
    if not isinstance(patient, dict):
        raise ValueError("rekord nie jest obiektem")
    for field in ("name", "owner_phone"):
        if not str(patient.get(field, "")).strip():
            raise ValueError(f"brak pola '{field}'")
    if patient.get("species") not in SPECIES:
        raise ValueError(f"nieznany gatunek: {patient.get('species')!r}")
    visits = patient.get("medical_visits", [])
    if not isinstance(visits, list):
        raise ValueError("'medical_visits' musi być listą")
    for visit in visits:
        try:
            date.fromisoformat(str(visit["visit_date"]))
            if not str(visit["diagnosis"]).strip():
                raise ValueError("pusta diagnoza")
            if float(visit["cost_pln"]) < 0:
                raise ValueError("ujemny koszt")
            visit["is_completed"]
        except (KeyError, TypeError, ValueError) as error:
            raise ValueError(f"niepoprawna wizyta: {error!r}") from None


def _produce(writer, indexed_records):
    """Zadanie jednego producenta: waliduj i wrzucaj do kolejki."""
    submitted, rejected = 0, []
    for index, record in indexed_records:
        try:
            validate_patient(record)
        except ValueError as error:
            rejected.append((index, str(error)))
            continue
        writer.submit(record)  # pełna kolejka = producent czeka (backpressure)
        submitted += 1
    return submitted, rejected


def import_patients(
    path,
    *,
    producers=3,
    consumers=2,
    queue_size=100,
    batch_size=25,
    db_path=DEFAULT_DB_PATH,
    legacy_path=LEGACY_JSON_PATH,
):
    """Zaimportuj pacjentów z pliku JSON i zwróć podsumowanie.

    Plik: {"patients": [...]} albo sama lista. Błędy pliku (brak, zły JSON)
    są zgłaszane wyjątkiem; błędy pojedynczych rekordów trafiają do raportu.
    """
    with Path(path).open(encoding="utf-8-sig") as source:
        data = json.load(source)
    records = data.get("patients", []) if isinstance(data, dict) else data
    if not isinstance(records, list):
        raise ValueError("Oczekiwano listy pacjentów.")

    initialize_schema(db_path, legacy_path)
    indexed = list(enumerate(records, start=1))
    slices = [indexed[i::producers] for i in range(producers)]  # rozdział round-robin

    rejected, producer_errors, submitted = [], [], 0
    with BatchWriter(
        insert_patients, db_path, consumers=consumers,
        queue_size=queue_size, batch_size=batch_size,
    ) as writer:
        with ThreadPoolExecutor(max_workers=producers, thread_name_prefix="import") as pool:
            futures = [pool.submit(_produce, writer, chunk) for chunk in slices if chunk]
            for future in futures:
                try:  # .result() ujawnia wyjątek producenta - nic nie ginie po cichu
                    count, bad = future.result()
                    submitted += count
                    rejected.extend(bad)
                except Exception as error:
                    producer_errors.append(f"{type(error).__name__}: {error}")
        stats = writer.close()
        failed_items = list(writer.failed)

    return {
        "total": len(records),
        "submitted": submitted,
        "written": stats["written"],
        "failed": stats["failed"],
        "retries": stats["retries"],
        "crashes": stats["crashes"],
        "rejected": sorted(rejected),
        "failed_items": failed_items,
        "producer_errors": producer_errors,
    }
