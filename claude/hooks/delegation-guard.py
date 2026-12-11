#!/usr/bin/env python3
"""PreToolUse(Agent|Task) hook: implementer and cleanup need complete prompts; archived agents are denied."""

import json
import os
import re
import sys
from typing import Callable, NamedTuple

IMPLEMENTER_TYPES = ("implementer",)
CLEANUP_AGENT = "cleanup"
ARCHIVED_AGENTS = {
    "gemini-planner-runner": "Opus writes the plan itself (flow v3)",
    "plan-gate-runner": "there is no plan gate in flow v3",
    "gemini-review-runner": "`codex-runner` (personal mode: `reviewer-opus`)",
    "opencode-runner": "`scout` for searches, `implementer` for code",
}
ARCHIVED_REASON = (
    "`{agent}` is archived in flow v3; use {replacement} "
    "(see the `delegate` and `review` skills)."
)
ACCEPTANCE_MARKERS = ("acceptance_criteria", "acceptance criteria")
VERIFY_MARKER = "verify --"
REPO_BOUNDARY_MARKERS = (
    "may not touch",
    "only touch",
    "must not touch",
    "do not modify anything under",
)
PHASE_MARKERS = ("tdd_phases", "tdd phases")
SEARCH_AGENT_MODELS = {"Explore": "haiku", "general-purpose": "sonnet"}
GUARD_PREFIX = "delegation-guard: "
SEARCH_MODEL_REASON = GUARD_PREFIX + "search agent defaults to {model}"
MODE_VAR = "CLAUDE_MODE"
PERSONAL_MODE = "personal"
CODEX_AGENT = "codex-runner"
CODEX_OFF_REASON = (
    "Personal mode (CLAUDE_MODE=personal): Codex is off, skip the Codex slot. "
    f"`{CODEX_AGENT}` is not spawned and nothing is spawned in its place; "
    "the final review is `reviewer-opus` alone."
)
REUSE_LINE_RE = re.compile(r"^\s*reuse\b", re.IGNORECASE | re.MULTILINE)
FIX_ROUND_LINE_RE = re.compile(r"^\s*findings\b", re.IGNORECASE | re.MULTILINE)
GIT_SAFETY_MARKER = "Never revert or discard changes you did not make"
CLASS_MARKERS = (
    "class\nxs",
    "class: xs",
    "class xs",
    "class\ns",
    "class\nm",
    "class\nl",
    "class\nxl",
    "class: s",
    "class: m",
    "class: l",
    "class: xl",
    "class s",
    "class m",
    "class l",
    "class xl",
)
ABSOLUTE_PATH_RE = re.compile(r"(^|[\s`'\"(\[=])/[A-Za-z0-9_./-]+")

GIT_SAFETY_LINE = (
    GIT_SAFETY_MARKER
    + " (checkout/restore/stash/reset/clean are blocked by a hook); "
    "if you think a revert is needed, stop and report."
)
SUBAGENT_KEYS = ("subagent_type", "agent_type")


class Requirement(NamedTuple):
    hint: str
    present: Callable


def _has_any(text: str, markers: tuple[str, ...]) -> bool:
    """Tell whether the text contains any marker, ignoring case."""
    lowered = text.lower()
    return any(marker.lower() in lowered for marker in markers)


def _is_fix_round(text: str) -> bool:
    """Tell whether the prompt has a findings section."""
    return bool(FIX_ROUND_LINE_RE.search(text))


def _is_new_task(text: str) -> bool:
    """Tell whether the prompt starts a task rather than a fix round."""
    return _has_any(text, PHASE_MARKERS) and not _is_fix_round(text)


def _reuse_requirement_met(text: str) -> bool:
    """Tell whether the prompt needs no reuse section or has one."""
    return not _is_new_task(text) or bool(REUSE_LINE_RE.search(text))


REQUIREMENTS = (
    Requirement(
        "an `acceptance_criteria:` section saying what must be true "
        "when the task is done",
        lambda text: _has_any(text, ACCEPTANCE_MARKERS),
    ),
    Requirement(
        "the test command to run as `~/.claude/bin/verify -- <command>` "
        "(the prompt must contain `verify --`)",
        lambda text: VERIFY_MARKER in text.lower(),
    ),
    Requirement(
        "at least one absolute path, so the implementer does not guess "
        "where the code lives",
        lambda text: bool(ABSOLUTE_PATH_RE.search(text)),
    ),
    Requirement(
        f'the git-safety line: "{GIT_SAFETY_LINE}"',
        lambda text: GIT_SAFETY_MARKER.lower() in text.lower(),
    ),
    Requirement(
        "the repo boundary, e.g. "
        '"Repos: you may only touch <paths>; you may not touch <paths>"',
        lambda text: _has_any(text, REPO_BOUNDARY_MARKERS),
    ),
    Requirement(
        "either a `tdd_phases` section (new task) or a `findings` list "
        "(fix round) — without them the implementer has no phase ladder "
        "to work",
        lambda text: _has_any(text, PHASE_MARKERS) or _is_fix_round(text),
    ),
    Requirement(
        "the task `class` (XS, S, M, L or XL), which sets the TDD ladder "
        "the implementer works",
        lambda text: _has_any(text, CLASS_MARKERS) or _is_fix_round(text),
    ),
    Requirement(
        "a `reuse` section: the existing helpers, types, constants and "
        "components this milestone must use (file:line), or "
        "`none — searched: <terms>`",
        _reuse_requirement_met,
    ),
)

CLEANUP_REQUIREMENTS = (
    Requirement(
        "a `findings:` list of what to fix (gate output, aislop, "
        "habits, cleanliness findings)",
        lambda text: _is_fix_round(text),
    ),
    Requirement(
        "the absolute repo path, so the cleanup agent does not guess "
        "where the code lives",
        lambda text: bool(ABSOLUTE_PATH_RE.search(text)),
    ),
)

BARE_MODEL_REASON = (
    "a bare `model` without `subagent_type` loses the agent contract "
    "and its reasoning effort. Implementation goes to `implementer` "
    "(DeepSeek Flash via opencode) instead — see the `delegate` skill."
)


def deny(reason: str) -> None:
    """Print a deny decision and exit."""
    print(
        json.dumps(
            {
                "hookSpecificOutput": {
                    "hookEventName": "PreToolUse",
                    "permissionDecision": "deny",
                    "permissionDecisionReason": GUARD_PREFIX + reason,
                }
            }
        )
    )
    sys.exit(0)


def default_search_model(tool_input: dict[str, object], model: str) -> None:
    """Print an allow decision that sets the search agent's model."""
    decision = {
        "hookEventName": "PreToolUse",
        "permissionDecision": "allow",
        "permissionDecisionReason": SEARCH_MODEL_REASON.format(model=model),
        "updatedInput": {**tool_input, "model": model},
    }
    print(json.dumps({"hookSpecificOutput": decision}))


def personal_mode() -> bool:
    """Tell whether this machine runs in personal mode."""
    return os.environ.get(MODE_VAR, "").strip().lower() == PERSONAL_MODE


def subagent_type(tool_input: dict[str, object]) -> str | None:
    """Return the stripped subagent type of a spawn, if it has one."""
    for key in SUBAGENT_KEYS:
        value = tool_input.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return None


def main():
    try:
        payload = json.load(sys.stdin)
        if not isinstance(payload, dict) or payload.get("tool_name") not in (
            None,
            "Agent",
            "Task",
        ):
            return
        tool_input = payload.get("tool_input")
        if not isinstance(tool_input, dict):
            return
        agent = subagent_type(tool_input)
        model = tool_input.get("model")
        if agent is None:
            if isinstance(model, str) and model.strip():
                deny(BARE_MODEL_REASON)
            return
        has_model = isinstance(model, str) and bool(model.strip())
        if agent in SEARCH_AGENT_MODELS and not has_model:
            default_search_model(tool_input, SEARCH_AGENT_MODELS[agent])
            return
        if agent == CODEX_AGENT and personal_mode():
            deny(CODEX_OFF_REASON)
        if agent in ARCHIVED_AGENTS:
            deny(
                ARCHIVED_REASON.format(
                    agent=agent, replacement=ARCHIVED_AGENTS[agent]
                )
            )
        if agent not in IMPLEMENTER_TYPES and agent != CLEANUP_AGENT:
            return
        prompt = tool_input.get("prompt")
        if not isinstance(prompt, str):
            return
        requirements = (
            CLEANUP_REQUIREMENTS if agent == CLEANUP_AGENT else REQUIREMENTS
        )
        missing = [req.hint for req in requirements if not req.present(prompt)]
        if missing:
            items = "".join(f"\n  - {hint}" for hint in missing)
            deny(
                f"the prompt for `{agent}` is missing:{items}\n"
                "Add them (the `delegate` skill has the template) "
                "and spawn it again."
            )
    except SystemExit:
        raise
    except Exception:
        return


if __name__ == "__main__":
    main()
