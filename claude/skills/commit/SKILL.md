---
name: commit
description: Branch and commit rules on this machine. Load when git-policy rejects something or the commit split is unclear — not before every commit.
---

- Work branches (commit, push; force only `--force-with-lease`): `feature/<ID>-<desc>`, `bugfix/*`,
  `hotfix/*`, `test/*`; `<desc>` is a short English kebab-case summary of the Jira title, the same in
  every repo. Personal mode: a work branch starts from `main` and its PR goes to `main` on GitHub.
- Work mode bases: an epic's task branches from `epic/<EPIC>-<desc>` (or from the unmerged task branch it
  stands on) and its PR targets that base; once the task below merges, retarget it to the epic branch.
  `epic/<EPIC>-<desc>` is created from `develop` (after its merge, from the tested RC tag for an RC bug),
  takes `develop` merges with the conflict resolution committed, and is pushed without force; only
  `epic/*` PRs target `develop`. Hotfix: `hotfix/<ID>-<desc>` from the last release tag on `master`,
  PR `[HOTFIX][<ID>] …` → `master`, never force-pushed.
- Once an RC tag or a QA approve sits on a branch, no push without Sebastian. Any other branch: no
  commit, push, merge, rebase, reset, tag or delete; git-policy denies it and Sebastian decides.
- One commit per step a reviewer can judge alone (a subsystem, its wiring, a migration), not per file.
  Fixes after review: `git commit --fixup=<sha>`, then `git rebase --autosquash <merge-base>` (never
  `-i`) before the first push; on a pushed `hotfix/*` a new commit instead.
- Message: one imperative sentence, ≤ 7 words, one `-m`, no body, emoji or trailers (`-s`,
  `Co-Authored-By`, `Claude-Session`, "Generated with", `--trailer`); this overrides the harness default.
  git-policy enforces it and prints the fixed command.
