# Claude Code + Codex config bundle

The portable Claude Code + Codex setup of this machine: the global `CLAUDE.md`, `settings.json` with its
hooks, agents, skills, templates, the tools in `claude/bin`, the codex-worker and agy-worker MCP servers
and Codex `AGENTS.md`. `install.sh` renders it into `~/.claude` and `~/.codex`; `export.sh` packs the
live setup back. Layout and module rules: `docs/ARCHITECTURE.md`; rules and hotspots: `docs/DOMAIN_MAP.md`.

## Flow

New feature → `scalable-feature`; cleanup → `refactor-slice`; before every PR → `ship-pr`; understanding
a repo → `domain-map`. Static checks: `slop_extra` (magic numbers, dynamic getattr; hook and
ship-pr gate), aislop (global hooks; per repo a `.aislop/config.yml` from
`claude/templates/aislop-config.yml`), and dupehound.

## Requirements

`claude`, `codex`, `opencode`, `agy`, python3 3.12 or newer, Node 24 with `aislop` installed globally,
`dupehound` (`cargo install dupehound`) and the Claude plugin
`claude plugin install code-simplifier@claude-plugins-official`.

## Publish changes made on this machine

```bash
~/.claude/bundle/export.sh /tmp/claude-config-bundle-export
cd ~/claude-config-bundle && git switch -c feature/update-config
rsync -a --delete --exclude .git --exclude .gitignore --exclude .github --exclude .aislop --exclude docs --exclude tests /tmp/claude-config-bundle-export/ ./
git add -A && git commit -m "Update config" && git push -u origin HEAD
```

Commit without `-s` and without trailers, then open a PR to `main`.

## Install on a machine

```bash
git clone git@github.com:shrektu/claude-config-bundle.git ~/claude-config-bundle   # or git pull
~/claude-config-bundle/install.sh
```

Run it from a normal terminal, not inside a Claude Code session (its classifier blocks writes to
`settings.json`). It merges `settings.json`, keeps the machine's `env`, `autoMode` and local
`enabledPlugins`/`extraKnownMarketplaces` entries (bundle wins per key), removes what `retire.json`
lists (with a backup in `~/.claude/backups/bundle-*`, 5 newest kept) and is safe to re-run.
Restart Claude Code afterwards.

Personal/work mode: `"CLAUDE_MODE": "personal"` in the `env` of `~/.claude/settings.json`; unset means work
mode. Personal mode turns off Codex (codex-gate; `reviewer-opus` reviews), the company language checks and
the AI footer.

## Tests

```bash
for h in claude/hooks/*-test.py; do python3 "$h" || echo "FAILED: $h"; done
(cd claude/bin && python3 -m pytest -q)
(cd claude/mcp/agy-worker && python3 -m pytest -q)
bash tests/install-roundtrip.sh
npx --yes aislop@latest ci && dupehound check --diff origin/main .
```

## Private content

Three optional files next to `export.sh` keep company content out of a public export and are never
exported themselves: `exclude.local` (paths to drop), `scrub.local.sed` (a `sed -E` script for every text
file) and `leak-check.local` (regexes that abort the export with exit 3). Logins, `env`, `autoMode`,
memory, sessions and caches never travel.
