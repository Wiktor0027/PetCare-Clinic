"""Testy obliczania dawki zależnie od masy i gatunku pacjenta."""

import pytest

from medication import MedicationDoseCalculator


# Wartości są sztucznymi danymi testowymi, a nie zaleceniami dawkowania.
TEST_DOSES_MG_PER_KG = {
    "Pies": 2.5,
    "Kot": 1.2,
    "Gryzon": 0.5,
}


@pytest.mark.parametrize(
    "species, weight_kg, expected_mg",
    [
        ("Pies", 8.0, 20.0),
        ("Kot", 4.0, 4.8),
        ("Gryzon", 0.2, 0.1),
    ],
    ids=["pies", "kot", "gryzon"],
)
def test_calculates_dose_for_species_and_weight(species, weight_kg, expected_mg):
    calculator = MedicationDoseCalculator(TEST_DOSES_MG_PER_KG)

    result = calculator.calculate_mg(weight_kg, species)

    assert result == pytest.approx(expected_mg)


@pytest.mark.parametrize("weight_kg", [0, -1, float("nan"), float("inf")])
def test_rejects_non_positive_or_non_finite_weight(weight_kg):
    calculator = MedicationDoseCalculator(TEST_DOSES_MG_PER_KG)

    with pytest.raises(ValueError, match="Masa pacjenta"):
        calculator.calculate_mg(weight_kg, "Pies")


def test_rejects_species_without_configured_dose():
    calculator = MedicationDoseCalculator(TEST_DOSES_MG_PER_KG)

    with pytest.raises(ValueError, match="Brak skonfigurowanej dawki"):
        calculator.calculate_mg(5.0, "Ptak")


@pytest.mark.parametrize("invalid_rate", [0, -1, float("nan")])
def test_rejects_invalid_dose_rate(invalid_rate):
    with pytest.raises(ValueError, match="musi być dodatnia"):
        MedicationDoseCalculator({"Pies": invalid_rate})
