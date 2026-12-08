"""Testy potoku zapisu: producenci/konsumenci, kolejka, wartownik, blokady SQLite."""

import json
import queue
import sqlite3
import tempfile
import threading
import time
from pathlib import Path

from database import get_connection, initialize_schema
from patient_import import import_patients
from patient_repository import insert_patients
from write_pipeline import BatchWriter, WriterClosedError, _STOP


def make_db(folder):
    db_path = Path(folder) / "t.sqlite3"
    initialize_schema(db_path, Path(folder) / "missing.json")
    return db_path


def patient(i, species="Pies"):
    return {"name": f"P{i}", "species": species, "owner_phone": str(i),
            "medical_visits": [{"visit_date": "2026-01-01", "diagnosis": "x",
                                "cost_pln": 1.0, "is_completed": True}]}


def count(db_path, table="patients"):
    connection = get_connection(db_path)
    try:
        return connection.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
    finally:
        connection.close()


def test_many_producers_many_consumers_nothing_lost():
    with tempfile.TemporaryDirectory() as folder:
        db = make_db(folder)
        producers, per_producer = 8, 150
        with BatchWriter(insert_patients, db, consumers=4, queue_size=10,
                         batch_size=20) as writer:
            def produce(offset):
                for i in range(per_producer):
                    writer.submit(patient(offset * per_producer + i))
            threads = [threading.Thread(target=produce, args=(n,)) for n in range(producers)]
            [t.start() for t in threads]
            [t.join() for t in threads]
        stats = writer.stats()
        assert stats["written"] == producers * per_producer and stats["failed"] == 0
        assert count(db) == producers * per_producer
        assert count(db, "medical_visits") == producers * per_producer
        assert not any(t.is_alive() for t in writer._threads)


def test_bounded_queue_applies_backpressure():
    with tempfile.TemporaryDirectory() as folder:
        db = make_db(folder)
        gate = threading.Event()

        def blocked_handler(connection, items):
            gate.wait(5)
            insert_patients(connection, items)

        writer = BatchWriter(blocked_handler, db, consumers=1, queue_size=3, batch_size=1)
        writer.start()
        try:
            # 1 element w rękach konsumenta + 3 w kolejce; kolejny musi się zatrzymać.
            for i in range(4):
                writer.submit(patient(i), timeout=1)
            try:
                writer.submit(patient(99), timeout=0.1)
                assert False, "kolejka powinna być pełna"
            except queue.Full:
                pass
        finally:
            gate.set()
            writer.close()
        assert count(db) == 4


def test_stop_sentinel_drains_everything_and_gate_closes():
    with tempfile.TemporaryDirectory() as folder:
        db = make_db(folder)
        writer = BatchWriter(insert_patients, db, consumers=3, queue_size=500,
                             batch_size=1000, batch_timeout=30)  # paczka nigdy sama się nie zamknie
        writer.start()
        for i in range(200):
            writer.submit(patient(i))
        writer.close()  # tylko wartownik może wymusić zapis niepełnych paczek
        assert count(db) == 200
        assert writer._queue.empty()
        try:
            writer.submit(patient(0))
            assert False
        except WriterClosedError:
            pass
        assert writer.close()["written"] == 200  # close idempotentne
        assert _STOP is not None


def test_database_is_locked_is_retried():
    with tempfile.TemporaryDirectory() as folder:
        db = make_db(folder)
        blocker = sqlite3.connect(db, check_same_thread=False)
        blocker.execute("BEGIN IMMEDIATE")  # inny "proces" trzyma blokadę zapisu
        released = threading.Timer(0.6, blocker.rollback)
        released.start()
        writer = BatchWriter(insert_patients, db, consumers=2, batch_size=5,
                             busy_timeout=0.05, retry_delay=0.05, max_retries=8)
        writer.start()
        for i in range(10):
            writer.submit(patient(i))
        stats = writer.close()
        released.join()
        blocker.close()
        assert stats["retries"] > 0, stats
        assert stats["written"] == 10 and stats["failed"] == 0, stats
        assert count(db) == 10


def test_poison_record_is_isolated():
    with tempfile.TemporaryDirectory() as folder:
        db = make_db(folder)
        with BatchWriter(insert_patients, db, consumers=2, batch_size=50) as writer:
            for i in range(30):
                writer.submit(patient(i, "Ptak" if i == 7 else "Kot"))
        stats = writer.stats()
        assert stats["written"] == 29 and stats["failed"] == 1, stats
        assert len(writer.failed) == 1 and writer.failed[0][0]["name"] == "P7"
        assert count(db) == 29  # nieudana paczka została wycofana, reszta zapisana osobno


def test_consumer_survives_unexpected_exception():
    with tempfile.TemporaryDirectory() as folder:
        db = make_db(folder)
        writer = BatchWriter(insert_patients, db, consumers=1, batch_size=5)
        original, calls = writer._flush, []

        def flaky_flush(batch):
            calls.append(1)
            if len(calls) == 1:
                raise RuntimeError("awaria wewnętrzna")
            return original(batch)

        writer._flush = flaky_flush
        writer.start()
        for i in range(12):
            writer.submit(patient(i))
        stats = writer.close()
        assert stats["crashes"] == 1, stats
        assert stats["written"] == 12 and count(db) == 12


def test_submit_future_returns_ids_and_errors():
    with tempfile.TemporaryDirectory() as folder:
        db = make_db(folder)
        with BatchWriter(insert_patients, db, consumers=2, batch_size=10,
                         batch_timeout=0.05) as writer:
            good = [writer.submit_future(patient(i)) for i in range(5)]
            bad = writer.submit_future(patient(99, "Ptak"))
            more = writer.submit_future(patient(100))
            ids = [f.result(timeout=5) for f in good + [more]]
            try:
                bad.result(timeout=5)
                assert False, "zły rekord powinien zgłosić wyjątek"
            except sqlite3.IntegrityError:
                pass
        assert len(set(ids)) == 6 and all(isinstance(i, int) for i in ids)
        connection = get_connection(db)
        try:  # ID z Future wskazuje faktycznie zapisany wiersz
            name = connection.execute("SELECT name FROM patients WHERE patient_id = ?",
                                      (ids[0],)).fetchone()[0]
        finally:
            connection.close()
        assert name == "P0" and count(db) == 6


def test_import_patients_end_to_end():
    with tempfile.TemporaryDirectory() as folder:
        db = make_db(folder)
        records = [patient(i) for i in range(100)]
        records[10]["species"] = "Ptak"
        records[20]["name"] = ""
        source = Path(folder) / "in.json"
        source.write_text(json.dumps({"patients": records}), encoding="utf-8")
        result = import_patients(source, producers=4, consumers=3, queue_size=5,
                                 batch_size=10, db_path=db, legacy_path=Path(folder) / "x.json")
        assert result["total"] == 100 and result["written"] == 98
        assert [index for index, _ in result["rejected"]] == [11, 21]
        assert result["failed"] == 0 and not result["producer_errors"]
        assert count(db) == 98


if __name__ == "__main__":
    tests = [
        test_many_producers_many_consumers_nothing_lost,
        test_bounded_queue_applies_backpressure,
        test_stop_sentinel_drains_everything_and_gate_closes,
        test_database_is_locked_is_retried,
        test_poison_record_is_isolated,
        test_consumer_survives_unexpected_exception,
        test_submit_future_returns_ids_and_errors,
        test_import_patients_end_to_end,
    ]
    for test in tests:
        started = time.monotonic()
        test()
        print(f"OK  {test.__name__} ({time.monotonic() - started:.2f}s)")
    print("Wszystkie testy potoku przeszły.")
