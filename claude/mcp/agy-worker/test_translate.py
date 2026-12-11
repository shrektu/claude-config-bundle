import json
from collections import Counter
from pathlib import Path

import agy_reports
import agy_worker
import jsonschema
import pytest
from agy_reports import Problem, TranslationOutput
from helpers_test import (
    NO_TOOLS_SENTENCE,
    TRANSLATE_ENTRIES,
    TRANSLATE_STRUCTURED,
    FakeAgy,
    translate,
)


def records(*pairs: tuple[str, str]) -> TranslationOutput:
    return TranslationOutput.model_validate(
        {"translations": [{"key": k, "text": t} for k, t in pairs]}
    )


LINK_SOURCE = '<a title=">original">Open</a>'
LINK_CHANGED = '<a title=">changed">Otwórz</a>'
REFERENCE = '$t(key, {"defaultValue":"a)b"})'
REFERENCE_SOURCE = f"Hello {REFERENCE}"
REFERENCE_CHANGED = 'Cześć $t(key, {"defaultValue":"a)c"})'


def test_placeholders_counts_every_supported_syntax() -> None:
    text = "Hi {{name}} {count} %s %d <b>x</b> $t(a.b) {{name}}"

    assert agy_reports.placeholders(text) == Counter(
        {
            "{{name}}": 2,
            "{count}": 1,
            "%s": 1,
            "%d": 1,
            "<b>": 1,
            "</b>": 1,
            "$t(a.b)": 1,
        }
    )


def test_placeholder_problem_names_expected_and_actual() -> None:
    assert agy_reports.placeholder_problem("A {{x}}", "B {{x}}") is None
    assert agy_reports.placeholder_problem("A {{x}}", "B {{y}}") == (
        "placeholders differ: expected ['{{x}}'], got ['{{y}}']"
    )


def test_tag_attribute_change_reported_unit() -> None:
    problem = agy_reports.placeholder_problem(LINK_SOURCE, LINK_CHANGED)

    assert problem == (
        "placeholders differ: expected ['</a>', '<a title=\">original\">'], "
        "got ['</a>', '<a title=\">changed\">']"
    )


def test_tag_with_quoted_angle_bracket_kept_intact_is_clean() -> None:
    kept = '<a title=">original">Otwórz</a>'

    assert agy_reports.placeholder_problem(LINK_SOURCE, kept) is None


def test_translation_report_flags_missing_extra_and_placeholder_unit() -> None:
    entries = {
        "greeting": "Hello {{name}}",
        "bye": "Goodbye",
        "ok": "OK",
    }
    output = records(
        ("farewell", "Pa"), ("ok", "Dobrze"), ("greeting", "Cześć")
    )

    report = agy_reports.translation_report("m", entries, output)

    assert list(report.translations.items()) == [
        ("greeting", "Cześć"),
        ("ok", "Dobrze"),
    ]
    assert report.problems == [
        Problem(
            key="greeting",
            problem="placeholders differ: expected ['{{name}}'], got []",
        ),
        Problem(key="bye", problem="missing"),
        Problem(key="farewell", problem="not in the input"),
    ]


def test_duplicate_key_first_text_delivered_unit() -> None:
    output = records(("bye", "Pa"), ("bye", "Do widzenia"))

    report = agy_reports.translation_report("m", {"bye": "Goodbye"}, output)

    assert report.translations == {"bye": "Pa"}
    assert report.problems == [
        Problem(key="bye", problem="returned more than once")
    ]


def test_duplicate_key_reports_duplicate_before_placeholder_unit() -> None:
    output = records(("greeting", "Cześć"), ("greeting", "Cześć {{name}}"))

    report = agy_reports.translation_report(
        "m", {"greeting": "Hello {{name}}"}, output
    )

    assert report.problems == [
        Problem(key="greeting", problem="returned more than once"),
        Problem(
            key="greeting",
            problem="placeholders differ: expected ['{{name}}'], got []",
        ),
    ]


def test_duplicated_extra_key_reported_once_unit() -> None:
    output = records(("a", "A"), ("extra", "x"), ("extra", "y"))

    report = agy_reports.translation_report("m", {"a": "a"}, output)

    assert report.translations == {"a": "A"}
    assert report.problems == [
        Problem(key="extra", problem="not in the input")
    ]


def test_missing_key_has_no_placeholder_problem_unit() -> None:
    report = agy_reports.translation_report(
        "m", {"greeting": "Hello {{name}}"}, records()
    )

    assert report.problems == [Problem(key="greeting", problem="missing")]


def test_empty_translations_list_marks_every_key_missing_unit() -> None:
    report = agy_reports.translation_report(
        "m", {"b": "B", "a": "A"}, records()
    )

    assert report.translations == {}
    assert report.problems == [
        Problem(key="b", problem="missing"),
        Problem(key="a", problem="missing"),
    ]


def test_key_colons_and_whitespace_are_kept_unit() -> None:
    output = records((" General:save ", "Zapisz"))

    report = agy_reports.translation_report(
        "m", {" General:save ": "Save"}, output
    )

    assert report.translations == {" General:save ": "Zapisz"}
    assert report.problems == []


def test_namespaced_key_round_trips_unit() -> None:
    output = TranslationOutput.model_validate(
        {"translations": [{"key": "General:save", "text": "Zapisz"}]}
    )

    report = agy_reports.translation_report(
        "m", {"General:save": "Save"}, output
    )

    assert report.translations == {"General:save": "Zapisz"}
    assert report.problems == []


@pytest.mark.usefixtures("fake_agy")
def test_namespaced_key_round_trips_through_translate(
    allowlisted_repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    structured = {
        "translations": [
            {"key": "General:save", "text": "Zapisz"},
            {
                "key": "General:itemsSelected",
                "text": "Wybrano: {{count}}",
            },
        ]
    }
    monkeypatch.setenv("AGY_FAKE_STRUCTURED", json.dumps(structured))
    entries = {
        "General:save": "Save",
        "General:itemsSelected": "{{count}} selected",
    }

    raw = translate(allowlisted_repo, entries)

    assert not raw.startswith("AGY-UNAVAILABLE")
    result = json.loads(raw)
    assert result["translations"] == {
        "General:save": "Zapisz",
        "General:itemsSelected": "Wybrano: {{count}}",
    }
    assert result["problems"] == []


def test_i18n_reference_argument_change_reported_unit() -> None:
    problem = agy_reports.placeholder_problem(
        REFERENCE_SOURCE, REFERENCE_CHANGED
    )

    assert problem is not None
    assert problem.startswith("placeholders differ")


def test_i18n_reference_kept_intact_is_clean_unit() -> None:
    kept = f"Cześć {REFERENCE}"

    assert agy_reports.placeholder_problem(REFERENCE_SOURCE, kept) is None


@pytest.mark.usefixtures("fake_agy")
def test_translate_i18n_reference_argument_change_reported(
    allowlisted_repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    changed = {"translations": [{"key": "k", "text": REFERENCE_CHANGED}]}
    monkeypatch.setenv("AGY_FAKE_STRUCTURED", json.dumps(changed))

    result = json.loads(translate(allowlisted_repo, {"k": REFERENCE_SOURCE}))

    assert [problem["key"] for problem in result["problems"]] == ["k"]
    assert result["problems"][0]["problem"].startswith("placeholders differ")


@pytest.mark.usefixtures("fake_agy")
def test_translate_tag_attribute_change_reported(
    allowlisted_repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    changed = {"translations": [{"key": "link", "text": LINK_CHANGED}]}
    monkeypatch.setenv("AGY_FAKE_STRUCTURED", json.dumps(changed))

    result = json.loads(translate(allowlisted_repo, {"link": LINK_SOURCE}))

    assert [problem["key"] for problem in result["problems"]] == ["link"]
    assert result["problems"][0]["problem"].startswith("placeholders differ")


@pytest.mark.usefixtures("fake_agy")
def test_translate_placeholder_lost_reported(
    allowlisted_repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    lost = {
        "translations": [
            {"key": "greeting", "text": "Cześć"},
            {"key": "bye", "text": "Do widzenia"},
        ],
    }
    monkeypatch.setenv("AGY_FAKE_STRUCTURED", json.dumps(lost))

    result = json.loads(translate(allowlisted_repo, TRANSLATE_ENTRIES))

    assert result["problems"] == [
        {
            "key": "greeting",
            "problem": "placeholders differ: expected ['{{name}}'], got []",
        }
    ]
    assert result["translations"]["bye"] == "Do widzenia"


@pytest.mark.usefixtures("fake_agy")
def test_translate_missing_and_extra_keys_reported(
    allowlisted_repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    wrong_keys = {
        "translations": [
            {"key": "greeting", "text": "Cześć {{name}}"},
            {"key": "farewell", "text": "Pa"},
        ],
    }
    monkeypatch.setenv("AGY_FAKE_STRUCTURED", json.dumps(wrong_keys))

    result = json.loads(translate(allowlisted_repo, TRANSLATE_ENTRIES))

    assert result["translations"] == {"greeting": "Cześć {{name}}"}
    assert result["problems"] == [
        {"key": "bye", "problem": "missing"},
        {"key": "farewell", "problem": "not in the input"},
    ]


def test_translate_refusal_names_the_offending_model_case_insensitively(
    fake_agy: FakeAgy, allowlisted_repo: Path
) -> None:
    result = agy_worker.agy_translate(
        project_path=str(allowlisted_repo),
        entries=TRANSLATE_ENTRIES,
        source_lang="en",
        target_lang="pl",
        model="Gemini-4-ARGON-low",
    )

    assert result.startswith("AGY-UNAVAILABLE: ")
    assert "Gemini-4-ARGON-low" in result
    assert not fake_agy.ran()


def test_nul_in_project_path_unavailable(fake_agy: FakeAgy) -> None:
    result = agy_worker.agy_translate(
        project_path="repo\0x",
        entries=TRANSLATE_ENTRIES,
        source_lang="en",
        target_lang="pl",
    )

    assert result.startswith("AGY-UNAVAILABLE: ")
    assert not fake_agy.ran()


def test_translate_sends_no_tools_preamble_and_record_list_schema(
    fake_agy: FakeAgy, allowlisted_repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("AGY_FAKE_STRUCTURED", json.dumps(TRANSLATE_STRUCTURED))
    translate(allowlisted_repo, TRANSLATE_ENTRIES)
    argv = fake_agy.invocation().argv
    raw_schema = argv[argv.index("--json-schema") + 1]
    schema = json.loads(raw_schema)

    assert argv[1].startswith(f"{NO_TOOLS_SENTENCE}\n\n")
    assert schema["properties"]["translations"]["type"] == "array"
    assert "$defs" not in raw_schema
    assert "$ref" not in raw_schema
    jsonschema.validate(TRANSLATE_STRUCTURED, schema)
    for rejected in (
        {"translations": {"General:save": "Zapisz"}},
        {"translations": [{"key": "a"}]},
        {"translations": [{"key": "a", "text": 3}]},
    ):
        with pytest.raises(jsonschema.ValidationError):
            jsonschema.validate(rejected, schema)


@pytest.mark.usefixtures("fake_agy")
def test_translate_rejects_old_mapping_payload(
    allowlisted_repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    old = {"translations": {"greeting": "Cześć {{name}}", "bye": "Pa"}}
    monkeypatch.setenv("AGY_FAKE_STRUCTURED", json.dumps(old))

    result = translate(allowlisted_repo, TRANSLATE_ENTRIES)

    assert result.startswith("AGY-UNAVAILABLE: ")
    assert "schema output invalid" in result


@pytest.mark.usefixtures("fake_agy")
def test_translate_duplicate_key_reported_first_text_kept(
    allowlisted_repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    payload = {
        "translations": [
            {"key": "bye", "text": "Pa"},
            {"key": "bye", "text": "Do widzenia"},
        ]
    }
    monkeypatch.setenv("AGY_FAKE_STRUCTURED", json.dumps(payload))

    result = json.loads(translate(allowlisted_repo, {"bye": "Goodbye"}))

    assert result["translations"] == {"bye": "Pa"}
    assert result["problems"] == [
        {"key": "bye", "problem": "returned more than once"}
    ]
