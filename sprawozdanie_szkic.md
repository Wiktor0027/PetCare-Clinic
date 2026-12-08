# Sprawozdanie z Zadania Laboratoryjnego nr 
**Przedmiot:** Programowanie w języku Python (`IwIK-S1`)
**Projekt:** PetCare Clinic
**Zespół (Autorzy):**
1. Wiktor Paszyński (nr albumu: 164865) – login Git: `Wiktor0027`
2. Michał Nowak (nr albumu: 164855) – login Git: `Michal-misiek`
**Data oddania:** ..2026

---

## 1. Cel i Zakres Inżynierski Zadania
*

---

## 2. Architektura Rozwiązania i Struktura Modułów
*(Wykaz zrealizowanych plików w katalogu `src/` wraz z przypisaniem ich odpowiedzialności).*
* `src/data.py` – Przechowuje kopię awaryjną bazy danych
* `src/validators.py` – Przechowuje walidatory wprowadzanych danych
* `src/services.py` – Zawiera funkcje dodawania i wyświetlania list
* `src/storage.py` - Odpowiada za wszelką funkcjonalność związaną z operacjami na plikach
* `src/models.py` - Odpowiada za przekształcenie działania programu na model OOP (Object-Oriented Programming)
* `src/test_models.py` - Zawiera testy modułu models
* `src/database.py` - Odpowiada za połączenie z bazą danych
* `src/migrate_database.py` - Migracja bazy danych JSON do SQLite
* `src/sqlite_storage.py` - Odpowiada za obsługę bazy danych SQLite
* `src/test_database.py` - Zawiera testy bazy danych SQLite
* `src/patient_repository.py` - Odpowiada za zarządzanie danymi pacjentów
* `src/analytics.py` - Zawiera wszelką funckjonalność danych analitycznych bazy danych SQLite
* `src/worker.py` - Odpowiada za funkcjonalność wątków w programie
* `src/test_worker.py` - Zawiera testy działania wątków
* `src/write_pipeline.py` - Odpowiada za funkcjonowanie zapisu współbieżnego
* `src/patient_import.py` - Odpowiada za import bazy danych pacjentów z pliku, demonstruje działanie współbieżności
* `src/test_pipeline.py` - Zawiera testy funkcjonalności zapisu współbieżnego
* `src/main.py` – Odpowiada za implementację innych modułów oraz menu CLI
* `src/data/` - Folder wraz z podfolderem "backups" przechowuje bazy danych oraz ich kopie zapasowe, a także powiązane pliki z danymi

---

## 3. Kluczowy Fragment Kodu i Uzasadnienie Inżynierskie
*(Wybrany, najważniejszy lub najciekawszy fragment kodu źródłowego zrealizowany w tym etapie – maksymalnie 15–25 linii).*

```python

```

**Uzasadnienie wyboru:**


---

## 4. Scenariusze Weryfikacji i Wyniki Testów
*(Dowód działania programu w konsoli. Należy przedstawić przynajmniej dwa scenariusze).*

### Scenariusz A: Ścieżka poprawna (Happy Path)
* **Dane wejściowe:** 
* **Oczekiwany i uzyskany wynik:**
```text

```

### Scenariusz B: Obsługa błędów i wartości brzegowych
* **Dane wejściowe (błędne):** 
* **Reakcja programu:**
```text

```

---

## 5. Podział Pracy w Zespole
*(Precyzyjne i uczciwe rozliczenie wkładu obu członków zespołu – weryfikowane z historią commitów `git log`).*
* **Wiktor Paszyński:**
  * Odpowiedzialność za moduły: 
  * Zaimplementowane funkcjonalności: 
  * Liczba wykonanych commitów: 
* **Michał Nowak:**
  * Odpowiedzialność za moduły: 
  * Zaimplementowane funkcjonalności: 
  * Liczba wykonanych commitów: 
