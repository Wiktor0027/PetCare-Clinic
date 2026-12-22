"""Połączenie i schemat bazy danych kliniki."""

import sqlite3
from pathlib import Path

from sqlite_storage import DEFAULT_DB_PATH, LEGACY_JSON_PATH, initialize_database


def get_connection(db_path=DEFAULT_DB_PATH, *, check_same_thread=True, timeout=5.0):
    """Otwórz bazę z włączonymi kluczami obcymi i wierszami dostępnymi po nazwie.

    check_same_thread=False pozwala współdzielić połączenie między wątkami -
    wtedy każdy dostęp MUSI być chroniony zamkiem (patrz write_pipeline.BatchWriter).
    timeout to czas oczekiwania na zwolnienie blokady (busy_timeout), zanim
    SQLite zgłosi "database is locked".
    """
    Path(db_path).parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(
        db_path, timeout=timeout, check_same_thread=check_same_thread
    )
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


def initialize_schema(db_path=DEFAULT_DB_PATH, legacy_path=LEGACY_JSON_PATH):
    """Przygotuj bazę katalogu oraz tabele pacjentów i wizyt."""
    initialize_database(db_path, legacy_path)
    connection = get_connection(db_path)
    try:
        # WAL: czytelnicy (np. wątek przypomnień) nie blokują zapisującego i odwrotnie.
        # Tryb jest trwały w pliku bazy; na nietypowych systemach plików go pomijamy.
        try:
            connection.execute("PRAGMA journal_mode = WAL")
            connection.execute("PRAGMA synchronous = NORMAL")
        except sqlite3.DatabaseError:
            pass
        with connection:
            connection.execute("""
                CREATE TABLE IF NOT EXISTS patients (
                    patient_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL,
                    species TEXT NOT NULL CHECK (species IN ('Pies', 'Kot', 'Gryzon')),
                    owner_phone TEXT NOT NULL
                )
            """)
            connection.execute("""
                CREATE TABLE IF NOT EXISTS medical_visits (
                    visit_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    patient_id INTEGER NOT NULL,
                    visit_date TEXT NOT NULL,
                    diagnosis TEXT NOT NULL,
                    cost_pln REAL NOT NULL CHECK (cost_pln >= 0),
                    is_completed INTEGER NOT NULL CHECK (is_completed IN (0, 1)),
                    FOREIGN KEY (patient_id) REFERENCES patients(patient_id)
                        ON DELETE CASCADE
                )
            """)
            connection.execute("""
                CREATE INDEX IF NOT EXISTS idx_medical_visits_patient_id
                ON medical_visits(patient_id)
            """)
            connection.execute("""
                CREATE INDEX IF NOT EXISTS idx_medical_visits_visit_date
                ON medical_visits(visit_date)
            """)
    finally:
        connection.close()
