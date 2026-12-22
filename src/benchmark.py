"""Pokaz porównujący grupowanie wizyt i wyszukiwanie z indeksami SQLite."""

import statistics
import sys
import tempfile
import time
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from database import get_connection, initialize_schema
from patient_repository import insert_patients


PATIENT_COUNT = 600
VISITS_PER_PATIENT = 20


def make_data():
    patients = [
        {
            "patient_id": patient_id,
            "name": f"Pacjent {patient_id}",
            "species": "Pies" if patient_id % 2 else "Kot",
        }
        for patient_id in range(1, PATIENT_COUNT + 1)
    ]
    visits = [
        {
            "patient_id": patient_id,
            "visit_date": date(
                2026,
                1 + ((patient_id * VISITS_PER_PATIENT + visit_number) // 28) % 12,
                1 + (patient_id * VISITS_PER_PATIENT + visit_number) % 28,
            ).isoformat(),
            "diagnosis": f"Wizyta {visit_number}",
            "cost_pln": 50.0,
            "is_completed": True,
        }
        for patient_id in range(1, PATIENT_COUNT + 1)
        for visit_number in range(VISITS_PER_PATIENT)
    ]
    return patients, visits


def group_visits_slow(patients, visits):
    """Wersja porównawcza: dla każdego pacjenta przegląda wszystkie wizyty."""
    return [
        {
            **patient,
            "medical_visits": [
                visit for visit in visits if visit["patient_id"] == patient["patient_id"]
            ],
        }
        for patient in patients
    ]


def group_visits_indexed(patients, visits):
    """Wersja O(n): najpierw indeksuje wizyty po ID pacjenta."""
    visits_by_patient: dict[int, list] = {}
    for visit in visits:
        visits_by_patient.setdefault(visit["patient_id"], []).append(visit)

    return [
        {**patient, "medical_visits": visits_by_patient.get(patient["patient_id"], [])}
        for patient in patients
    ]


def elapsed_ms(function, samples=3):
    durations = []
    for _ in range(samples):
        started = time.perf_counter()
        function()
        durations.append((time.perf_counter() - started) * 1000)
    return statistics.median(durations)


def sql_query_ms(connection, sql, params, repetitions=30):
    samples = []
    for _ in range(3):
        started = time.perf_counter()
        for _ in range(repetitions):
            connection.execute(sql, params).fetchall()
        samples.append((time.perf_counter() - started) * 1000 / repetitions)
    return statistics.median(samples)


def query_plan(connection, sql, params):
    return [row["detail"] for row in connection.execute(
        "EXPLAIN QUERY PLAN " + sql, params
    )]


def main():
    patients, visits = make_data()
    before_grouping = group_visits_slow(patients, visits)
    after_grouping = group_visits_indexed(patients, visits)
    if before_grouping != after_grouping:
        raise RuntimeError("Grupowanie przed i po zmianie zwróciło różne wyniki.")

    print("Python: równoważność wyników potwierdzona.")
    print(
        f"Grupowanie O(n²): {elapsed_ms(lambda: group_visits_slow(patients, visits)):.2f} ms"
    )
    print(
        f"Grupowanie O(n):  {elapsed_ms(lambda: group_visits_indexed(patients, visits)):.2f} ms"
    )

    with tempfile.TemporaryDirectory(prefix="petcare-benchmark-") as folder:
        db_path = Path(folder) / "benchmark.sqlite3"
        initialize_schema(db_path, Path(folder) / "missing_legacy.json")
        db = get_connection(db_path)
        try:
            with db:
                records = [
                    {
                        "name": patient["name"],
                        "species": patient["species"],
                        "owner_phone": str(patient["patient_id"]),
                        "medical_visits": [
                            {
                                "visit_date": visit["visit_date"],
                                "diagnosis": visit["diagnosis"],
                                "cost_pln": visit["cost_pln"],
                                "is_completed": visit["is_completed"],
                            }
                            for visit in visits
                            if visit["patient_id"] == patient["patient_id"]
                        ],
                    }
                    for patient in patients
                ]
                insert_patients(db, records)

            db.execute("DROP INDEX idx_medical_visits_patient_id")
            db.execute("DROP INDEX idx_medical_visits_visit_date")
            db.commit()

            patient_sql = "SELECT visit_id FROM medical_visits WHERE patient_id = ?"
            date_sql = """
                SELECT visit_id FROM medical_visits
                WHERE visit_date >= ? AND visit_date <= ?
            """
            patient_params = (PATIENT_COUNT // 2,)
            date_params = ("2026-06-01", "2026-06-07")
            print("\nSQLite, czas pojedynczego zapytania (mediana):")
            print(
                f"patient_id bez indeksu: "
                f"{sql_query_ms(db, patient_sql, patient_params):.3f} ms"
            )
            print(
                f"visit_date bez indeksu: "
                f"{sql_query_ms(db, date_sql, date_params):.3f} ms"
            )

            db.execute("""
                CREATE INDEX idx_medical_visits_patient_id
                ON medical_visits(patient_id)
            """)
            db.execute("""
                CREATE INDEX idx_medical_visits_visit_date
                ON medical_visits(visit_date)
            """)
            db.execute("ANALYZE medical_visits")
            db.commit()

            print(
                f"patient_id z indeksem: "
                f"{sql_query_ms(db, patient_sql, patient_params):.3f} ms"
            )
            print(
                f"visit_date z indeksem: "
                f"{sql_query_ms(db, date_sql, date_params):.3f} ms"
            )
            print("\nEXPLAIN QUERY PLAN:")
            for label, sql, params in (
                ("patient_id", patient_sql, patient_params),
                ("visit_date", date_sql, date_params),
            ):
                print(f"{label}:")
                for detail in query_plan(db, sql, params):
                    print(f"  {detail}")
        finally:
            db.close()


if __name__ == "__main__":
    main()
