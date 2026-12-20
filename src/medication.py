"""Proste obliczanie dawki na podstawie masy i gatunku pacjenta."""

import math
from collections.abc import Mapping


class MedicationDoseCalculator:
    """Oblicza dawkę w mg według skonfigurowanej wartości mg/kg dla gatunku.

    Wartości dawek przekazuje aplikacja na podstawie właściwego protokołu
    dla danego leku. Klasa nie zawiera domyślnych zaleceń dawkowania.
    """

    def __init__(self, mg_per_kg_by_species):
        if not isinstance(mg_per_kg_by_species, Mapping) or not mg_per_kg_by_species:
            raise ValueError("Podaj niepustą mapę dawek mg/kg dla gatunków.")

        self._mg_per_kg_by_species = dict(mg_per_kg_by_species)
        for species, rate in self._mg_per_kg_by_species.items():
            if not isinstance(species, str) or not species.strip():
                raise ValueError("Nazwa gatunku nie może być pusta.")
            if (
                isinstance(rate, bool)
                or not isinstance(rate, (int, float))
                or not math.isfinite(rate)
                or rate <= 0
            ):
                raise ValueError(f"Dawka mg/kg dla gatunku {species} musi być dodatnia.")

    def calculate_mg(self, weight_kg, species):
        """Zwróć dawkę w mg; zgłoś ValueError dla błędnej masy lub gatunku."""
        if (
            isinstance(weight_kg, bool)
            or not isinstance(weight_kg, (int, float))
            or not math.isfinite(weight_kg)
            or weight_kg <= 0
        ):
            raise ValueError("Masa pacjenta musi być dodatnią liczbą w kilogramach.")

        if not isinstance(species, str) or species not in self._mg_per_kg_by_species:
            raise ValueError(f"Brak skonfigurowanej dawki dla gatunku {species!r}.")

        return weight_kg * self._mg_per_kg_by_species[species]
