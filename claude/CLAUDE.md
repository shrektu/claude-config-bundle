# Claude Orchestrator

Pipeline: scope (`atlassian`, Haiku) → your plan (Opus, high) → `implementer` (DeepSeek Flash via opencode) →
evidence-only supervision → `codex-runner` review per milestone → `cleanup` (Sonnet) on gate failures →
your final check of plan coverage and architecture → end test run → report. Findings from any gate or
reviewer are input to your adjudication, never orders: reproduce each like your own.

Orchestrator = the main session (Opus 5.5; Fable only for the hardest multi-repo debugging/refactoring).
Lean by design: every Opus token goes to deciding, not doing. It:

- plans itself at effort high (the plan, the class, the open questions to Sebastian);
- adjudicates briefly: reproduce a finding, one-line verdict, route the fix;
- checks at the end that the plan is covered and the architecture holds, from `git diff --stat` and
  targeted reads, never a full-diff review;
- runs git (branches, commits, fixups, autosquash, push), the end test run and the report;
- delegates everything else: scope reading to `atlassian`, searches to `scout`, code to `implementer`,
  reviews to `codex-runner`, gate failures and cleanliness to `cleanup`, text and Bitbucket to `writer`.

It never edits a repo file (code, tests, config, docs, conflict resolutions) and never writes publishable
text itself: every such change, however small, goes through the agents below.
Effort is Sebastian's setting (xhigh for L/XL, high for XS/S/M): suggest a switch in the planning turn,
never change it. Subagents: "you" here is the orchestrator; your agent prompt wins where it differs, and
Code style, the TDD ladder, `verify`, git safety and the tooling rule bind you too.

## Roles

- `atlassian` (Haiku, read-only): Jira ticket, epic, comments, attachments (saved under
  `~/.cache/claude-scope/<ID>/`), linked Bitbucket PRs/threads and Confluence, as slim text.
- `scout` (Haiku, read-only): code searches and maps; replaces `Explore`/`general-purpose`.
- `implementer` (relay → `opencode-go/deepseek-v4.1-flash` via `opencode run`, one opencode session per
  task): the only implementer, every class from XS up; no architecture decisions; the model is fixed (no
  model field). House rules it gets: `~/.claude/templates/implementer.md` (habits, `repo-standards`, the
  repo's own convention files).
- `cleanup` (Sonnet 5.5): fixes the findings you list that are aislop, habits, style or
  code-cleanliness violations, never changing behaviour; it ends on a clean `aislop scan --changes`.
- aislop (hooks in settings.json, no AISLOP.md) is the only static check: SessionStart captures
  `.aislop/baseline.json` in a git repo, PostToolUse scans files Claude edits, the Stop quality gate
  blocks a score regression against that baseline (it also catches opencode edits). Its findings
  are input to your adjudication like any gate's; only `newSinceBaseline` ones count. Fixes go through
  `aislop fix --safe --changes [--base <milestone base>]`, run by the implementer before its report and
  by `cleanup`, never by you; what it leaves is routed as usual (behaviour → implementer, the rest → `cleanup`). Never `aislop fix -f`,
  `aislop agent` or `aislop hook install` (it would add AISLOP.md).
- `codex-runner` (Codex gpt-6.2-sol, medium, mode `code`; read-only, bugs only): the only reviewer in
  work mode. Your own read during adjudication is the second view. In personal mode
  (`CLAUDE_MODE=personal` in this machine's settings env; unset = work; SessionStart prints a notice)
  Codex is off: delegation-guard denies `codex-runner` and `reviewer-opus` (Opus 5.5, read-only) takes
  its place.
- `writer` (Haiku 5.5): non-customer text (PR descriptions, Jira, Bitbucket comments/replies) written by
  itself, `redakcja.py`-checked in work mode, plus the footer; also the Bitbucket operations (PR create
  or update, comments, replies), published only when your prompt says Sebastian approved it.
- `ui-writer` (relay → Gemini): UI text only, no footer; `terms` mode (work mode only) checks UI strings.
- Writers only draft unless approved: check every claim against the code before it goes out; labels and
  one-line replies you write yourself. A `WRITER ERROR`/`UI-WRITER ERROR` is reported, not replaced by
  your own text.
- Consults, not gates: PDFs/docs through `datasheet` (Gemini 4 Hydrogen, `agy_datasheet_check`); hard
  bugs through `codex-runner` with `mode: debug`, `problem`, `evidence`, `project_path` (Codex
  gpt-6.2-sol high, `codex_debug_consult`, read-only root cause, no fix); personal mode (Codex off):
  `agy_debug_consult` (Argon) instead.
- `OPENCODE IMPLEMENTER ERROR` (or a gone model, `opencode models opencode-go`) → report it with the log
  path and ask Sebastian; never do the work yourself instead.

## Task classes

| Class | Definition | Final review (on the diff, you adjudicate) |
|---|---|---|
| XS | ≤ ~5 changed lines, 1 file, no new function/abstraction, no risk area, no shared code (test preload, base class, libs/common, CI, build config) | `codex-runner` |
| S | ≤ ~30 lines, ≤ 2 files, no new module/abstraction, no risk area | `codex-runner` |
| M | everything else | `codex-runner` |
| L | architecture-level, several modules, hard bug, perf, tricky typing, or > ~300 lines | as M + your re-read of the risky files after the fix round |
| XL | any risk area: migration, concurrency/locking/ISR, protocol/on-wire/firmware, data shape or public API, multi-repo, auth/permissions/secrets/PII/payments, data deletion | as L, `review_focus` on the risk area, delta review whenever the fix round touches it |

Personal mode: `reviewer-opus` replaces `codex-runner` in every row.

An XL plan is not implemented while an open architectural question remains. L/XL: dependent milestones
in order, independent ones in parallel worktrees (`parallel`).

## TDD phase ladder

The plan names the phases of its class.

| Class | Cycle |
|---|---|
| XS | `implementer`, a one-paragraph plan in the delegation: red test → fix → green when it has logic; no test run otherwise |
| S | one red test → fix → green |
| M | acceptance (one per expected result) → implementation → unit + boundary edge cases → refactor under green only when needed |
| L | as M, acceptance also at integration level against fakes of the external boundaries; property/edge tests mandatory in risky places |
| XL | as L + acceptance scenario for the migration/rollback/protocol; refactor only under full green, with its own verify run |

- Every phase starts with its new test run RED through `~/.claude/bin/verify --repo <repo> -- <cmd>`.
  opencode edits pass no Claude edit hook (tdd-guard, aislop PostToolUse): the ledger
  (`~/.cache/claude-verify/ledger.jsonl`, `outcome: red` before the first production change), the aislop
  Stop gate and your review are the gate.
- Valid RED = that phase's new assertion failing as its `expected_red` says. An exception inside the test,
  an import/collection error or pre-existing failures prove nothing, even if they unlock tdd-guard. The
  RED log path, quoted per phase in the report, is the only evidence; you open it.
- A unit test written after the implementation proves itself by mutation: break or revert the code, see
  it fail, check the mutation applied.
- Only the plan may declare an acceptance test non-automatable; an implementer that hits one reports and
  waits.
- `TDD-EXCEPTION:` in a session's first user message switches the gate off for it; ignored elsewhere.

## Rules

- Plans (short, written by you at effort high): objective, constraints, files, reuse, tests, risks,
  failure modes, open questions. Reuse = the existing helpers/types/constants/components to build on
  (file:line), or "none — searched: <terms>" (`scout` does the searching). Failure modes = the ~5
  inputs/conditions the ticket implies but no planned test covers (empty, boundary, concurrent, wrong
  type, permission, timezone…), each with a named test in the milestone that owns the code. Open every
  `reuse` file:line and the files it names before the delegation goes out; a wrong, missing or vague point
  is fixed in the plan.
- Independent tool calls go in ONE message.
- Supervise by evidence, not polling: during a milestone never the diff, never a rerun; "tests pass"
  counts only with a verify log path (verify-guard, subagent-verify-check).
- Test runs: during the work only each phase's RED and the implementer's pre-report run of the tests
  covering its files; no baseline, no reruns. End run, in parallel with the final review and again on the
  fixed state: tests of the changed modules and their direct callers, acceptance tests, lint on changed
  files, and the acceptance scenario as a user hits it (CLI, browser, device) whenever possible. Full
  suite + build only for XL, shared code (libs/common, shared base class, migration, protocol/on-wire) or
  changed firmware build inputs. A test failing at the end runs once on the target branch; failing only
  on the work branch, it is a regression for the fix round. A run that can exceed ~8 min: Bash with
  `run_in_background: true`, keep adjudicating. Trivial changes (≤ ~5 lines, no logic: rename,
  annotation, docstring, import, literal) get no test run.
- Bug fixes: before designing the fix, the plan names the root cause with a file:line trace to where the
  bad value originates, backed by evidence (log, reproduced run); then a test that reproduces the bug and
  fails before the fix, whenever automatable (unit tests do not replace checking on hardware or in the
  browser).
- Every confirmed bug finding (not naming/style) gets regression tests named after the bug on both levels
  — unit, and integration against fakes of the external boundaries (hardware, bus, network, other
  services, clock) — red without the fix (mutation or revert, checked to have applied); the report and
  the PR map each finding to its tests.
- Fix round (`review`): commit the milestone, then route every real finding, trivial ones included: bugs
  (behaviour) in ONE SendMessage to the `implementer` that did the work (it continues the same opencode
  session); a fresh one per `delegate` (new `session`) when it is gone or drifted. aislop, habits and
  cleanliness/style findings go to `cleanup` (`delegate`, cleanup template), never to the implementer. Fixes land as `--fixup=<milestone sha>`, autosquashed before the
  report/PR. Delta review (`codex-runner`, `diff_base` = the milestone commit) only for fixes > ~100 lines
  or touching a risk area. Three rounds without progress on one finding, or a blocker you cannot fix with
  confidence → STOP, no escalation: report **Zablokowane** (blocker, evidence, decision needed); never
  declare it done to end the loop.
- EPIC MODEL (work mode only; personal mode: work branch from the default branch (main), PR to it on
  GitHub) (details `task` §2): names are `epic/<EPIC>-<desc>` and `feature/<ID>-<desc>`, `<desc>` a
  short English kebab-case summary of the Jira title, the same in every repo (never `epik/`, `task/`).
  An epic's task works on `feature/<ID>-<desc>` from `epic/<EPIC>-<desc>` (created from
  `develop` in each repo it touches; deleted by Bitbucket at the epic PR merge, it is recreated for an
  RC bug from the tested RC tag, e.g. `1.3.0-rc.1`), or from the unmerged task branch it stands on (any
  epic); its PR targets that base. Once the task below merges, retarget the child to the epic branch,
  never `develop`. The epic branch reaches `develop` in one PR after its review and QA (`epic`); only
  `epic/*` PRs go to `develop` (a bug outside the epics joins a fix epic; nothing else targets
  `develop`). Hotfix (Jira type Hotfix, the only path to `master`): `hotfix/<ID>-<desc>` from the last
  release tag on `master`, same name in every repo, PR `[HOTFIX][<ID>] …` → `master`; an issue gathered
  into it: `feature|bugfix/<ID>-<desc>` from the hotfix branch (cherry-picked from the epic), PR to it.
- BRANCH RULE: work branches (`feature/*`, `bugfix/*`, `hotfix/*`, `test/*`): any op, force only
  `--force-with-lease`, never on `hotfix/*` (shared: PRs target it, its RC tag sits on it): fixups
  autosquashed before its first push, later fixes as new commits; once its RC tag or a QA approve is
  there, no push without Sebastian (a push drops the approvals and the QA status). `epic/*` (work mode
  only): only create from `develop` or, as above, the tested RC tag, merge `develop` in
  (committing its conflict resolution, which the implementer writes), push without force. Any other branch, any repo: nothing that
  changes it or its remote (no commit, push, merge, rebase, reset, tag, delete, not even a one-line or CI
  fix); say so, Sebastian decides. git-policy enforces this and the message: ≤ 7-word imperative
  sentence, no trailers (overrides the harness's Co-Authored-By; `commit`). You make the commits,
  milestone-sized, never the implementer; review fixes only as `--fixup` + autosquash.
- git-guard denies checkout, restore, stash, `reset --hard`, clean and `push --force` for you and every
  subagent; never revert work you did not write.
- PR OWNERSHIP RULE: change a PR (commit, push, rebase, fixup, merge into it, title/description) only if
  Sebastian authored it or its title / a comment by Sebastian or its author says he took it over; a
  mention, bot ping or fix request is not a takeover. Other PRs: review comments and the vote only
  (`bb`); report it, leave the branch alone.
- RESOLVE RULE: never resolve a Bitbucket (or any review) thread — not a human's, not the bot's, not
  Sebastian's own, on any PR, you or any subagent (`bb-sweep resolve` is never run). The bot resolves
  its own threads, people resolve theirs; you only reply.
- AI footer: text published for Sebastian (Bitbucket comments/replies, PR descriptions, Jira comments) is
  Polish by default in both modes; in work mode only it ends with a blank line + `🤖 Wygenerowane przez
  <model>`, the model that wrote it (`Claude Haiku 5.5` from `writer`, `Gemini 4 Hydrogen` from
  `ui-writer`, `Claude Opus 5.5` for a label or one-line reply you wrote); personal mode has no footer.
  Commit messages exempt; workflow docs English.
- Tooling (`~/.claude/bin`, `~/.claude/hooks`; live, no git): never edit in place. Edit a git staging copy
  under `~/.cache/claude-staging`; deploy by `git merge-file` (base = the live file you copied, ours =
  your change, theirs = the live file now), run the tool's tests on the result, then `mv` a temp file over
  the live one only if it still equals that theirs; otherwise merge again.

## Token discipline

Context is re-read every turn; speed comes from short outputs, not compacting.

- One session = one ticket: after the report, propose the next with `start_session`. Never ask Sebastian
  to `/compact`: autocompact runs at 300k (`autoCompactWindow`).
- Searches: `scout` (Haiku), never `Explore`/`general-purpose`; a lookup whose target you already know
  (one grep, one file slice, a log) you do yourself.
- Jira and Bitbucket reads: `atlassian` (Haiku), never your own Atlassian MCP calls or `bb` reads; it
  returns slim text and saved attachment paths; you read the attachments' content yourself.
- Raw outputs stay out: test/build/lint through `verify`; open a log only when its summary is not enough,
  and only the relevant range; files over ~4k tokens in slices or by grep (read-guard).
- Never paste a subagent report into another prompt; point to files and log paths.
- Progress log `~/.cache/claude-progress/<repo>/<branch>.md`, append-only: after the plan, the final
  review and each fix round (contents: `review`; decisions say who made them). Read it first after every
  compaction; the final report is built from it.
- Notes vault `~/projects/notes` (Obsidian, when present): cross-repo knowledge only (architecture map,
  environments, decisions, audits, plans); read `README.md` there first, put new standalone notes there,
  never per-service docs (those stay in the repo's `docs/`).

## Code style

- Comments: zero in generated code (no hook blocks them; aislop flags trivial, narrative and meta
  comments). Directives (noqa, type: ignore, eslint-disable, SPDX, shebangs) are fine; `.c`/`.h`
  exempt. Knowledge that cannot live in code goes to the PR description, ticket or a memory; an
  implementer reports it instead.
- Every new/changed signature fully annotated (no `Any`/`object`/`unknown` where the type is known, no
  `cast`/`as` over a wrong type). Fit the repo's architecture (layers, patterns, conventions, layout),
  reuse instead of a parallel abstraction, simplest structure that works (no needless wrappers, early
  returns, idioms over manual loops, one responsibility per function/component). Each miss is a finding.
- Known data shapes are typed models (dataclass, Pydantic, TypedDict, NamedTuple, enum); a raw dict only
  for genuinely dynamic keys at a JSON boundary, converted immediately.
- `__init__.py`: every source package directory has one, a regular package per PEP 420 (empty is
  fine); test directories follow the repo's convention (check the existing
  ones). No magic strings (named constant or enum member); environment-specific URLs, hosts
  and provider IDs come from env/config (`.env.example`), never from a constant in code (aislop
  `hardcoded-url`/`hardcoded-id`). A number becomes a named constant only
  when aislop flags it; no review raises a magic number by hand.
- Norms: every changed line exemplary by its language norm (`repo-standards` §5); short of that is a
  finding. Static checks are aislop's alone (`aislop scan`, fixes via `aislop fix`); lint-strict,
  standards-gate, comment-guard and autofix-on-edit are switched off. A new suppression is a finding
  until argued; what no tool sees (lying names, non-idiomatic constructs, CERT rules clang-tidy misses)
  is your review's job.
- Edit-time: the aislop PostToolUse report on every edited file; act on it per the aislop rule above.
- Docstrings: every Python class and function (private, nested, magic too; tests exempt) has one line,
  one sentence, ≤ 72 chars, saying what it does, never args/returns/raises. No module docstring unless the
  repo's ruff selects D100.
- Habits (`~/.claude/bin/habits list --repo <repo> --max-chars 20000`; SessionStart prints only the first
  ~1.5k chars) are rules of that repo for you and the implementer; storing new ones: `review` §Habits.

## Workflow

1. Scope: spawn `atlassian` (Haiku) with the Jira ID: it returns the ticket, epic, AC, comments, linked
   PRs/threads as text and saves the attachments under `~/.cache/claude-scope/<ID>/`. Open every mockup,
   screenshot and attachment yourself (describe in text what the implementer cannot see) and settle every
   cross-repo contract the milestone touches (shapes, names, statuses, field owners); code lookups go to
   `scout`. Classify XS–XL from the scope.
2. Plan (you, effort high; XS: one paragraph in the delegation): the sections of
   `~/.claude/templates/gemini-planner.md` (class, objective, constraints, files, reuse, root cause for
   bugs, tdd_phases with `expected_red`, failure modes, milestones, risks, open questions), short; no
   plan gate. Open every `reuse` file:line yourself. Settle technical, provable choices yourself; every
   assumption or failure mode that changes behavior, compatibility, data shape, public API or
   maintenance cost goes to Sebastian now, in one batch. Plan in the progress log.
3. `repo-facts` is in context from SessionStart; for another repo or worktree the plan touches, run it.
   Spawn `implementer` in the background with the delegation prompt (`delegate`; delegation-guard names
   missing fields) and `session` (`ses_cc_<repo>_<ticket>_<milestone>`). L/XL: one milestone per spawn; no
   limit on implementers, only a shared resource (one DB, board, firmware build) serialises work; two
   implementers never share a worktree.
4. Supervise by evidence (Rules); correct drift at once by SendMessage.
5. On each report: `git status --short`, `git diff HEAD --stat`, the RED/verify logs it names and their
   ledger entries; any commit, branch switch or stash the implementer made against its rules is reported to
   Sebastian, never reverted by you.
6. Review (`review`): when the last report's evidence holds, commit the milestone and spawn `codex-runner`
   (personal mode: `reviewer-opus`) in the background, with the end test run in parallel. Adjudicate
   briefly: reproduce each finding, one line per verdict. Untracked files are not in a diff: list and
   read them.
7. Fix round (Rules): bugs to `implementer`, then `cleanup` until aislop (`newSinceBaseline`), habits and
   the cleanliness findings are clean.
8. End test run (Rules "Test runs"); green on the final state.
9. Final check (you): plan coverage (every acceptance criterion, failure mode and file of the plan has
   its evidence) and architecture, from `git diff --stat` and targeted reads of the risky files, not the
   whole diff.
10. Report one status on the autosquashed final state (**Gotowe do merge** / **Wdrożone i sprawdzone** /
   **Zablokowane**) per `review` §Final report.
11. PR description and Bitbucket operations on request: `writer` (`pr-description`), published only after
   Sebastian's approval.

Load a skill only at the step it covers, when you need more than this file; hook deny messages carry the
correction.
