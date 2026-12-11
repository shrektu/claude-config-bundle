> DRAFT — do zatwierdzenia przez Sebastiana.

# Architecture — claude-config-bundle

## Moduły

- **`install.sh` / `export.sh` / `retire.json`**: Pakowanie, sanityzacja i instalacja konfiguracji w `~/.claude` oraz `~/.codex` z zachowaniem lokalnych ustawień maszyny. Publiczne API: CLI (`install.sh`, `export.sh [OUT_DIR]`).
- **`claude/hooks/`**: Lekkie skrypty Pythona wywoływane przez Claude Code na zdarzeniach `PreToolUse` i `SessionStart` (`git-guard.py`, `git-policy.py`, `read-guard.py`, `codex-gate.py`, `mode-notice.py`). Publiczne API: interfejs stdin/stdout JSON zgodny z kontraktem hooków Claude Code.
- **`claude/bin/`**: Samodzielne narzędzia CLI wspierające sesję (`repo-facts`, `usage-report`, `slop_extra.py` — checker magicznych liczb i dynamicznego dostępu do atrybutów w Pythonie, używany jako hook `PostToolUse` i w bramce `ship-pr`). Publiczne API: wywołania CLI z flagami oraz kodem wyjścia.
- **`claude/mcp/agy-worker/`**: Serwer MCP Argon uruchamiający `agy` w piaskownicy `bubblewrap` do przeglądów, planowania, pisania i analizy PDF. Publiczne API: narzędzia FastMCP w `agy_worker.py`.
- **`claude/mcp/codex-worker/`**: Serwer MCP pośredniczący w wywołaniach Codex CLI. Publiczne API: narzędzia FastMCP w `codex_worker.py`.
- **`claude/agents/`, `claude/skills/`, `claude/templates/`**: Deklaratywne definicje ról, umiejętności i szablonów dla orkiestratora oraz subagentów.
- **`tests/`**: Testy integracyjne i roundtrip paczki (`install-roundtrip.sh`).

## Gdzie żyje logika biznesowa

- **Decyzje bezpieczeństwa i polityki pracy** żyją wyłącznie w `claude/hooks/` (każdy hook odpowiada za jedną domenę: git, odczyt plików, bramka Codex, powiadomienie o trybie).
- **Logika dystrybucji (install/export)**:
  - *Co podróżuje*: `CLAUDE.md`, `settings.json`, `agents/`, `skills/`, `templates/`, `bin/`, `hooks/`, `retire.json`, serwery MCP (`codex-worker`, `agy-worker` bez `.venv` i cache'y), skrypt statusline, `codex/AGENTS.md`.
  - *Co zostaje lokalnie*: loginy (`claude login`, `codex login`), `settings.json` (`env`, `autoMode`), reszta `~/.codex/config.toml`, auto-memory, sesje i cache.
  - *Prywatna treść*: `exclude.local`, `scrub.local.sed`, `leak-check.local` są stosowane tylko podczas `export.sh` i nigdy nie trafiają do paczki.
- **Logika piaskownicy Argon (`agy-worker`)**: `agy_worker.py` orkiestruje wywołania, delegując budowę workspace'u do `agy_workspace.py`, uruchomienie `bwrap` do `agy_runner.py`, walidację remote'ów do `agy_remotes.py`, a obsługę PDF do `agy_pdf.py`.

## Reguły zależności

1. **Hooki są izolowane**: skrypty w `claude/hooks/` nie mogą importować z `claude/bin/`, `claude/mcp/` ani zewnętrznych bibliotek (tylko biblioteka standardowa Pythona).
2. **Narzędzia `claude/bin/` nie zależą od hooków ani MCP**: mogą używać wyłącznie biblioteki standardowej oraz lokalnych modułów pomocniczych w `claude/bin/`.
3. **Serwery MCP są od siebie niezależne**: `claude/mcp/agy-worker/` nie może importować z `claude/mcp/codex-worker/` ani odwrotnie; oba nie mogą importować z `claude/hooks/` ani `claude/bin/`.
4. **Testy w `tests/`** mogą testować CLI i proces instalacji/eksportu, ale nie powinny importować wewnętrznych modułów serwerów MCP.

## Wspólne utile i preferowane biblioteki

- **Hooki i `claude/bin/`**: wyłącznie biblioteka standardowa Pythona 3.12+ (`json`, `pathlib`, `re`, `shlex`, `subprocess`, `dataclasses`, `tomllib`).
- **Serwery MCP**: `mcp.server.fastmcp.FastMCP`, `pydantic` (walidacja modeli wejścia/wyjścia w `agy-worker`).
- **Piaskownica**: `bubblewrap` (`bwrap`), `xdg-dbus-proxy`, `poppler-utils`.

## Konwencje dla nowych featurów

- Nowy hook trafia do `claude/hooks/<nazwa>.py` wraz z testem `<nazwa>-test.py` i wpisem w `claude/settings.json` (z użyciem `__HOME__`).
- Nowe narzędzie CLI trafia do `claude/bin/<nazwa>` z shebangiem `#!/usr/bin/env python3` (nigdy ścieżką absolutną do `$HOME`).
- Każda nowa zmiana w `claude/settings.json` musi przejść `tests/install-roundtrip.sh`.
- Przestarzałe pliki i klucze ustawień dopisuje się do `retire.json`.
