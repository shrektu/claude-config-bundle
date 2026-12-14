---
name: scalable-feature
description: "Workflow nowego featura: najpierw szukaj istniejącego kodu i bibliotek, plan zgodny z ARCHITECTURE.md do akceptacji, potem implementacja i review logiki. Użyj przy każdym nowym ficzerze."
---

# Feature: rozpoznanie → plan → implementacja → review

Cel: nowy feature używa tego, co już jest, i trafia w jedno, właściwe miejsce architektury.

## Faza 1: Rozpoznanie (bez pisania kodu)

1. Przeczytaj `docs/ARCHITECTURE.md` i `docs/DOMAIN_MAP.md`.
2. Znajdź, co już istnieje: podobne funkcje, serwisy, komponenty (szukaj po nazwach domenowych, synonimach, literałach, typach; użyj narzędzia MCP dupehound `check_duplication` dla szkicu nowej funkcji); reguły biznesowe, których feature dotyka; zależności z manifestu, stdlib i framework, które już to umieją (retry, debounce, walidacja, daty, HTTP, kolejki, cache…).
3. **Biblioteki przed własnym kodem:** jeśli w repo nic tego nie robi i trzeba to zaimplementować, najpierw sprawdź, czy nie robi tego za nas biblioteka lub framework — najpierw te, które repo już ma, potem dojrzałe, utrzymywane pakiety do dodania (dokumentacja, rejestr pakietów). Zapisz, co sprawdzono i dlaczego pasuje albo nie pasuje.
4. Wypisz wyniki z plik:linia.

## Faza 2: Plan (STOP, czekaj na akceptację)

- co reużywam (plik:linia) i co rozszerzam,
- co jest nowe i dlaczego nie da się tego zrobić istniejącym kodem ani biblioteką/frameworkiem (każda nowa zależność z nazwą, wersją i uzasadnieniem),
- w którym module trafia nowa logika biznesowa, zgodnie z ARCHITECTURE.md,
- nowe zależności między modułami (domyślnie zero; każdą uzasadnij),
- szacowany rozmiar zmian,
- każdą nową abstrakcję (klasa bazowa, factory, manager, warstwa, interfejs z jedną implementacją) uzasadnij osobno; domyślnie najprostsza rzecz, która działa,
- czy najpierw potrzebny jest mały refaktor (np. zebranie zduplikowanej reguły w jedno miejsce); jeśli tak, to osobny krok przed featurem (skill refactor-slice).

Nie pisz kodu przed akceptacją planu.

## Faza 3: Implementacja

- Trzymaj się planu; odstępstwa zgłaszaj.
- Najpierw cała logika modułu, bez testów i bez TDD.
- Dopiero gdy moduł działa: kilka testów logiki biznesowej całego modułu przez jego publiczne wejścia. Bez testów edge-case'ów pojedynczych metod, szczegółów implementacji i testów dla pokrycia.
- Bez abstrakcji „na przyszłość” i bez konfigurowalności, o którą nikt nie prosił.

## Faza 4: Review logiki na diffie

Dla `git diff` odpowiedz z plik:linia:
1. **Duplikacja:** czy nowa funkcja lub reguła istnieje już w repo albo w zależnościach?
2. **Warstwa:** czy logika biznesowa jest wyłącznie tam, gdzie pozwala ARCHITECTURE.md?
3. **Granice:** czy są importy łamiące reguły zależności lub sięgające do wnętrza innego modułu?
4. **Złożoność:** czy ten sam efekt da się osiągnąć krócej? Zbędne warstwy, typy pośrednie, wrappery, nieużywane parametry, defensywne sprawdzenia rzeczy niemożliwych.
5. **Skalowalność:** czy dodanie kolejnego podobnego przypadku (typ, status, kanał, dostawca) to zmiana w jednym miejscu, czy w wielu?
6. **Testy:** czy to kilka testów logiki całego modułu przez publiczne wejścia? Testy pojedynczych metod, edge-case'ów, szczegółów implementacji i dla pokrycia usuń.

Popraw problemy, potem krótko podsumuj. Jeśli ARCHITECTURE.md okazało się nieaktualne, zaproponuj zmianę. Przed otwarciem PR użyj skilla ship-pr.
