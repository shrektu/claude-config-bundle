#!/usr/bin/env python3
from __future__ import annotations

import argparse
import ast
import importlib.util
import io
import json
import re
import subprocess
import sys
import tokenize
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path
from typing import TypeGuard

QUIET_VALUES = frozenset({-1, 0, 1})
UNIT_FACTORS = frozenset(
    {24, 60, 100, 1000, 1024, 3600, 86400, 1_000_000, 1_000_000_000}
)
UPPER_NAME_RE = re.compile(r"^[A-Z][A-Z0-9_]*$")
DELAY_KW_RE = re.compile(r"(^|_)(timeout|delay|interval|backoff)(_|$)")
IGNORE_RE = re.compile(r"slop-extra:\s*ignore\[([^\]]+)\]")

ENUM_BASES = frozenset({"Enum", "IntEnum", "StrEnum", "Flag", "IntFlag"})
DYN_BUILTINS = frozenset({"getattr", "hasattr", "setattr", "delattr"})
DYN_SKIP_FUNCS = frozenset(
    {"__getattr__", "__getattribute__", "__setattr__", "__delattr__", "__dir__"}
)
DYN_DICT_FUNCS = frozenset({"vars", "globals", "locals"})
BIT_OPS = (ast.LShift, ast.RShift, ast.BitAnd, ast.BitOr, ast.BitXor)
SCALE_OPS = (ast.Mult, ast.Div, ast.FloorDiv, ast.Mod)
TEST_DIR_NAMES = frozenset({"tests", "test"})
MIN_REPEAT_COUNT = 3
MIN_DYN_ARGS = 2
GETATTR_DEFAULT_ARGS = 3
HASATTR_ARGS = 2
SLEEP_SUFFIX = "sleep"
DICT_ATTR = "__dict__"
EXIT_ERROR = 2


class Rule(StrEnum):
    """Rule identifiers for slop_extra findings."""

    MAG001 = "MAG001"
    MAG002 = "MAG002"
    MAG003 = "MAG003"
    DYN001 = "DYN001"
    DYN002 = "DYN002"


@dataclass(frozen=True, slots=True)
class Finding:
    """Single slop finding at a source location."""

    line: int
    column: int
    rule: Rule
    key: str
    message: str


@dataclass(frozen=True, slots=True)
class NumericLiteral:
    """Numeric literal AST node with its signed value."""

    node: ast.expr
    value: int | float


@dataclass(frozen=True, slots=True)
class AstContexts:
    """AST node id sets for exemption and rule matching."""

    exempt_ids: set[int] = field(default_factory=set)
    call_arg_ids: set[int] = field(default_factory=set)
    scaled_ids: set[int] = field(default_factory=set)
    compare_ids: set[int] = field(default_factory=set)
    delay_ids: set[int] = field(default_factory=set)


def _make_finding(node: ast.expr, rule: Rule, key: str, message: str) -> Finding:
    """Create a Finding from an AST node's source position."""
    return Finding(node.lineno, node.col_offset + 1, rule, key, message)


def _is_number(value: object) -> TypeGuard[int | float]:
    """Return True for int or float values that are not bool."""
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _collect_subtree_ids(root: ast.AST, target: set[int]) -> None:
    """Add id() of root and all its descendants to target."""
    target.update(id(child) for child in ast.walk(root))


def _is_upper_assign(node: ast.Assign | ast.AnnAssign) -> bool:
    """Return True when all assignment targets are UPPER_CASE names."""
    targets = node.targets if isinstance(node, ast.Assign) else [node.target]
    return bool(targets) and all(
        isinstance(t, ast.Name) and bool(UPPER_NAME_RE.match(t.id)) for t in targets
    )


def _simple_name(node: ast.expr) -> str | None:
    """Return the bare name of a Name or the attr of an Attribute."""
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return node.attr
    return None


def _collect_call_contexts(node: ast.Call, ctx: AstContexts) -> None:
    """Record call argument ids and delay-like argument ids of a call."""
    callee = _simple_name(node.func)
    is_sleep = callee is not None and callee.endswith(SLEEP_SUFFIX)
    for arg in node.args:
        _collect_subtree_ids(arg, ctx.call_arg_ids)
        if is_sleep:
            _collect_subtree_ids(arg, ctx.delay_ids)
    for kw in node.keywords:
        _collect_subtree_ids(kw.value, ctx.call_arg_ids)
        if is_sleep or (kw.arg is not None and DELAY_KW_RE.search(kw.arg)):
            _collect_subtree_ids(kw.value, ctx.delay_ids)


def _collect_contexts(tree: ast.AST) -> AstContexts:
    """Collect structural-exempt, call-arg, scaled, compare, and delay id sets."""
    ctx = AstContexts()
    exempt = ctx.exempt_ids
    for node in ast.walk(tree):
        if isinstance(node, ast.Subscript):
            _collect_subtree_ids(node.slice, exempt)
        elif isinstance(node, ast.BinOp) and isinstance(node.op, BIT_OPS):
            _collect_subtree_ids(node.left, exempt)
            _collect_subtree_ids(node.right, exempt)
        elif isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Invert):
            _collect_subtree_ids(node.operand, exempt)
        elif isinstance(node, ast.AugAssign) and isinstance(node.op, BIT_OPS):
            _collect_subtree_ids(node.value, exempt)
        elif isinstance(node, ast.BinOp) and isinstance(node.op, SCALE_OPS):
            ctx.scaled_ids.update((id(node.left), id(node.right)))
        elif isinstance(node, ast.AugAssign) and isinstance(node.op, SCALE_OPS):
            ctx.scaled_ids.add(id(node.value))
        elif isinstance(node, (ast.Assign, ast.AnnAssign)):
            if isinstance(node, ast.AnnAssign):
                _collect_subtree_ids(node.annotation, exempt)
            if node.value is not None and _is_upper_assign(node):
                _collect_subtree_ids(node.value, exempt)
        elif isinstance(node, ast.ClassDef):
            if any(_simple_name(base) in ENUM_BASES for base in node.bases):
                for stmt in node.body:
                    _collect_subtree_ids(stmt, exempt)
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)):
            _collect_subtree_ids(node.args, exempt)
            if not isinstance(node, ast.Lambda) and node.returns is not None:
                _collect_subtree_ids(node.returns, exempt)
        elif isinstance(node, ast.Compare):
            ctx.compare_ids.update(id(item) for item in (node.left, *node.comparators))
        elif isinstance(node, ast.Call):
            _collect_call_contexts(node, ctx)
    return ctx


def _extract_literals(tree: ast.AST) -> list[NumericLiteral]:
    """Extract numeric literals, folding a sign into its constant."""
    literals: list[NumericLiteral] = []
    signed_operand_ids: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant):
            if _is_number(node.value) and id(node) not in signed_operand_ids:
                literals.append(NumericLiteral(node, node.value))
        elif (
            isinstance(node, ast.UnaryOp)
            and isinstance(node.op, (ast.USub, ast.UAdd))
            and isinstance(node.operand, ast.Constant)
            and _is_number(node.operand.value)
        ):
            signed_operand_ids.add(id(node.operand))
            value = node.operand.value
            literals.append(
                NumericLiteral(node, -value if isinstance(node.op, ast.USub) else value)
            )
    return literals


def _dynamic_call_finding(node: ast.Call) -> Finding | None:
    """Return a DYN finding for a getattr-family builtin call, if any."""
    if not isinstance(node.func, ast.Name) or len(node.args) < MIN_DYN_ARGS:
        return None
    name = node.func.id
    if name not in DYN_BUILTINS:
        return None
    attr = node.args[1]
    if not (isinstance(attr, ast.Constant) and isinstance(attr.value, str)):
        return _make_finding(
            node,
            Rule.DYN001,
            name,
            f"{name} with a dynamic attribute name; "
            "use the attribute directly or a typed mapping",
        )
    if name == "getattr" and len(node.args) == GETATTR_DEFAULT_ARGS:
        return _make_finding(
            node,
            Rule.DYN002,
            name,
            "getattr with a default hides a missing field; access the attribute directly",
        )
    if name == "hasattr" and len(node.args) == HASATTR_ARGS:
        return _make_finding(
            node, Rule.DYN002, name, "hasattr on a known field; check the type instead"
        )
    return None


def _dynamic_lookup_finding(node: ast.Subscript) -> Finding | None:
    """Return a DYN002 finding for a dynamic vars()/__dict__ subscript."""
    if isinstance(node.slice, ast.Constant):
        return None
    target = node.value
    if isinstance(target, ast.Call) and isinstance(target.func, ast.Name):
        what = target.func.id if target.func.id in DYN_DICT_FUNCS else None
    elif isinstance(target, ast.Attribute) and target.attr == DICT_ATTR:
        what = DICT_ATTR
    else:
        what = None
    if what is None:
        return None
    return _make_finding(
        node,
        Rule.DYN002,
        what,
        f"dynamic lookup through {what}; use the attribute directly",
    )


def _collect_dynamic_findings(tree: ast.AST) -> list[Finding]:
    """Collect DYN001 and DYN002 findings, skipping __getattr__-family methods."""
    findings: list[Finding] = []
    stack: list[ast.AST] = [tree]
    while stack:
        node = stack.pop()
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and (
            node.name in DYN_SKIP_FUNCS
        ):
            continue
        finding = None
        if isinstance(node, ast.Call):
            finding = _dynamic_call_finding(node)
        elif isinstance(node, ast.Subscript):
            finding = _dynamic_lookup_finding(node)
        if finding is not None:
            findings.append(finding)
        stack.extend(ast.iter_child_nodes(node))
    return findings


def _ignored_rules_by_line(source: str) -> dict[int, set[str]]:
    """Map 1-based line numbers to rules named in ignore directives."""
    ignored: dict[int, set[str]] = defaultdict(set)
    try:
        for tok in tokenize.generate_tokens(io.StringIO(source).readline):
            if tok.type == tokenize.COMMENT:
                for match in IGNORE_RE.finditer(tok.string):
                    ignored[tok.start[0]].update(
                        part.strip() for part in match.group(1).split(",")
                    )
    except (tokenize.TokenError, IndentationError):
        return {}
    return ignored


def _normalized_mag003_key(value: int | float) -> str:
    """Return normalized key for MAG003 so 42 and 42.0 share one key."""
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value)


def _repeat_finding(group: list[NumericLiteral]) -> Finding:
    """Build the MAG003 finding for a group of repeated literals."""
    group.sort(key=lambda item: (item.node.lineno, item.node.col_offset))
    key = _normalized_mag003_key(group[0].value)
    lines_str = ", ".join(str(item.node.lineno) for item in group)
    return _make_finding(
        group[0].node,
        Rule.MAG003,
        key,
        f"magic number {key} repeated {len(group)} times "
        f"(lines {lines_str}); name it as a constant",
    )


def analyze(source: str) -> list[Finding]:
    """Analyze Python source code for magic numbers and dynamic attribute access."""
    source = source.lstrip("﻿")
    try:
        tree = ast.parse(source)
    except (SyntaxError, RecursionError):
        return []

    ctx = _collect_contexts(tree)
    ignored = _ignored_rules_by_line(source)
    findings: list[Finding] = []
    by_value: dict[int | float, list[NumericLiteral]] = defaultdict(list)

    for lit in _extract_literals(tree):
        lit_id = id(lit.node)
        key = str(lit.value)
        if (
            lit.value in QUIET_VALUES
            or lit_id in ctx.exempt_ids
            or (lit_id in ctx.scaled_ids and lit.value in UNIT_FACTORS)
        ):
            continue
        if lit_id in ctx.delay_ids:
            findings.append(
                _make_finding(
                    lit.node,
                    Rule.MAG002,
                    key,
                    f"magic number {key} as delay/timeout; name it as a constant",
                )
            )
        elif lit_id in ctx.compare_ids:
            findings.append(
                _make_finding(
                    lit.node,
                    Rule.MAG001,
                    key,
                    f"magic number {key} in comparison; name it as a constant",
                )
            )
        elif lit_id not in ctx.call_arg_ids and Rule.MAG003 not in ignored.get(
            lit.node.lineno, ()
        ):
            by_value[lit.value].append(lit)

    findings.extend(
        _repeat_finding(group)
        for group in by_value.values()
        if len(group) >= MIN_REPEAT_COUNT
    )
    findings.extend(_collect_dynamic_findings(tree))
    return sorted(
        (f for f in findings if f.rule not in ignored.get(f.line, ())),
        key=lambda f: (f.line, f.column, f.rule.value),
    )


def is_test_file(path: Path) -> bool:
    """Return True if path is a pytest/test file or inside a test directory."""
    name = path.name
    if (
        name.startswith("test_")
        or name.endswith("_test.py")
        or name.endswith("-test.py")
        or name == "conftest.py"
    ):
        return True
    return any(part in TEST_DIR_NAMES for part in path.parts[:-1])


def new_findings(before: str, after: str) -> list[Finding]:
    """Return findings in after whose (rule, key) count exceeds before."""
    before_counts = Counter((f.rule, f.key) for f in analyze(before))
    after_findings = analyze(after)
    after_counts = Counter((f.rule, f.key) for f in after_findings)
    return [
        f
        for f in after_findings
        if after_counts[(f.rule, f.key)] > before_counts[(f.rule, f.key)]
    ]


def _git_bytes(cwd: Path, *args: str) -> bytes | None:
    """Run git in cwd and return stdout bytes, or None on failure."""
    try:
        res = subprocess.run(
            ["git", "-C", str(cwd), *args], capture_output=True, check=False
        )
    except OSError:
        return None
    return res.stdout if res.returncode == 0 else None


def _git_line(cwd: Path, *args: str) -> str | None:
    """Run git in cwd and return its single-line UTF-8 output, or None."""
    raw = _git_bytes(cwd, *args)
    return None if raw is None else raw.decode("utf-8", errors="replace").rstrip("\n")


def _git_paths(raw: bytes) -> list[str]:
    """Split NUL-separated git path output into non-empty strings."""
    return [t.decode("utf-8", errors="surrogateescape") for t in raw.split(b"\0") if t]


def _decode_python_bytes(raw: bytes) -> str | None:
    """Decode Python source bytes honoring PEP 263 cookies and BOM."""
    try:
        return importlib.util.decode_source(raw)
    except (LookupError, UnicodeDecodeError, SyntaxError):
        return None


def _git_source(repo_root: Path, spec: str) -> str:
    """Return decoded Python source of a git object, or empty string."""
    raw = _git_bytes(repo_root, "show", spec)
    return "" if raw is None else _decode_python_bytes(raw) or ""


def _format_finding(path_str: str, finding: Finding) -> str:
    """Format a single finding as path:line:col: RULE message."""
    return f"{path_str}:{finding.line}:{finding.column}: {finding.rule.value} {finding.message}"


def _run_check_files(files: list[str]) -> int:
    """Check explicit .py files without a baseline."""
    exit_code = 0
    for raw in files:
        path = Path(raw)
        if path.suffix != ".py" or not path.is_file() or is_test_file(path):
            continue
        source = _decode_python_bytes(path.read_bytes())
        if source is None:
            continue
        for finding in analyze(source):
            print(_format_finding(raw, finding))
            exit_code = 1
    return exit_code


def _baselines_from_diff(tokens: list[str]) -> dict[str, str | None]:
    """Map changed .py paths to their baseline path from a name-status diff."""
    baseline_by_path: dict[str, str | None] = {}
    idx = 0
    while idx < len(tokens):
        status = tokens[idx]
        idx += 1
        if status.startswith("R") and idx + 1 < len(tokens):
            old_rel, new_rel = tokens[idx], tokens[idx + 1]
            idx += 2
            if new_rel.endswith(".py"):
                keep_old = old_rel.endswith(".py") and not is_test_file(Path(old_rel))
                baseline_by_path[new_rel] = old_rel if keep_old else None
        elif idx < len(tokens):
            rel = tokens[idx]
            idx += 1
            if rel.endswith(".py"):
                baseline_by_path[rel] = rel
    return baseline_by_path


def _run_check_changes(base: str) -> int:
    """Check changed and untracked .py files against merge-base with base."""
    repo_root_str = _git_line(Path.cwd(), "rev-parse", "--show-toplevel")
    if repo_root_str is None:
        print("slop-extra: not inside a git repository", file=sys.stderr)
        return EXIT_ERROR
    repo_root = Path(repo_root_str)
    merge_base = _git_line(repo_root, "merge-base", base, "HEAD")
    if merge_base is None:
        print(f"slop-extra: cannot resolve merge-base for {base}", file=sys.stderr)
        return EXIT_ERROR
    diff_raw = _git_bytes(
        repo_root,
        "diff",
        "-z",
        "--name-status",
        "-M",
        "--diff-filter=ACMRT",
        merge_base,
    )
    if diff_raw is None:
        print("slop-extra: git diff failed", file=sys.stderr)
        return EXIT_ERROR
    untracked_raw = _git_bytes(
        repo_root, "ls-files", "-z", "--others", "--exclude-standard"
    )
    if untracked_raw is None:
        print("slop-extra: git ls-files failed", file=sys.stderr)
        return EXIT_ERROR

    baseline_by_path = _baselines_from_diff(_git_paths(diff_raw))
    for rel in _git_paths(untracked_raw):
        if rel.endswith(".py"):
            baseline_by_path.setdefault(rel, None)

    exit_code = 0
    for rel in sorted(baseline_by_path):
        full = repo_root / rel
        if not full.is_file() or is_test_file(Path(rel)):
            continue
        after = _decode_python_bytes(full.read_bytes())
        if after is None:
            continue
        base_rel = baseline_by_path[rel]
        before = (
            ""
            if base_rel is None
            else _git_source(repo_root, f"{merge_base}:{base_rel}")
        )
        for finding in new_findings(before, after):
            print(_format_finding(rel, finding))
            exit_code = 1
    return exit_code


def _hook_file_path(raw: str) -> str | None:
    """Return tool_input.file_path from a PostToolUse JSON payload."""
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        return None
    tool_input = data.get("tool_input") if isinstance(data, dict) else None
    if not isinstance(tool_input, dict):
        return None
    file_path = tool_input.get("file_path")
    return file_path if isinstance(file_path, str) else None


def _run_hook() -> int:
    """Run PostToolUse hook reading JSON from stdin."""
    file_path = _hook_file_path(sys.stdin.read())
    if not file_path:
        return 0
    path = Path(file_path)
    if path.suffix != ".py" or not path.is_file():
        return 0

    before = ""
    check_path = path
    repo_root_str = _git_line(path.parent, "rev-parse", "--show-toplevel")
    if repo_root_str is not None:
        repo_root = Path(repo_root_str)
        try:
            check_path = path.resolve().relative_to(repo_root.resolve())
            before = _git_source(repo_root, f"HEAD:{check_path.as_posix()}")
        except ValueError:
            before = ""
    if is_test_file(check_path):
        return 0

    after = _decode_python_bytes(path.read_bytes())
    if after is None:
        return 0

    findings = new_findings(before, after)
    if not findings:
        return 0
    display_path = str(check_path)
    print(
        f"slop-extra: new findings in {display_path}; fix them or add "
        "'# slop-extra: ignore[RULE] -- reason' when truly justified",
        file=sys.stderr,
    )
    for finding in findings:
        print(_format_finding(display_path, finding), file=sys.stderr)
    return EXIT_ERROR


def main(argv: list[str] | None = None) -> int:
    """CLI entry point for slop_extra."""
    parser = argparse.ArgumentParser(prog="slop_extra")
    sub = parser.add_subparsers(dest="command", required=True)

    check_p = sub.add_parser("check", help="Check Python files for slop.")
    check_p.add_argument("files", nargs="*", help="Python files to check.")
    check_p.add_argument("--changes", action="store_true", help="Check git changes.")
    check_p.add_argument(
        "--base", default="origin/main", help="Base ref for --changes."
    )

    sub.add_parser("hook", help="Run as Claude Code PostToolUse hook.")

    args = parser.parse_args(argv)
    if args.command == "hook":
        return _run_hook()
    if args.changes:
        return _run_check_changes(args.base)
    return _run_check_files(args.files)


if __name__ == "__main__":
    raise SystemExit(main())
