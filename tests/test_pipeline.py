"""Testy potoku zapisu: producenci/konsumenci, kolejka, wartownik, blokady SQLite."""

import json
import queue
import sqlite3
import threading

import pytest

from database import get_connection
from patient_import import import_patients
from write_pipeline import BatchWriter, WriterClosedError
from patient_repository import insert_patients


def test_many_producers_many_consumers_nothing_lost(make_writer, make_patient, count_rows):
    producers, per_producer = 8, 150
    with make_writer(consumers=4, queue_size=10, batch_size=20) as writer:
        def produce(offset):
            for i in range(per_producer):
                writer.submit(make_patient(offset * per_producer + i))

        threads = [threading.Thread(target=produce, args=(n,)) for n in range(producers)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()

    stats = writer.stats()
    assert stats["written"] == producers * per_producer
    assert stats["failed"] == 0
    assert count_rows() == producers * per_producer
    assert count_rows("medical_visits") == producers * per_producer
    assert not any(t.is_alive() for t in writer._threads)


def test_bounded_queue_applies_backpressure(make_writer, make_patient, count_rows):
    gate = threading.Event()

    def blocked_handler(connection, items):
        gate.wait(5)
        insert_patients(connection, items)

    writer = make_writer(blocked_handler, consumers=1, queue_size=3, batch_size=1).start()
    try:
        # 1 element w rękach konsumenta + 3 w kolejce; kolejny musi się zatrzymać.
        for i in range(4):
            writer.submit(make_patient(i), timeout=1)
        with pytest.raises(queue.Full):
            writer.submit(make_patient(99), timeout=0.1)
    finally:
        gate.set()
    writer.close()
    assert count_rows() == 4


def test_stop_sentinel_drains_everything_and_gate_closes(make_writer, make_patient, count_rows):
    # batch_timeout=30: niepełna paczka sama się w tym czasie nie zamknie.
    writer = make_writer(consumers=3, queue_size=500, batch_size=1000,
                         batch_timeout=30).start()
    for i in range(200):
        writer.submit(make_patient(i))
    writer.close()  # tylko wartownik może wymusić zapis niepełnych paczek

    assert count_rows() == 200
    assert writer._queue.empty()
    with pytest.raises(WriterClosedError):
        writer.submit(make_patient(0))
    assert writer.close()["written"] == 200  # close idempotentne


def test_database_is_locked_is_retried(clinic_db, make_writer, make_patient, count_rows):
    blocker = sqlite3.connect(clinic_db, check_same_thread=False)
    blocker.execute("BEGIN IMMEDIATE")  # inny "proces" trzyma blokadę zapisu
    release = threading.Timer(0.6, blocker.rollback)
    release.start()
    try:
        writer = make_writer(consumers=2, batch_size=5, busy_timeout=0.05,
                             retry_delay=0.05, max_retries=8).start()
        for i in range(10):
            writer.submit(make_patient(i))
        stats = writer.close()
    finally:
        release.join()
        blocker.close()

    assert stats["retries"] > 0, stats
    assert stats["written"] == 10 and stats["failed"] == 0, stats
    assert count_rows() == 10


def test_poison_record_is_isolated(make_writer, make_patient, count_rows):
    with make_writer(consumers=2, batch_size=50) as writer:
        for i in range(30):
            writer.submit(make_patient(i, "Ptak" if i == 7 else "Kot"))

    stats = writer.stats()
    assert stats["written"] == 29 and stats["failed"] == 1, stats
    assert len(writer.failed) == 1 and writer.failed[0][0]["name"] == "P7"
    assert count_rows() == 29  # nieudana paczka została wycofana, reszta zapisana osobno


def test_consumer_survives_unexpected_exception(
    monkeypatch, make_writer, make_patient, count_rows
):
    writer = make_writer(consumers=1, batch_size=5)
    original, calls = writer._flush, []

    def flaky_flush(batch):
        calls.append(1)
        if len(calls) == 1:
            raise RuntimeError("awaria wewnętrzna")
        return original(batch)

    monkeypatch.setattr(writer, "_flush", flaky_flush)
    writer.start()
    for i in range(12):
        writer.submit(make_patient(i))
    stats = writer.close()

    assert stats["crashes"] == 1, stats
    assert stats["written"] == 12 and count_rows() == 12


def test_submit_future_returns_ids_and_errors(clinic_db, make_writer, make_patient, count_rows):
    with make_writer(consumers=2, batch_size=10, batch_timeout=0.05) as writer:
        good = [writer.submit_future(make_patient(i)) for i in range(5)]
        bad = writer.submit_future(make_patient(99, "Ptak"))
        more = writer.submit_future(make_patient(100))
        ids = [future.result(timeout=5) for future in good + [more]]
        with pytest.raises(sqlite3.IntegrityError):
            bad.result(timeout=5)

    assert len(set(ids)) == 6 and all(isinstance(i, int) for i in ids)
    connection = get_connection(clinic_db)
    try:  # ID z Future wskazuje faktycznie zapisany wiersz
        name = connection.execute(
            "SELECT name FROM patients WHERE patient_id = ?", (ids[0],)
        ).fetchone()[0]
    finally:
        connection.close()
    assert name == "P0" and count_rows() == 6


def test_import_patients_end_to_end(tmp_path, clinic_db, make_patient, count_rows):
    records = [make_patient(i) for i in range(100)]
    records[10]["species"] = "Ptak"
    records[20]["name"] = ""
    source = tmp_path / "in.json"
    source.write_text(json.dumps({"patients": records}), encoding="utf-8")

    result = import_patients(
        source, producers=4, consumers=3, queue_size=5, batch_size=10,
        db_path=clinic_db, legacy_path=tmp_path / "missing_legacy.json",
    )

    assert result["total"] == 100 and result["written"] == 98
    assert [index for index, _ in result["rejected"]] == [11, 21]
    assert result["failed"] == 0 and not result["producer_errors"]
    assert count_rows() == 98


@pytest.mark.parametrize("options", [
    {"consumers": 0},
    {"queue_size": 0},
    {"batch_size": 0},
    {"batch_timeout": 0},
    {"retry_delay": -1},
    {"max_retries": -1},
])
def test_writer_rejects_invalid_options(clinic_db, options):
    with pytest.raises(ValueError):
        BatchWriter(insert_patients, clinic_db, **options)
