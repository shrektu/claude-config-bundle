---
name: domain-map
description: Mapuje domenę i architekturę repo (reguły biznesowe, duplikaty, hotspoty) do docs/DOMAIN_MAP.md i szkicu ARCHITECTURE.md. Użyj przed refaktorem lub gdy kod jest nieczytelny.
---

# Domain map

Cel: odzyskać zrozumienie kodu, zanim cokolwiek zostanie zmienione. Tryb tylko do odczytu: nie modyfikuj kodu źródłowego, zapisujesz wyłącznie pliki w `docs/`.

## Kroki

1. **Rozpoznanie.** Struktura katalogów, entrypointy (routing, handlery, joby, CLI, eventy), zależności z manifestu, warstwa danych (modele, migracje, schematy).
2. **Inwentarz reguł biznesowych.** Dla każdej reguły (walidacja, wyliczenie, przejście stanu, uprawnienie, limit, próg) zapisz: nazwę w języku biznesu, jednozdaniowy opis, KAŻDE miejsce implementacji (plik:linia), czy implementacje są spójne. Szukaj po nazwach domenowych, synonimach i literałach (statusy, progi liczbowe, nazwy pól); w slopowym kodzie ta sama reguła często żyje pod różnymi nazwami. Użyj też `dupehound scan .`.
3. **Encje i przepływy.** Główne encje, kto je tworzy i modyfikuje, przejścia stanów.
4. **Zależności między modułami.** Kto importuje kogo, cykle, moduły-śmietniki (utils, helpers, common, serwisy z wieloma niezwiązanymi odpowiedzialnościami).
5. **Hotspoty.**
   ```bash
   git log --since="6 months ago" --name-only --pretty=format: | grep -v '^$' | sort | uniq -c | sort -rn | head -30
   ```
   Zestaw z rozmiarem i złożonością plików. Hotspot = często zmieniany ORAZ duży lub zawiły.
6. **Zapisz `docs/DOMAIN_MAP.md`:** słownik domeny; tabela reguł biznesowych (reguła | opis | miejsca | spójne?, rozbieżności oznacz ⚠️ i opisz); mapa modułów (mermaid); top 10 hotspotów z uzasadnieniem; ukryte założenia (kolejność, side effecty, globalny stan, mutacje wejścia); otwarte pytania.
7. **Szkic `docs/ARCHITECTURE.md`** (tylko jeśli nie istnieje, oznacz jako DRAFT). Wyjdź od modułów, które już istnieją, i nazwij granice do dociągnięcia. Sekcje: moduły (nazwa, odpowiedzialność w 1 zdaniu, publiczne API); gdzie żyje logika biznesowa; reguły zależności (kto może zależeć od kogo); wspólne utile i preferowane biblioteki; konwencje dla nowych featurów.

## Zasady

- Każde twierdzenie poparte ścieżką plik:linia. Jeśli czegoś nie wiesz, zapisz jako pytanie.
- Na koniec podsumuj w 5–10 punktach największe problemy i zaproponuj kolejność refaktoru, zaczynając od hotspotów z rozbieżnymi regułami biznesowymi.
