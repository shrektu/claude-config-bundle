from __future__ import annotations

import json
import subprocess
import sys
from collections import Counter
from pathlib import Path

from slop_extra import Rule, analyze, new_findings

SCRIPT = Path(__file__).resolve().parent / "slop_extra.py"


def test_flagged_sample() -> None:
    source = (
        "\ufeff"
        + """
import time
import requests

def f(x, u, obj, name, field, v, key, xs):
    if x > +42:
        pass
    _ = any(y > 99 for y in xs)
    time.sleep(0.5)
    custom_sleep(seconds=45)
    requests.get(u, timeout=30)
    a = 42 + 1  # slop-extra: ignore[MAG003] -- ok
    b = 42.0 + 2
    c = 42 + 3
    d = 42.0 + 4
    getattr(obj, name)
    setattr(obj, field, v)
    getattr(obj, "a", "slop-extra: ignore[DYN002]")
    return vars(obj)[key]
"""
    )
    got = Counter((f.rule, f.key) for f in analyze(source))
    expected = Counter(
        {
            (Rule.MAG001, "42"): 1,
            (Rule.MAG001, "99"): 1,
            (Rule.MAG002, "0.5"): 1,
            (Rule.MAG002, "45"): 1,
            (Rule.MAG002, "30"): 1,
            (Rule.MAG003, "42"): 1,
            (Rule.DYN001, "getattr"): 1,
            (Rule.DYN001, "setattr"): 1,
            (Rule.DYN002, "getattr"): 1,
            (Rule.DYN002, "vars"): 1,
        }
    )
    assert got == expected


def test_allowed_sample() -> None:
    source = """
from enum import Enum
import time

TIMEOUT = 30

class Color(Enum):
    RED = 3
    GREEN = 4
    BLUE = 5

def f(x, v, seconds, amount, t, n, obj, name, delays, retries: int = 5):
    _ = x[2]
    _ = x[1:3]
    _ = 1 << 8
    _ = v & 0xFF
    _ = seconds * 60
    _ = amount / 100
    if t > TIMEOUT:
        pass
    resize(800, 600)
    Button(width=120, height=40)
    time.sleep(1)
    time.sleep(delays[2])
    _ = [lambda x=42: x, lambda x=42: x, lambda x=42: x]
    if n == 0:
        pass
    getattr(obj, "name")
    getattr(obj, name)  # slop-extra: ignore[DYN001] -- loader
"""
    assert analyze(source) == []


def test_new_findings_ignores_baseline() -> None:
    before = "if x > 42:\n    pass\n"
    after = "if x > 42:\n    pass\nif y > 99:\n    pass\n"
    got = new_findings(before, after)
    assert [(f.rule, f.key) for f in got] == [(Rule.MAG001, "99")]


def test_hook_mode(tmp_path: Path) -> None:
    bad_file = tmp_path / "sample.py"
    bad_file.write_text("if x > 42:\n    pass\n", encoding="utf-8")
    res_bad = subprocess.run(
        [sys.executable, str(SCRIPT), "hook"],
        input=json.dumps({"tool_input": {"file_path": str(bad_file)}}),
        capture_output=True,
        text=True,
        check=False,
    )
    assert res_bad.returncode == 2
    assert "MAG001" in res_bad.stderr

    test_file = tmp_path / "test_sample.py"
    test_file.write_text("if x > 42:\n    pass\n", encoding="utf-8")
    res_test = subprocess.run(
        [sys.executable, str(SCRIPT), "hook"],
        input=json.dumps({"tool_input": {"file_path": str(test_file)}}),
        capture_output=True,
        text=True,
        check=False,
    )
    assert res_test.returncode == 0

    txt_file = tmp_path / "notes.txt"
    txt_file.write_text("if x > 42:\n    pass\n", encoding="utf-8")
    res_txt = subprocess.run(
        [sys.executable, str(SCRIPT), "hook"],
        input=json.dumps({"tool_input": {"file_path": str(txt_file)}}),
        capture_output=True,
        text=True,
        check=False,
    )
    assert res_txt.returncode == 0

    res_bad_base = subprocess.run(
        [sys.executable, str(SCRIPT), "check", "--changes", "--base", "origin/nope"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert res_bad_base.returncode == 2


def test_gate_rename_and_non_ascii(tmp_path: Path) -> None:
    subprocess.run(["git", "init", "-b", "main"], cwd=tmp_path, check=True)
    subprocess.run(
        ["git", "config", "user.email", "test@example.com"], cwd=tmp_path, check=True
    )
    subprocess.run(["git", "config", "user.name", "Test"], cwd=tmp_path, check=True)
    old_file = tmp_path / "old.py"
    old_file.write_text("if x > 42:\n    pass\n", encoding="utf-8")
    txt_file = tmp_path / "example.txt"
    txt_file.write_text("if x > 42:\n    pass\n", encoding="utf-8")
    subprocess.run(["git", "add", "old.py", "example.txt"], cwd=tmp_path, check=True)
    subprocess.run(["git", "commit", "-m", "init"], cwd=tmp_path, check=True)

    subprocess.run(["git", "mv", "old.py", "renamed.py"], cwd=tmp_path, check=True)
    subprocess.run(["git", "mv", "example.txt", "example.py"], cwd=tmp_path, check=True)
    cafe = tmp_path / "café.py"
    cafe.write_text("if y > 77:\n    pass\n", encoding="utf-8")
    bad_codec = tmp_path / "bad_codec.py"
    bad_codec.write_text("# coding: base64\naWYgeCA+IDQyOgogICAgcGFzcwo=\n", encoding="utf-8")

    res = subprocess.run(
        [sys.executable, str(SCRIPT), "check", "--changes", "--base", "main"],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        check=False,
    )
    assert res.returncode == 1
    assert "café.py" in res.stdout
    assert "example.py" in res.stdout
    assert "renamed.py" not in res.stdout
