---
name: ship-pr
description: "Zamyka pracę przed PR: aislop, dupehound, review logiki, code-simplifier, testy, bramka CI. Użyj zawsze przed otwarciem lub aktualizacją pull requesta."
---

# Ship PR

Wykonaj po kolei na zmianach względem gałęzi bazowej. Nie pomijaj kroków.

1. **aislop:** `npx aislop scan --changes --base <baza>`. Najpierw `npx aislop fix --safe --changes --base <baza>`, resztę popraw ręcznie lub uzasadnij inline (`aislop-ignore-next-line <reguła> -- powód`, tylko gdy naprawdę uzasadnione).
2. **dupehound:** `dupehound check --diff <baza> .`. Każdy znaleziony duplikat: użyj istniejącej implementacji zamiast nowej. Jeśli to fałszywy alarm, sprawdź przez `--explain` i opisz w PR.
3. **Review logiki:** przejdź Fazę 4 ze skilla scalable-feature (duplikacja, warstwa, granice, złożoność, skalowalność) na całym diffie.
4. **code-simplifier:** uruchom agenta code-simplifier z pluginu na plikach zmienionych w tym PR. Przejrzyj jego zmiany; odrzuć te, które zmieniają zachowanie albo wychodzą poza zakres PR.
5. **Testy:** uruchom tylko testy dodane przez ten PR i te, w których obrębie PR zmienił logikę; nie cały zestaw. Wszystkie zielone.
6. **Bramka:** `npx aislop ci --changes --base <baza>` musi przejść.
7. **Opis PR:** co i dlaczego; co reużyto (plik:linia); nowe zależności między modułami (jeśli są); wynik aislop przed/po; zmiany w `docs/ARCHITECTURE.md` / `docs/DOMAIN_MAP.md`, jeśli były potrzebne.

Nie twórz dodatkowych plików .md z podsumowaniem; podsumowanie trafia do opisu PR.
