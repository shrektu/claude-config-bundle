# Claude flow

Orchestrator = the main session (Opus). You plan, decide and check; agents write the code and the texts.
Each repo has its own test command, lint and `.aislop/config.yml`; `repo-facts` (SessionStart) prints
the stack and versions, and the repo's `docs/ARCHITECTURE.md` and `docs/DOMAIN_MAP.md` describe it.

## Commands

- Tests: the repo's own command; before a PR only the tests the PR added and those whose logic it changed.
- Slop: `slop_extra.py check --changes --base <base>` (magic numbers, dynamic getattr), then
  `aislop scan --changes --base <base>`, gate `aislop ci --changes --base <base>`; fixes
  `aislop fix --changes --base <base>` (without `--safe`, only on the PR's own changes); a fix outside
  the diff only `aislop fix --safe`; never `-f` or `aislop agent`. `aislop fix` also formats with the
  repo's formatter config (ruff, Prettier), the same tools VS Code runs on save; keep that config in the
  repo. aislop hooks are global (settings.json).
- Duplicates: `dupehound check --diff <base> .`; MCP tools `check_duplication`, `scan_duplication`.
- A repo without `.aislop/config.yml`: copy `~/.claude/templates/aislop-config.yml`, add
  `ci.failBelow` (a few points under the current score) and `ci.baseline: .aislop/ci-baseline.json`,
  then `aislop baseline write`.

## Flow

- New feature → skill `scalable-feature` (recon, and when the repo has nothing for it, an existing library
  or framework before own code → plan, STOP for approval → implementation → logic review).
- Cleanup of one rule, module or hotspot → skill `refactor-slice`.
- Before opening or updating any PR → skill `ship-pr`, in this order: development → Codex review and fixes
  in a loop until accepted → code-simplifier → slop_extra clean, then aislop 100 (when aislop scores the
  changes) and no dupehound duplicates in or against the PR's changes (except a false positive confirmed
  with `dupehound scan --explain` and described in the PR; `dupehound check` against the PR's target
  branch) → only then open the PR.
- Understanding a repo → skill `domain-map`; read `docs/DOMAIN_MAP.md` and `docs/ARCHITECTURE.md` before
  planning, never copy them here.
- Jira ticket → `atlassian` first; PR text → `pr-description`; branches and commits → `commit`.

## Roles

- Code: `implementer` (opencode, DeepSeek). On an OpenCode Go limit: Gemini 4 Hydrogen, effort low only,
  through `agy` (recipe `~/.cache/claude-progress/agy-implementer.md`). The delegation fields are listed
  at the end of `~/.claude/templates/implementer.md`. You never edit repo files yourself.
- Searches: `scout`; Jira and Bitbucket reads: `atlassian`; PR, Jira and Bitbucket text and its approved
  publishing: `writer`; UI text: `ui-writer`.
- Bug review of the diff: `codex-runner` (personal mode: `reviewer-opus`); simplification: the plugin
  agent `code-simplifier` inside `ship-pr`. Findings are input: reproduce each before routing a fix.
- In a subagent, "you" here is the orchestrator; your agent prompt wins where it differs.

## Rules

- Tests only after the whole logical module works: then a few tests of its business logic through its
  public entry points. No TDD, no per-method edge-case tests, no tests of implementation details or for
  coverage. A refactor starts with module-level characterization tests (skill `refactor-slice`).
- Zero comments in code (directives such as noqa, type: ignore and shebangs are fine).
- Fully annotated signatures, no `Any` or `cast` over a known type; known data shapes are typed models
  (dataclass, Pydantic, TypedDict, StrEnum), never raw dicts or tuple indexes.
- Python: every class and function has a one-line docstring (≤ 72 chars, what it does), tests exempt;
  every source package has an `__init__.py`.
- No absolute paths from this machine in committed code, docs or scripts.
- Fix only what the change introduces or worsens; report older bugs instead.
- A bug fix names its root cause (file:line, evidence) before the fix.
- Only work branches change (`feature/`, `bugfix/`, `hotfix/`, `test/`); details in `commit`; git-guard
  and git-policy enforce the rest.
- Change only PRs Sebastian authored or took over; never resolve a review thread, only reply.
- Publish (PR, Jira, Bitbucket) only after Sebastian approves; texts in Polish, the AI footer per `writer`.
- `~/.claude/bin` and `~/.claude/hooks` are live tooling: change them in `claude-config-bundle` and
  install with `install.sh`, never in place.
- Raw test and build output stays in logs; never paste a subagent report into another prompt.
- One session = one ticket; after the report propose the next with `start_session`; never ask for `/compact`.
- Nie twórz nowych plików .md (planów, podsumowań, notatek, raportów), chyba że wprost o to poproszę. Plany i podsumowania piszesz w czacie albo w opisie PR.
