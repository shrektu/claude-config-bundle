# Domain Map — claude-config-bundle

> Mapa domeny i architektury repozytorium konfiguracji Claude Code + Codex. Każde twierdzenie poparte jest lokalizacją `plik:linia`.

## Słownik domeny

- **Bundle**: eksportowalny zestaw konfiguracji Claude Code i Codex (`claude/`, `codex/`, `install.sh`, `export.sh`, `retire.json` — `export.sh:1`).
- **Work mode / Personal mode**: tryb pracy sterowany zmienną środowiskową `CLAUDE_MODE` (`claude/hooks/codex-gate.py:17`, `claude/hooks/mode-notice.py:5`). Wartość `personal` (case-insensitive, po `strip`) wyłącza Codexa, firmowe sprawdzanie języka i stopkę AI.
- **Hook**: skrypt uruchamiany przez Claude Code na zdarzeniach cyklu życia (PreToolUse, SessionStart, PostToolUse, Stop) zgodnie z `claude/settings.json:30-145`.
- **Relay / MCP worker**: lokalny serwer MCP (`claude/mcp/codex-worker/codex_worker.py:1`, `claude/mcp/agy-worker/agy_worker.py:1`) pośredniczący między Claude Code a zewnętrznymi modelami (Codex CLI, Antigravity CLI `agy`).
- **Argon (`agy-worker`)**: serwer MCP uruchamiający `agy` w piaskownicy `bubblewrap` (`claude/mcp/agy-worker/agy_runner.py:1`) na jednorazowym workspace (`claude/mcp/agy-worker/agy_workspace.py:1`).
- **Settings merge**: łączenie szablonu `claude/settings.json` z lokalnym `~/.claude/settings.json` podczas instalacji z zachowaniem lokalnego `env` i `autoMode` (`install.sh`).
- **Retire**: deklaratywna lista przestarzałych plików, kluczy `settings.json` i wpisów uprawnień usuwanych przy aktualizacji (`retire.json:1-73`).
- **Private content**: opcjonalne lokalne pliki (`exclude.local`, `scrub.local.sed`, `leak-check.local`) odfiltrowujące dane firmowe podczas `export.sh` (`export.sh`).
- **Epic / Task branch**: gałąź git oznaczona prefiksem `epik/` lub wzorcem zadania, rozpoznawana przez `repo-facts` (`claude/bin/repo-facts:1`) i `git-policy.py` (`claude/hooks/git-policy.py:1`).

## Tabela reguł biznesowych

| Reguła | Opis | Miejsca | Spójne? |
|---|---|---|---|
| Ochrona przed destrukcyjnym git | Blokuje destrukcyjne operacje git (np. `checkout`, `restore`, `reset --hard`, `clean`, `push --force`) w poleceniach Bash | `claude/hooks/git-guard.py:400` | Tak |
| Polityka gałęzi i commitów | Wymusza reguły nazw gałęzi i formatu wiadomości commit | `claude/hooks/git-policy.py:1183` | Tak |
| Ochrona przed czytaniem całych plików | Blokuje lub ostrzega przed czytaniem całych dużych plików zamiast zakresów linii | `claude/hooks/read-guard.py:71` | Tak |
| Bramka Codex (`codex-gate`) | Blokuje wywołania Codexa w trybie `CLAUDE_MODE=personal` | `claude/hooks/codex-gate.py:17-74` | ⚠️ Częściowo — logika sprawdzania `CLAUDE_MODE=personal` powielona w `mode-notice.py` i `repo-facts` |
| Powiadomienie o trybie (`mode-notice`) | Wypisuje jednoliniową informację przy `SessionStart` w trybie `personal`, milczy w `work` | `claude/hooks/mode-notice.py:5-17` | ⚠️ Powiela parsowanie `CLAUDE_MODE` z `codex-gate.py:17` |
| Zbieranie faktów o repo (`repo-facts`) | Wypisuje wersje narzędzi, stan zależności i informacje o gałęzi przy `SessionStart` | `claude/bin/repo-facts:1` | Tak |
| Instalacja i merge ustawień | Łączy `claude/settings.json` z lokalnym plikiem, zachowuje `env` i `autoMode`, rotuje 5 najnowszych backupów | `install.sh` | Tak |
| Eksport i sanityzacja | Kopiuje konfigurację do paczki, zamienia ścieżki na `__HOME__`, stosuje `exclude.local`, `scrub.local.sed` i `leak-check.local` | `export.sh` | Tak |
| Wycofywanie starych plików (`retire`) | Usuwa przestarzałe pliki, klucze `env` i wpisy `permissions.allow` z docelowego `~/.claude` | `retire.json:1-73`, `install.sh` | Tak |
| Piaskownica Argon (`agy-worker`) | Uruchamia `agy` w `bwrap` na jednorazowym workspace i sprawdza allowlistę remote'ów git | `claude/mcp/agy-worker/agy_worker.py:1`, `claude/mcp/agy-worker/agy_remotes.py` | ⚠️ `agy_worker.py:90` nadal czyta `templates/gemini-planner.md` |
| Relay Codex (`codex-worker`) | Udostępnia narzędzia MCP do uruchamiania Codex CLI w kontrolowanym katalogu | `claude/mcp/codex-worker/codex_worker.py:1` | Tak |
| Raport zużycia (`usage-report`) | Wylicza baseline tokenów i kontekstu z lokalnych transkryptów | `claude/bin/usage-report:3` | Tak |

## Mapa modułów

```mermaid
flowchart TD
    subgraph Entrypoints["Entrypointy CLI / Bundle"]
        Install["install.sh"]
        Export["export.sh"]
        Retire["retire.json"]
    end

    subgraph Settings["Konfiguracja Claude"]
        SettingsJson["claude/settings.json"]
        Agents["claude/agents/*"]
        Skills["claude/skills/*"]
        Templates["claude/templates/*"]
    end

    subgraph Hooks["Aktywne hooki (claude/hooks/)"]
        GitGuard["git-guard.py"]
        GitPolicy["git-policy.py"]
        ReadGuard["read-guard.py"]
        CodexGate["codex-gate.py"]
        ModeNotice["mode-notice.py"]
    end

    subgraph Bin["Narzędzia CLI (claude/bin/)"]
        RepoFacts["repo-facts"]
        UsageReport["usage-report"]
    end

    subgraph MCP["Serwery MCP (claude/mcp/)"]
        AgyWorker["agy-worker/agy_worker.py"]
        AgyModules["agy_runner / agy_workspace / agy_prompts / agy_pdf / agy_remotes / agy_context / agy_errors / agy_reports"]
        CodexWorker["codex-worker/codex_worker.py"]
    end

    Install --> SettingsJson
    Install --> Retire
    Export --> SettingsJson
    SettingsJson --> Hooks
    SettingsJson --> RepoFacts
    AgyWorker --> AgyModules
    AgyWorker -.->|"czyta (~/.claude/)"| Templates
```

## Top 10 hotspotów

Zestawienie na podstawie historii zmian (`git log --since="6 months ago"`) oraz rozmiaru/złożoności (`wc -l`, `dupehound scan .`):

1. `claude/hooks/git-policy.py` (1213 linii) — duży hook walidujący git; `dupehound` wykrył 100% duplikację parsera powłoki (`run`, `double_quoted`, `matching_paren`, `substitutions_in`, `tokenize`, `read_word`, `heredoc_operator`) względem `git-guard.py`.
2. `claude/mcp/agy-worker/agy_worker.py` (682 linii) — główny punkt wejścia MCP Argona; odwołuje się do `templates/gemini-planner.md`.
3. `claude/bin/repo-facts` (664 linii) — kluczowy skrypt `SessionStart`, parsuje wiele formatów manifestów w jednym pliku.
4. `claude/hooks/git-guard.py` (400+ linii) — duplikuje 8 klastrów funkcji parsowania basha z `git-policy.py` (wg `dupehound`).
5. `install.sh` (16401 B, 12 zmian) + `tests/install-roundtrip.sh` (647 linii, 15 zmian) — krytyczna logika merge'owania ustawień i migracji `retire.json`.
6. `claude/mcp/codex-worker/codex_worker.py` (499 linii, 8 zmian) — często zmieniany serwer MCP dla Codexa.

## Ukryte założenia

- **Placeholdery w `settings.json`**: `claude/settings.json:20-140` używa `__HOME__` oraz `__AGY_BIN__`, które muszą zostać podstawione przez `install.sh` przed użyciem.
- **Duplikacja parsera basha**: `git-guard.py:40-233` i `git-policy.py:234-439` zawierają identyczne kopie funkcji tokenizujących polecenia powłoki.
- **Brak współdzielonego helpera trybu**: `CLAUDE_MODE=personal` jest parsowane niezależnie w `codex-gate.py:17-18` i `mode-notice.py:5-6`.
- **Kolejność w `install.sh`**: instalator zakłada uruchomienie poza sesją Claude Code (klasyfikator blokuje zapisy do `settings.json`).

## Otwarte pytania

1. Czy wspólny parser poleceń basha z `git-guard.py` i `git-policy.py` powinien trafić do współdzielonego modułu w `claude/hooks/`?

## Podsumowanie i kolejność refaktoru

1. **Wydzielenie parsera powłoki**: zastąpić 8 zduplikowanych klastrów w `git-guard.py` i `git-policy.py` jednym modułem pomocniczym.
2. **Wspólny helper `CLAUDE_MODE`**: ujednolicić sprawdzanie trybu `personal` między `codex-gate.py` i `mode-notice.py`.
3. **Utrzymanie granic zależności**: egzekwować reguły z `docs/ARCHITECTURE.md` za pomocą silnika `architecture` w `.aislop/rules.yml`.
