"""Wspólne fikstury dla testów PetCare."""

import pytest

from database import initialize_schema


@pytest.fixture
def clinic_db(tmp_path):
    """Przygotuj osobną bazę SQLite dla testu i oddaj jej ścieżkę.

    Po teście katalog tymczasowy (wraz z plikiem bazy) usuwa pytest.
    """
    db_path = tmp_path / "petcare.sqlite3"
    legacy_path = tmp_path / "missing_legacy.json"
    initialize_schema(db_path, legacy_path)
    yield db_path
