import re
from pathlib import Path

import agy_worker
import pytest
from helpers_test import EXECUTABLE_MODE, FakeAgy

SCOPE = "Replace the polling loop with an interrupt handler"
PLAN_BODY = "1. Add the handler.\n2. Adapt the tests."
NEON_MODEL = "gemini-4-neon-medium"
PLANNER_TEMPLATE = (
    "# Gemini planner — house rules\n\n"
    "You are the planner. Never ask questions back mid-run.\n\n"
    "## The plan\n\n"
    "Write the plan.\n"
)
FACTS_SCRIPT = "#!/bin/sh\necho 'repo-facts: '$1\n"
HABITS_SCRIPT = "#!/bin/sh\necho 'habits: '$*\n"
REPO_FACTS_FILE = ".claude/bin/repo-facts"
HABITS_FILE = ".claude/bin/habits"
TEMPLATE_FILE = ".claude/templates/gemini-planner.md"
SNAPSHOT_NOTE = "read-only snapshot of the working tree"
CONTEXT_FACTS_FILE = "_context/repo-facts.txt"
CONTEXT_HABITS_FILE = "_context/habits.txt"
ATTACHMENT_CONTEXT_FILE = "_context/attachments/mockup.txt"


def write_executable(path: Path, source: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(source)
    path.chmod(EXECUTABLE_MODE)


@pytest.fixture
def planner_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    home = tmp_path / "planner-home"
    write_executable(home / REPO_FACTS_FILE, FACTS_SCRIPT)
    write_executable(home / HABITS_FILE, HABITS_SCRIPT)
    template = home / TEMPLATE_FILE
    template.parent.mkdir(parents=True, exist_ok=True)
    template.write_text(PLANNER_TEMPLATE)
    monkeypatch.setenv("HOME", str(home))
    return home


def call_plan(repo: Path, **kwargs: object) -> str:
    result: str = agy_worker.agy_plan(project_path=str(repo), **kwargs)
    return result


@pytest.mark.usefixtures("planner_home")
def test_agy_plan_returns_neon_plan(
    fake_agy: FakeAgy,
    allowlisted_repo: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("AGY_FAKE_RESPONSE", PLAN_BODY)

    result = call_plan(allowlisted_repo, scope=SCOPE)

    header = result.split("\n\nPlan:\n", 1)[0]
    assert re.fullmatch(
        "Gemini plan completed "
        rf"\(model={NEON_MODEL}, commit=[0-9a-f]{{40}}\)\.",
        header,
    )
    assert result.endswith(f"\n\nPlan:\n{PLAN_BODY}")
    argv = fake_agy.invocation().argv
    assert argv[argv.index("--model") + 1] == NEON_MODEL
    assert "--json-schema" not in argv


@pytest.mark.usefixtures("planner_home")
def test_agy_plan_prompt_has_template_scope_and_feedback(
    fake_agy: FakeAgy, allowlisted_repo: Path
) -> None:
    call_plan(
        allowlisted_repo,
        scope=SCOPE,
        previous_plan="OLD PLAN",
        feedback="shorter",
    )

    invocation = fake_agy.invocation()
    prompt = invocation.argv[1]
    assert prompt.startswith(f"{PLANNER_TEMPLATE.strip()}\n\n")
    assert "Read files in as few turns as possible" in prompt
    assert "Never guess a file name" in prompt
    assert SNAPSHOT_NOTE in prompt
    assert f"Scope:\n{SCOPE}" in prompt
    assert "Previous plan:\nOLD PLAN" in prompt
    assert "Feedback on the previous plan:\nshorter" in prompt
    assert "Repository files:" in prompt
    assert "--json-schema" not in invocation.argv


@pytest.mark.usefixtures("planner_home")
def test_agy_plan_prompt_describes_working_tree_snapshot(
    fake_agy: FakeAgy, allowlisted_repo: Path
) -> None:
    call_plan(allowlisted_repo, scope=SCOPE)

    prompt = fake_agy.invocation().argv[1]
    assert "uncommitted and untracked files included" in prompt
    assert "HEAD commit" not in prompt


@pytest.mark.usefixtures("planner_home")
def test_agy_plan_workspace_has_context_files(
    fake_agy: FakeAgy,
    allowlisted_repo: Path,
    tmp_path: Path,
) -> None:
    attachment = tmp_path / "mockup.txt"
    attachment.write_text("ATTACHMENT")

    call_plan(
        allowlisted_repo, scope=SCOPE, attachment_paths=[str(attachment)]
    )

    invocation = fake_agy.invocation()
    root = allowlisted_repo.resolve()
    assert invocation.files[CONTEXT_FACTS_FILE] == f"repo-facts: {root}\n"
    assert invocation.files[CONTEXT_HABITS_FILE] == (
        f"habits: list --repo {root} --max-chars 60000\n"
    )
    assert invocation.files[ATTACHMENT_CONTEXT_FILE] == "ATTACHMENT"
    assert list(fake_agy.work_dir.iterdir()) == []


FACTS_FAILING_SCRIPT = "#!/bin/sh\necho boom >&2\nexit 3\n"


@pytest.mark.usefixtures("planner_home")
def test_agy_plan_rejects_blank_scope(
    fake_agy: FakeAgy, allowlisted_repo: Path
) -> None:
    result = call_plan(allowlisted_repo, scope="   ")

    assert result.startswith("AGY-UNAVAILABLE: ")
    assert "scope is empty" in result
    assert not fake_agy.ran()


def test_agy_plan_fails_when_template_missing(
    fake_agy: FakeAgy, allowlisted_repo: Path, planner_home: Path
) -> None:
    (planner_home / TEMPLATE_FILE).unlink()

    result = call_plan(allowlisted_repo, scope=SCOPE)

    assert result.startswith("AGY-UNAVAILABLE: ")
    assert "cannot read the planner template" in result
    assert "gemini-planner.md" in result
    assert not fake_agy.ran()


@pytest.mark.parametrize(
    ("script", "label"),
    [(REPO_FACTS_FILE, "repo-facts"), (HABITS_FILE, "habits")],
)
def test_agy_plan_fails_when_repo_facts_fails(
    fake_agy: FakeAgy,
    allowlisted_repo: Path,
    planner_home: Path,
    script: str,
    label: str,
) -> None:
    write_executable(planner_home / script, FACTS_FAILING_SCRIPT)

    result = call_plan(allowlisted_repo, scope=SCOPE)

    assert result.startswith("AGY-UNAVAILABLE: ")
    assert f"{label} failed (exit code 3): boom" in result
    assert not fake_agy.ran()


@pytest.mark.parametrize("kind", ["missing", "directory"])
@pytest.mark.usefixtures("planner_home")
def test_agy_plan_rejects_missing_attachment(
    fake_agy: FakeAgy,
    allowlisted_repo: Path,
    tmp_path: Path,
    kind: str,
) -> None:
    path = tmp_path / "no-such-attachment.txt"
    if kind == "directory":
        path.mkdir()

    result = call_plan(
        allowlisted_repo, scope=SCOPE, attachment_paths=[str(path)]
    )

    assert result.startswith("AGY-UNAVAILABLE: ")
    assert "is missing or not a regular file" in result
    assert "no-such-attachment.txt" in result
    assert not fake_agy.ran()


@pytest.mark.usefixtures("planner_home")
def test_agy_plan_rejects_duplicate_attachment_basename(
    fake_agy: FakeAgy,
    allowlisted_repo: Path,
    tmp_path: Path,
) -> None:
    first = tmp_path / "first"
    first.mkdir()
    (first / "mockup.txt").write_text("one")
    second = tmp_path / "second"
    second.mkdir()
    (second / "mockup.txt").write_text("two")

    result = call_plan(
        allowlisted_repo,
        scope=SCOPE,
        attachment_paths=[
            str(first / "mockup.txt"),
            str(second / "mockup.txt"),
        ],
    )

    assert result.startswith("AGY-UNAVAILABLE: ")
    assert "two attachments share the basename mockup.txt" in result
    assert not fake_agy.ran()


@pytest.mark.usefixtures("planner_home")
def test_agy_plan_rejects_empty_response(
    fake_agy: FakeAgy,
    allowlisted_repo: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("AGY_FAKE_MODE", "empty")

    result = call_plan(allowlisted_repo, scope=SCOPE)

    assert result.startswith("AGY-UNAVAILABLE: ")
    assert "empty response" in result
    assert fake_agy.ran()
