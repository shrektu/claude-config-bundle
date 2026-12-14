---
name: refactor-slice
description: "Bezpieczny refaktor jednego wycinka slopowej logiki biznesowej: testy charakteryzacyjne modułu, konsolidacja zduplikowanych reguł, małe kroki. Użyj, gdy chcesz posprzątać moduł lub regułę."
---

# Refactor slice

Cel: posprzątać JEDEN wycinek (jedną regułę biznesową, moduł albo hotspot) bez zmiany zachowania.

## Zakres

Ustal jeden wycinek. Jeśli nie został podany, weź top hotspot z `docs/DOMAIN_MAP.md` albo zapytaj. Nie sprzątaj niczego poza zakresem; zapisz to jako uwagę na koniec.

## Kroki

1. **Zrozum.** Wszystkie miejsca implementacji i wywołań (plik:linia). Jeśli implementacje się różnią, opisz różnice i ZAPYTAJ, która wersja jest poprawna biznesowo. Nie rozstrzygaj sam.
2. **Ukryte założenia.** Side effecty, zależność od kolejności (np. wyników z bazy), globalny stan, obsługa błędów, mutacje wejścia, timing, cache. Tego refaktor nie może zgubić.
3. **Testy charakteryzacyjne modułu.** Kilka testów przez publiczne wejścia modułu, opisujących, co robi TERAZ. Bez testów pojedynczych metod i ich edge-case'ów. Muszą przechodzić przed zmianą. Jeśli nie da się ich uruchomić, zatrzymaj się i powiedz dlaczego.
4. **Plan docelowy (STOP, czekaj na akceptację).** Gdzie reguła będzie żyć (jedno miejsce, zgodnie z ARCHITECTURE.md), jej interfejs, które wywołania przepinasz, szacunek linii przed/po.
5. **Wykonanie małymi krokami**, po każdym testy na zielono i propozycja commita:
   1. jedna kanoniczna implementacja,
   2. przepinanie wywołań pojedynczo,
   3. usunięcie starych implementacji i martwego kodu,
   4. uproszczenie reszty (zbędne warstwy, wrappery, parametry, typy pośrednie).
6. **Podsumowanie.** Zmiany, linie przed/po, pytania biznesowe, rzeczy poza zakresem. Zaktualizuj `docs/DOMAIN_MAP.md`.

## Zasady

- Zachowanie zewnętrzne bez zmian. Poprawka błędnego zachowania to osobny krok, za zgodą.
- Nie zmieniaj publicznych API bez zgody. Nie usuwaj i nie osłabiaj istniejących testów.
