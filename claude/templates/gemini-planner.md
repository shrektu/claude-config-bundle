# Plan template

The orchestrator (Opus, effort high) writes the plan itself from the scope and the code it read (code
lookups through `scout`); this file is the section list. Open questions go into
the plan. No gate follows: open every `reuse` file:line before the delegation goes out.

## The plan (English, short; Polish only where you quote the ticket)

- **class**: XS / S / M / L / XL by the definitions in the scope, with a one-line reason.
- **objective**, **constraints**, **files** (exact paths, functions, signatures, data shapes; what changes
  and what must not).
- **reuse**: existing helpers, types, constants, components and test fixtures to build on, each as
  `file:line` you actually found; or `none — searched: <terms>`.
- **root cause** (bugs only): a `file:line` trace to where the bad value originates, with the evidence.
- **tdd_phases**: the class's ladder phase by phase; acceptance tests one per expected result; the external
  boundaries that get fakes; per phase `expected_red:` the assertion that must fail and why.
- **failure modes**: ~5 inputs or conditions the ticket implies but no test above covers (empty, boundary,
  concurrent, wrong type, permission, timezone…), each with a named test in the phase that owns the code.
- **milestones** (L/XL): dependent ones in order, independent ones marked as parallel.
- **risks**, and **open questions**: every assumption that changes behaviour, compatibility, data shape,
  public API or maintenance cost, phrased so Sebastian can answer it.

No architecture left open in an XL plan: an unsettled design choice is an open question, not a guess.
Write no code.
