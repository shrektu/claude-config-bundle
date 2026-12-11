---
name: delegate
description: Spawn prompt templates for `implementer` (DeepSeek via opencode), the fix-round message and the `cleanup` message. Load when you spawn an implementer or cleanup agent and cannot write the prompt from memory, or when delegation-guard rejects a spawn.
---

Every class, XS included. Fill every section; delegation-guard names a required one you leave out.

```
task
<what to build, 2-3 sentences>

plan
<exact files, functions, signatures, data shapes; what to change and what not; no architecture left open>

class
<XS, S, M, L or XL>

session
<ses_cc_<repo>_<ticket>_<milestone>: the opencode session id and the key of its cache dir; a fresh one only when CLAUDE.md Fix round says spawn fresh>

acceptance_criteria
<checkable statements, one per line>

paths
/absolute/path/to/repo — repo root
/absolute/path/to/repo/src/module.py — file to change
you may only touch these paths; you may not touch <everything else, named>

reuse
<helpers, types, constants, components, test fixtures to build on, each file:line; or `none — searched: <terms>`>

tdd_phases
<the class's ladder phase by phase: acceptance tests one per expected result, the boundaries that get
 fakes, any acceptance test the plan declares non-automatable, one named test per plan failure mode; per
 phase `expected_red:` the assertion that must fail and why ("FAIL: total() returns 0.0 for [] — empty
 case missing")>

test_command
~/.claude/bin/verify --repo /absolute/path/to/repo -- 'cd /absolute/path/to/repo && <the real test/lint/build command>'

extra_context
<constraints, pinned versions, what must not regress>

rules
- full suite or build only if this delegation asks for it
- <task-specific deviations from your agent prompt, or none>
Never revert or discard changes you did not make (checkout/restore/stash/reset/clean are blocked by a hook); if you think a revert is needed, stop and report.
```

## Fix round

SendMessage the implementer that did the work (fix round or next milestone); its relay continues the
same opencode session (`--session`), so the message stands alone (DeepSeek sees only it and its own history); when CLAUDE.md Fix round
says spawn fresh, use `findings` in place of `tdd_phases` (no `reuse`).

The message: every verified finding (defect, file:line, how you reproduced it) and, explicitly, that each
bug finding needs its own regression test named after the bug, unit AND integration against fakes of
the external boundaries, red without the fix. The changes stay uncommitted.

## Cleanup message

Spawn `cleanup` (Sonnet) for aislop (`newSinceBaseline` only; give `diff_base`), habits, style and
code-cleanliness findings, never for behaviour (bugs go to the implementer). delegation-guard requires
`findings` and an absolute repo path.

```
repo
/absolute/path/to/repo

findings
<one per line: file:line — what the gate or you found (aislop output verbatim, habit id, cleanliness remark)>

paths
<files it may touch; everything else is off limits>

test_command
~/.claude/bin/verify --repo /absolute/path/to/repo -- '<tests covering the touched files>'

diff_base
<milestone commit SHA; needed when findings include aislop ones>

rules
- behaviour stays identical; a finding that needs a behaviour change is reported as `needs decision`
- the changes stay uncommitted
Never revert or discard changes you did not make (checkout/restore/stash/reset/clean are blocked by a hook); if you think a revert is needed, stop and report.
```

After its report: open the verify log paths, `git diff --stat` against the findings; re-send what
`aislop scan --changes --base <diff_base>` still lists among `newSinceBaseline`.
