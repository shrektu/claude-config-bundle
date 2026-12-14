---
name: ship-pr
description: "Zamyka pracę przed PR w ustalonej kolejności: pętla review Codexa, code-simplifier, testy, aislop 100 i brak nowych duplikatów na zmianach PR, dopiero potem PR. Użyj zawsze przed otwarciem lub aktualizacją pull requesta."
---

# Ship PR

Wykonaj po kolei na zmianach względem gałęzi bazowej. Nie pomijaj kroków.

Przed krokiem 1 zanotuj wynik `aislop` zmian PR przed poprawkami (`npx aislop scan --changes --base <baza>`, gdzie `<baza>` to `$(git merge-base origin/<gałąź docelowa PR> HEAD)`) do zestawienia przed/po w opisie PR.

1. **Review Codexa w pętli:** agent `codex-runner` (mode code, `diff_base` = baza; w trybie personal `reviewer-opus`) razem z review logiki z Fazy 4 skilla scalable-feature. Każdą uwagę odtwórz, popraw, puść review ponownie; powtarzaj, aż review przejdzie bez uwag.
2. **code-simplifier:** uruchom agenta code-simplifier z pluginu na plikach zmienionych w tym PR. Przejrzyj jego zmiany; odrzuć te, które zmieniają zachowanie albo wychodzą poza zakres PR — dopiero po zaakceptowanym review.
3. **Testy:** uruchom tylko testy dodane przez ten PR i te, w których obrębie PR zmienił logikę; nie cały zestaw. Wszystkie zielone.
4. **slop_extra, aislop i dupehound na koniec, lokalnie:** najpierw `git fetch origin` (świeża gałąź docelowa i `<baza>`); potem `python3 ~/.claude/bin/slop_extra.py check --changes --base <baza>` (magiczne liczby i dynamiczne `getattr`/`hasattr`/`setattr`, których aislop nie łapie) musi przejść bez wyników — każdy popraw albo wycisz przez `# slop-extra: ignore[REGUŁA] -- powód` tylko gdy naprawdę uzasadnione; potem `npx aislop fix --changes --base <baza>` (bez `--safe`, tylko na zmianach PR; nigdy `-f`); potem `npx aislop scan --changes --base <baza>` musi dać 100 (jeśli `aislop` nie znajdzie obsługiwanych plików źródłowych w zmianach PR, np. tylko Markdown, i nie poda wyniku, próg 100 nie ma zastosowania), a `dupehound check --diff origin/<gałąź docelowa PR> .` nie może zgłosić żadnych nowych duplikatów (zawsze względem gałęzi, do której idzie PR). Przed `dupehound check` zacommituj wszystkie poprawki (check widzi tylko zacommitowany stan; niezacommitowane zmiany przechodzą niezauważone). `check` nie widzi duplikatów powstałych w całości w nowym kodzie PR, więc porównaj też `dupehound scan --all .` na HEAD i na `<baza>` (tymczasowy `git worktree add --detach <katalog> <baza>`, potem `git worktree remove <katalog>): punktowany klaster (bez `[tests, not scored]`) jest nowy, jeśli są w nim co najmniej dwie funkcje, które na bazie nie były razem w jednym klastrze; taki duplikat usuń, a starych par funkcji z klastrów bazy nie ruszaj. Jedyny wyjątek od braku nowych duplikatów to fałszywy alarm potwierdzony przez `dupehound scan --explain <numer klastra>` (numer klastra z `dupehound scan --all .`) i opisany w opisie PR. Inaczej popraw i powtórz ten krok; nigdy nie otwieraj PR z czerwoną bramką — CI nie może być pierwszym miejscem, gdzie bramka pada. `aislop-ignore-next-line <reguła> -- powód` tylko gdy naprawdę uzasadnione. Jeśli ten krok zmienił kod, uruchom ponownie krok 3 (testy); jeśli zmiana wykracza poza formatowanie, wróć do kroku 1 (review).
5. **Bramka:** `python3 ~/.claude/bin/slop_extra.py check --changes --base <baza>`, następnie `npx aislop ci --changes --base <baza>` przechodzą.
6. **Opis PR i otwarcie albo aktualizacja PR:** co i dlaczego; co reużyto (plik:linia); nowe zależności między modułami (jeśli są); wynik aislop przed/po; zmiany w `docs/ARCHITECTURE.md` / `docs/DOMAIN_MAP.md`, jeśli były potrzebne. Przy aktualizacji istniejącego PR zaktualizuj jego opis zamiast otwierać nowy.

Nie twórz dodatkowych plików .md z podsumowaniem; podsumowanie trafia do opisu PR.
