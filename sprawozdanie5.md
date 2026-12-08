# Sprawozdanie z Zadania Laboratoryjnego nr 5
**Przedmiot:** Programowanie w języku Python (`IwIK-S1`)
**Projekt:** PetCare Clinic
**Zespół (Autorzy):**
1. Wiktor Paszyński (nr albumu: 164865) – login Git: `Wiktor0027`
2. Michał Nowak (nr albumu: 164855) – login Git: `Michal-misiek`
**Data oddania:** 08.12.2026

---

## 1. Cel i Zakres Inżynierski Zadania
* Wprowadzenie wątków do programu. Współbieżność zapisu do bazy danych SQLite.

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
        case 14:
            print("\nImport pacjentów z pliku JSON")
            default_path = DATA_DIR / "pacjenci_import.json" # Przykładowe dane, używane jako domyślne w przypadku braku podania nazwy pliku
            raw_path = input(f"Ścieżka pliku [Enter = {default_path.name}]: ").strip()
            try:
                result = import_patients(raw_path or default_path)
            except (OSError, ValueError) as error:
                print(f"\nNie udało się wczytać pliku: {error}")
            except sqlite3.Error as error:
                print(f"\nBłąd bazy danych: {error}")
            else:
                print(f"\nRekordów w pliku: {result['total']}")
                print(f"Zapisano w bazie: {result['written']}")
                print(f"Odrzucono przy walidacji: {len(result['rejected'])}")
                for index, reason in result["rejected"]:
                    print(f"  rekord {index}: {reason}")
                print(f"Błędy zapisu: {result['failed']} | Ponowienia (blokada bazy): {result['retries']}")
                for _, reason in result["failed_items"]:
                    print(f"  {reason}")
                for reason in result["producer_errors"]:
                    print(f"  błąd producenta: {reason}")
            input("\nNaciśnij Enter, aby kontynuować.")
```

**Uzasadnienie wyboru:**
Wyżej przedstawiony kod importuje dane pacjentów z pliku JSON - wykorzystuje do tego funkcjonalność modułu patient_import.py. Jest to o tyle ciekawe, że przy imporcie zwracane są wszelkie błędy - zarówno podstawowe typu brak pliku, jak i dotyczące samej walidacji danych.

---

## 4. Scenariusze Weryfikacji i Wyniki Testów
*(Dowód działania programu w konsoli. Należy przedstawić przynajmniej dwa scenariusze).*

### Scenariusz A: Ścieżka poprawna (Happy Path)
* **Dane wejściowe:** 13, naciśnięcie Enter, 14, data/pacjenci_import.json, naciśnięcie Enter, 0
* **Oczekiwany i uzyskany wynik:**
```text
========================================
   System zarządzania Kliniki PetCare
========================================
1. Wyświetl ofertę zabiegów
2. Dodaj nowy zabieg do oferty
3. Wyświetl ofertę zabiegów - sortowanie wg kryteriów
4. Zaktualizuj ceny
5. Eksportuj ofertę zabiegów do CSV
6. Dodaj pacjenta
7. Odczytaj pacjenta po ID
8. Wyświetl wszystkich pacjentów
9. Raport pacjentów (wizyty i koszty)
10. Raport według gatunków
11. Przychód miesięczny
12. Top pacjenci według kosztów
13. Statystyki katalogu zabiegów
14. Importuj pacjentów z pliku JSON
0. Wyjście z programu
----------------------------------------

Wprowadź swój wybór [0-14]: 13

Statystyki katalogu zabiegów wg kategorii
Kategoria        | Zabiegi  | Aktywne  | Suma cen   | Śr. cena   | Śr. czas 
----------------------------------------------------------------------------
Brak kategorii   | 0        | 0        | 0          | -          | -        
Konsultacje      | 1        | 1        | 300.00     | 300.00     | 1.00     
Profilaktyka     | 2        | 0        | 4.00       | 2.00       | 2.00     
Chirurgia        | 2        | 1        | 4502.99    | 2251.49    | 46.50    

Naciśnij Enter, aby kontynuować.

[PRZYPOMNIENIE] Przypomnienie: zaległe wizyta (nic) dla tester1 na 2000-07-22

[PRZYPOMNIENIE] Przypomnienie: nadchodzące szczepienie (Szczepienie) dla Azor na 2026-12-10

[PRZYPOMNIENIE] Przypomnienie: nadchodzące szczepienie (Szczepienie) dla Azor na 2026-12-10

========================================
   System zarządzania Kliniki PetCare
========================================
1. Wyświetl ofertę zabiegów
2. Dodaj nowy zabieg do oferty
3. Wyświetl ofertę zabiegów - sortowanie wg kryteriów
4. Zaktualizuj ceny
5. Eksportuj ofertę zabiegów do CSV
6. Dodaj pacjenta
7. Odczytaj pacjenta po ID
8. Wyświetl wszystkich pacjentów
9. Raport pacjentów (wizyty i koszty)
10. Raport według gatunków
11. Przychód miesięczny
12. Top pacjenci według kosztów
13. Statystyki katalogu zabiegów
14. Importuj pacjentów z pliku JSON
0. Wyjście z programu
----------------------------------------

Wprowadź swój wybór [0-14]: 14

Import pacjentów z pliku JSON
Ścieżka pliku [Enter = data/pacjenci_import.json]: data/pacjenci_import.json

Rekordów w pliku: 5
Zapisano w bazie: 3
Odrzucono przy walidacji: 2
  rekord 4: nieznany gatunek: 'Ptak'
  rekord 5: brak pola 'name'
Błędy zapisu: 0 | Ponowienia (blokada bazy): 0

Naciśnij Enter, aby kontynuować.

========================================
   System zarządzania Kliniki PetCare
========================================
1. Wyświetl ofertę zabiegów
2. Dodaj nowy zabieg do oferty
3. Wyświetl ofertę zabiegów - sortowanie wg kryteriów
4. Zaktualizuj ceny
5. Eksportuj ofertę zabiegów do CSV
6. Dodaj pacjenta
7. Odczytaj pacjenta po ID
8. Wyświetl wszystkich pacjentów
9. Raport pacjentów (wizyty i koszty)
10. Raport według gatunków
11. Przychód miesięczny
12. Top pacjenci według kosztów
13. Statystyki katalogu zabiegów
14. Importuj pacjentów z pliku JSON
0. Wyjście z programu
----------------------------------------

Wprowadź swój wybór [0-14]: 0
Zamykanie programu. Do widzenia!

Process finished with exit code 0
```

### Scenariusz B: Obsługa błędów i wartości brzegowych
* **Dane wejściowe (błędne):** 14, data/www.jayson (nieistniejący plik), -1 (nieistniejąca pozycja menu CLI), 0
* **Reakcja programu:**
```text
========================================
   System zarządzania Kliniki PetCare
========================================
1. Wyświetl ofertę zabiegów
2. Dodaj nowy zabieg do oferty
3. Wyświetl ofertę zabiegów - sortowanie wg kryteriów
4. Zaktualizuj ceny
5. Eksportuj ofertę zabiegów do CSV
6. Dodaj pacjenta
7. Odczytaj pacjenta po ID
8. Wyświetl wszystkich pacjentów
9. Raport pacjentów (wizyty i koszty)
10. Raport według gatunków
11. Przychód miesięczny
12. Top pacjenci według kosztów
13. Statystyki katalogu zabiegów
14. Importuj pacjentów z pliku JSON
0. Wyjście z programu
----------------------------------------

Wprowadź swój wybór [0-14]: 14

Import pacjentów z pliku JSON
Ścieżka pliku [Enter = data/pacjenci_import.json]: data/www.jayson

Nie udało się wczytać pliku: [Errno 2] No such file or directory: 'data\\www.jayson'

Naciśnij Enter, aby kontynuować.

[PRZYPOMNIENIE] Przypomnienie: zaległe wizyta (nic) dla tester1 na 2000-07-22

[PRZYPOMNIENIE] Przypomnienie: nadchodzące szczepienie (Szczepienie) dla Azor na 2026-12-10

[PRZYPOMNIENIE] Przypomnienie: nadchodzące szczepienie (Szczepienie) dla Azor na 2026-12-10

[PRZYPOMNIENIE] Przypomnienie: nadchodzące szczepienie (Szczepienie) dla Azor na 2026-12-10

========================================
   System zarządzania Kliniki PetCare
========================================
1. Wyświetl ofertę zabiegów
2. Dodaj nowy zabieg do oferty
3. Wyświetl ofertę zabiegów - sortowanie wg kryteriów
4. Zaktualizuj ceny
5. Eksportuj ofertę zabiegów do CSV
6. Dodaj pacjenta
7. Odczytaj pacjenta po ID
8. Wyświetl wszystkich pacjentów
9. Raport pacjentów (wizyty i koszty)
10. Raport według gatunków
11. Przychód miesięczny
12. Top pacjenci według kosztów
13. Statystyki katalogu zabiegów
14. Importuj pacjentów z pliku JSON
0. Wyjście z programu
----------------------------------------

Wprowadź swój wybór [0-14]: -1
Błąd: Wartość < 0

Wprowadź swój wybór [0-14]: 0
Zamykanie programu. Do widzenia!

Process finished with exit code 0
```

---

## 5. Podział Pracy w Zespole
*(Precyzyjne i uczciwe rozliczenie wkładu obu członków zespołu – weryfikowane z historią commitów `git log`).*
* **Wiktor Paszyński:**
  * Odpowiedzialność za moduły: `database.py`, `patient_import.py`, `patient_repository.py`, `worker.py`, `test_worker.py`, `write_pipeline.py`, `test_pipeline.py`, `main.py`
  * Zaimplementowane funkcjonalności: Całość funckjonalności zapisu współbieżnego do bazy danych SQLite wraz z powiązanymi testami, implementacja w menu CLI. Przygotowanie sprawozdania.
  * Liczba wykonanych commitów: 2
* **Michał Nowak:**
  * Odpowiedzialność za moduły: `analytics.py`, `worker.py`, `test_worker.py`, `main.py`
  * Zaimplementowane funkcjonalności: Całość funkcjonalności wątków wraz z powiązanymi testami tej funkcjonalności, implementacja w pętli menu CLI.
  * Liczba wykonanych commitów: 1

## 6. Schemat potoku - kto produkuje, kto konsumuje
 WĄTEK GŁÓWNY (main, menu opcja 14)
   │  import_patients(): wczytuje JSON, dzieli rekordy round-robin
   ▼
 ┌─────────────── ThreadPoolExecutor ───────────────┐
 │  Producent-0   Producent-1   Producent-2  (3)    │   ← PRODUCENCI
 │  waliduj → writer.submit(rekord)                 │     (błędne rekordy
 └───────────────────────┬──────────────────────────┘      → "rejected", nie trafiają dalej)
                         │ put()  (pełna kolejka = producent CZEKA)
                         ▼
              ┌──────────────────────┐
              │ Queue(maxsize=100)   │   FIFO, ograniczona
              └──────────┬───────────┘
                         │ get()
          ┌──────────────┴──────────────┐
          ▼                             ▼
   Konsument-0                    Konsument-1            ← KONSUMENCI (2)
   zbiera paczkę (25 szt. lub 0.2 s)
          │                             │
          └──────────────┬──────────────┘
                         ▼
              with RLock:  1 transakcja = 1 paczka
              (jedno wspólne połączenie, check_same_thread=False)
                         ▼
                 SQLite (WAL)  ◄── czyta: VaccinationReminderWorker
                                   (własne połączenie read-only)

## 7. Schemat - kolejność zamykania wątków
 import_patients()
 │
 1. Producenci kończą pracę
 │     pool.future.result() dla każdego, wyjście z bloku ThreadPoolExecutor
 │     (czeka na wszystkie wątki producentów)
 │
 2. writer.close()
 │   ├─ a) _closed = True            → nowy submit() dostaje WriterClosedError
 │   ├─ b) czeka aż _inflight == 0   → producent zablokowany na pełnej kolejce
 │   │                                  zdąży wrzucić swój element
 │   ├─ c) put(_STOP) × 2            → po jednym na konsumenta, ZA wszystkimi
 │   │                                  elementami (FIFO)
 │   ├─ d) Konsument widzi _STOP:
 │   │     flush niepełnej paczki → task_done() → return
 │   ├─ e) join() obu konsumentów
 │   └─ f) connection.close()        → dopiero gdy żaden konsument już nie pisze
 │
 3. __exit__ woła close() drugi raz → idempotentne, zwraca statystyki
