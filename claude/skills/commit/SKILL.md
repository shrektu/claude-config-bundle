---
name: commit
description: Branch and commit rules on this machine. Load when git-policy rejects something or the commit split is unclear — not before every commit.
---

- Work branches (commit, push; force only `--force-with-lease`): `feature/*` (`feature/<ID>-<desc>`: a task, epic or not),
  `bugfix/*`, `hotfix/*`, `test/*`. Create a missing one from its base:
  `epic/<EPIC>-<desc>` for an epic's task, the task branch below it in a stack, the last release tag on
  `master` for `hotfix/<ID>-<desc>`, that hotfix branch for an issue gathered into the Hotfix (these bases
  are work mode only; in personal mode a work branch starts from the default branch, main, and its PR goes
  to it on GitHub). No work branch targets `develop`. `hotfix/*` is pushed without force (CLAUDE.md
  BRANCH RULE; git-policy denies it).
- `epic/*` (work mode only): only create it from `develop` (or, after Bitbucket deleted it at the epic PR
  merge, from the tested RC tag for an RC bug), merge `develop` in (commit its conflict
  resolution), push without force; task code arrives only via merged task PRs. Any other branch:
  git-policy denies; say so and let Sebastian decide.
- PRs are Sebastian's to open, except: `/task` opens its task PR (target per CLAUDE.md EPIC MODEL) once
  both test levels are green, and `/epic` opens `epic/<EPIC>-<desc>` → `develop` after asking him.
- One commit per milestone: a step a reviewer can judge alone (a subsystem, its wiring, a migration) with
  its tests, not per file, layer or module. A one-milestone task has one commit; a multi-milestone task
  never lands as one blob.
- Fixes after review are never their own commit: `git commit --fixup=<sha>`, then
  `git rebase --autosquash <fork sha>` (fork sha = `git merge-base HEAD <base branch>`; never `-i`).
  Exception: on an already pushed `hotfix/*` a fix is a new commit.
- Message: one imperative sentence, ≤ 7 words, one `-m`, no body, emoji or trailers (`-s`,
  `Co-Authored-By`, `Claude-Session`, "Generated with", `--trailer`); this overrides the harness default.
  git-policy enforces it and prints the fixed command.
