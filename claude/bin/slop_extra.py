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
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

QUIET_VALUES = frozenset({-1, 0, 1})
UNIT_FACTORS = frozenset({24, 60, 100, 1000, 1024, 3600, 86400, 1_000_000, 1_000_000_000})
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
class HookToolInput:
    """Typed subset of Claude Code PostToolUse tool_input."""

    file_path: str | None = None


@dataclass(frozen=True, slots=True)
class HookPayload:
    """Typed subset of Claude Code PostToolUse stdin payload."""

    tool_input: HookToolInput


@dataclass(frozen=True, slots=True)
class AstContexts:
    """AST node id sets for exemption and rule matching."""

    exempt_ids: set[int]
    call_arg_ids: set[int]
    scaled_ids: set[int]
    compare_ids: set[int]
    delay_ids: set[int]


def _make_finding(
    node: ast.expr | ast.stmt, rule: Rule, key: str, message: str
) -> Finding:
    """Create a Finding from an AST node's source position."""
    return Finding(
        line=node.lineno,
        column=node.col_offset + 1,
        rule=rule,
        key=key,
        message=message,
    )


@dataclass(frozen=True, slots=True)
class NumericLiteral:
    """Extracted numeric literal with its AST node id and value."""

    node_id: int
    line: int
    column: int
    value: int | float
    key: str


def _numeric_value(node: ast.AST) -> tuple[int | float, int | None] | None:
    """Return (value, skipped_child_id) if node is a numeric literal."""
    if isinstance(node, ast.Constant):
        if isinstance(node.value, (int, float)) and not isinstance(node.value, bool):
            return node.value, None
        return None
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.USub, ast.UAdd)):
        if isinstance(node.operand, ast.Constant):
            val = node.operand.value
            if isinstance(val, (int, float)) and not isinstance(val, bool):
                return (-val if isinstance(node.op, ast.USub) else val), id(node.operand)
    return None


def _collect_subtree_ids(root: ast.AST, target: set[int]) -> None:
    """Add id() of root and all its descendants to target."""
    for child in ast.walk(root):
        target.add(id(child))


def _is_upper_assign(node: ast.Assign | ast.AnnAssign) -> bool:
    """Return True when all assignment targets are UPPER_CASE names."""
    targets = node.targets if isinstance(node, ast.Assign) else [node.target]
    return bool(targets) and all(
        isinstance(t, ast.Name) and bool(UPPER_NAME_RE.match(t.id)) for t in targets
    )


def _is_enum_class(node: ast.ClassDef) -> bool:
    """Return True when class inherits from an Enum base."""
    for base in node.bases:
        name = base.id if isinstance(base, ast.Name) else (
            base.attr if isinstance(base, ast.Attribute) else None
        )
        if name in ENUM_BASES:
            return True
    return False


def _callee_name(node: ast.expr) -> str | None:
    """Return simple name of a call target."""
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return node.attr
    return None


def _is_str_constant(node: ast.AST) -> bool:
    """Return True if node is a string literal Constant."""
    return isinstance(node, ast.Constant) and isinstance(node.value, str)


def _collect_contexts(tree: ast.AST) -> AstContexts:
    """Collect structural-exempt, call-arg, scaled, compare, and delay id sets."""
    exempt_ids: set[int] = set()
    call_arg_ids: set[int] = set()
    scaled_ids: set[int] = set()
    compare_ids: set[int] = set()
    delay_ids: set[int] = set()

    for node in ast.walk(tree):
        if isinstance(node, ast.Subscript):
            _collect_subtree_ids(node.slice, exempt_ids)
        elif isinstance(node, ast.BinOp) and isinstance(node.op, BIT_OPS):
            _collect_subtree_ids(node.left, exempt_ids)
            _collect_subtree_ids(node.right, exempt_ids)
        elif isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Invert):
            _collect_subtree_ids(node.operand, exempt_ids)
        elif isinstance(node, ast.AugAssign) and isinstance(node.op, BIT_OPS):
            _collect_subtree_ids(node.value, exempt_ids)
        elif isinstance(node, ast.BinOp) and isinstance(node.op, SCALE_OPS):
            scaled_ids.add(id(node.left))
            scaled_ids.add(id(node.right))
        elif isinstance(node, ast.AugAssign) and isinstance(node.op, SCALE_OPS):
            scaled_ids.add(id(node.value))
        elif isinstance(node, (ast.Assign, ast.AnnAssign)):
            if isinstance(node, ast.AnnAssign) and node.annotation is not None:
                _collect_subtree_ids(node.annotation, exempt_ids)
            if node.value is not None and _is_upper_assign(node):
                _collect_subtree_ids(node.value, exempt_ids)
        elif isinstance(node, ast.ClassDef) and _is_enum_class(node):
            for stmt in node.body:
                _collect_subtree_ids(stmt, exempt_ids)
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)):
            for default in node.args.defaults:
                _collect_subtree_ids(default, exempt_ids)
            for kw_default in node.args.kw_defaults:
                if kw_default is not None:
                    _collect_subtree_ids(kw_default, exempt_ids)
            if not isinstance(node, ast.Lambda):
                for arg in (
                    *node.args.posonlyargs,
                    *node.args.args,
                    *node.args.kwonlyargs,
                    node.args.vararg,
                    node.args.kwarg,
                ):
                    if arg is not None and arg.annotation is not None:
                        _collect_subtree_ids(arg.annotation, exempt_ids)
                if node.returns is not None:
                    _collect_subtree_ids(node.returns, exempt_ids)
        elif isinstance(node, ast.Compare):
            compare_ids.add(id(node.left))
            for comp in node.comparators:
                compare_ids.add(id(comp))
        elif isinstance(node, ast.Call):
            callee = _callee_name(node.func)
            is_sleep = callee is not None and callee.endswith(SLEEP_SUFFIX)
            for arg in node.args:
                _collect_subtree_ids(arg, call_arg_ids)
                if is_sleep:
                    _collect_subtree_ids(arg, delay_ids)
            for kw in node.keywords:
                _collect_subtree_ids(kw.value, call_arg_ids)
                if is_sleep or (kw.arg is not None and DELAY_KW_RE.search(kw.arg)):
                    _collect_subtree_ids(kw.value, delay_ids)

    return AstContexts(
        exempt_ids=exempt_ids,
        call_arg_ids=call_arg_ids,
        scaled_ids=scaled_ids,
        compare_ids=compare_ids,
        delay_ids=delay_ids,
    )


def _extract_literals(tree: ast.AST) -> list[NumericLiteral]:
    """Extract all numeric literals from AST without double-counting USub."""
    literals: list[NumericLiteral] = []
    skip_ids: set[int] = set()
    for node in ast.walk(tree):
        if id(node) in skip_ids:
            continue
        parsed = _numeric_value(node)
        if parsed is None:
            continue
        val, child_id = parsed
        if child_id is not None:
            skip_ids.add(child_id)
        if isinstance(node, (ast.Constant, ast.UnaryOp)):
            literals.append(
                NumericLiteral(
                    node_id=id(node),
                    line=node.lineno,
                    column=node.col_offset + 1,
                    value=val,
                    key=str(val),
                )
            )
    return literals


def _dynamic_lookup_target(node: ast.Subscript) -> str | None:
    """Return lookup target name if subscript is dynamic vars/globals/locals/__dict__."""
    if isinstance(node.slice, ast.Constant):
        return None
    if isinstance(node.value, ast.Call) and isinstance(node.value.func, ast.Name):
        if node.value.func.id in DYN_DICT_FUNCS:
            return node.value.func.id
    if isinstance(node.value, ast.Attribute) and node.value.attr == DICT_ATTR:
        return DICT_ATTR
    return None


def _collect_dynamic_findings(tree: ast.AST) -> list[Finding]:
    """Collect DYN001 and DYN002 findings, skipping __getattr__-family methods."""
    findings: list[Finding] = []
    stack: list[tuple[ast.AST, bool]] = [(tree, False)]

    while stack:
        node, in_skip_fn = stack.pop()
        next_skip = in_skip_fn
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if node.name in DYN_SKIP_FUNCS:
                next_skip = True
        if not next_skip:
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
                name = node.func.id
                if name in DYN_BUILTINS and len(node.args) >= MIN_DYN_ARGS:
                    if not _is_str_constant(node.args[1]):
                        findings.append(
                            _make_finding(
                                node,
                                Rule.DYN001,
                                name,
                                f"{name} with a dynamic attribute name; "
                                "use the attribute directly or a typed mapping",
                            )
                        )
                    elif name == "getattr" and len(node.args) == GETATTR_DEFAULT_ARGS:
                        findings.append(
                            _make_finding(
                                node,
                                Rule.DYN002,
                                name,
                                "getattr with a default hides a missing field; "
                                "access the attribute directly",
                            )
                        )
                    elif name == "hasattr" and len(node.args) == HASATTR_ARGS:
                        findings.append(
                            _make_finding(
                                node,
                                Rule.DYN002,
                                name,
                                "hasattr on a known field; check the type instead",
                            )
                        )
            elif isinstance(node, ast.Subscript):
                what = _dynamic_lookup_target(node)
                if what is not None:
                    findings.append(
                        _make_finding(
                            node,
                            Rule.DYN002,
                            what,
                            f"dynamic lookup through {what}; use the attribute directly",
                        )
                    )
        for child in ast.iter_child_nodes(node):
            stack.append((child, next_skip))

    return findings


def _comment_tokens_by_line(source: str) -> dict[int, list[str]]:
    """Collect comment token strings keyed by 1-based line number."""
    comments: dict[int, list[str]] = defaultdict(list)
    try:
        for tok in tokenize.generate_tokens(io.StringIO(source).readline):
            if tok.type == tokenize.COMMENT:
                comments[tok.start[0]].append(tok.string)
    except (tokenize.TokenError, IndentationError):
        return {}
    return comments


def _line_has_ignore(line: int, rule: Rule, comments: dict[int, list[str]]) -> bool:
    """Return True if a comment on line has an ignore directive for rule."""
    for comment in comments.get(line, ()):
        for match in IGNORE_RE.finditer(comment):
            rules = {part.strip() for part in match.group(1).split(",")}
            if rule.value in rules:
                return True
    return False


def _is_suppressed(finding: Finding, comments: dict[int, list[str]]) -> bool:
    """Return True if a comment on the finding's line has a matching ignore directive."""
    return _line_has_ignore(finding.line, finding.rule, comments)


def _normalized_mag003_key(value: int | float) -> str:
    """Return normalized key for MAG003 so 42 and 42.0 share one key."""
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value)


def analyze(source: str) -> list[Finding]:
    """Analyze Python source code for magic numbers and dynamic attribute access."""
    source = source.lstrip("\ufeff")
    try:
        tree = ast.parse(source)
    except (SyntaxError, RecursionError):
        return []

    ctx = _collect_contexts(tree)
    literals = _extract_literals(tree)
    findings: list[Finding] = []
    reported_lit_ids: set[int] = set()

    for lit in literals:
        if lit.value in QUIET_VALUES:
            continue
        if lit.node_id in ctx.scaled_ids and lit.value in UNIT_FACTORS:
            continue
        if lit.node_id in ctx.exempt_ids:
            continue
        if lit.node_id in ctx.delay_ids:
            findings.append(
                Finding(
                    line=lit.line,
                    column=lit.column,
                    rule=Rule.MAG002,
                    key=lit.key,
                    message=f"magic number {lit.key} as delay/timeout; name it as a constant",
                )
            )
            reported_lit_ids.add(lit.node_id)
            continue
        if lit.node_id in ctx.compare_ids:
            findings.append(
                Finding(
                    line=lit.line,
                    column=lit.column,
                    rule=Rule.MAG001,
                    key=lit.key,
                    message=f"magic number {lit.key} in comparison; name it as a constant",
                )
            )
            reported_lit_ids.add(lit.node_id)

    comments = _comment_tokens_by_line(source)
    by_value: dict[int | float, list[NumericLiteral]] = defaultdict(list)
    for lit in literals:
        if lit.value in QUIET_VALUES:
            continue
        if lit.node_id in ctx.scaled_ids and lit.value in UNIT_FACTORS:
            continue
        if (
            lit.node_id in ctx.exempt_ids
            or lit.node_id in ctx.call_arg_ids
            or lit.node_id in reported_lit_ids
            or _line_has_ignore(lit.line, Rule.MAG003, comments)
        ):
            continue
        by_value[lit.value].append(lit)

    for group in by_value.values():
        if len(group) >= MIN_REPEAT_COUNT:
            group.sort(key=lambda item: (item.line, item.column))
            first = group[0]
            key = _normalized_mag003_key(first.value)
            lines_str = ", ".join(str(item.line) for item in group)
            findings.append(
                Finding(
                    line=first.line,
                    column=first.column,
                    rule=Rule.MAG003,
                    key=key,
                    message=(
                        f"magic number {key} repeated {len(group)} times "
                        f"(lines {lines_str}); name it as a constant"
                    ),
                )
            )

    findings.extend(_collect_dynamic_findings(tree))
    filtered = [f for f in findings if not _is_suppressed(f, comments)]
    filtered.sort(key=lambda f: (f.line, f.column, f.rule.value))
    return filtered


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
    result = [
        f
        for f in after_findings
        if after_counts[(f.rule, f.key)] > before_counts[(f.rule, f.key)]
    ]
    result.sort(key=lambda f: (f.line, f.column))
    return result


def _git_bytes(cwd: Path, *args: str) -> bytes | None:
    """Run git in cwd and return stdout bytes, or None on failure."""
    try:
        res = subprocess.run(
            ["git", "-C", str(cwd), *args],
            capture_output=True,
            check=False,
        )
    except OSError:
        return None
    if res.returncode != 0:
        return None
    return res.stdout


def _git_output(cwd: Path, *args: str) -> str | None:
    """Run git in cwd and return UTF-8 stdout, or None on failure."""
    raw = _git_bytes(cwd, *args)
    if raw is None:
        return None
    return raw.decode("utf-8", errors="replace")


def _decode_python_bytes(raw: bytes) -> str | None:
    """Decode Python source bytes honoring PEP 263 cookies and BOM."""
    try:
        return importlib.util.decode_source(raw)
    except (LookupError, UnicodeDecodeError, SyntaxError):
        return None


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


def _run_check_changes(base: str) -> int:
    """Check changed and untracked .py files against merge-base with base."""
    top_raw = _git_output(Path.cwd(), "rev-parse", "--show-toplevel")
    if top_raw is None:
        print("slop-extra: not inside a git repository", file=sys.stderr)
        return EXIT_ERROR
    repo_root = Path(top_raw.rstrip("\n"))
    merge_base_raw = _git_output(repo_root, "merge-base", base, "HEAD")
    if merge_base_raw is None:
        print(f"slop-extra: cannot resolve merge-base for {base}", file=sys.stderr)
        return EXIT_ERROR
    merge_base = merge_base_raw.rstrip("\n")

    diff_raw = _git_bytes(
        repo_root, "diff", "-z", "--name-status", "-M", "--diff-filter=ACMRT", merge_base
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

    baseline_by_path: dict[str, str | None] = {}
    tokens = [t.decode("utf-8", errors="surrogateescape") for t in diff_raw.split(b"\0") if t]
    idx = 0
    while idx < len(tokens):
        status = tokens[idx]
        idx += 1
        if status.startswith("R") and idx + 1 < len(tokens):
            old_rel, new_rel = tokens[idx], tokens[idx + 1]
            idx += 2
            if new_rel.endswith(".py"):
                baseline_by_path[new_rel] = (
                    old_rel
                    if old_rel.endswith(".py") and not is_test_file(Path(old_rel))
                    else None
                )
        elif idx < len(tokens):
            rel = tokens[idx]
            idx += 1
            if rel.endswith(".py"):
                baseline_by_path[rel] = rel

    for raw_rel in untracked_raw.split(b"\0"):
        if raw_rel:
            rel = raw_rel.decode("utf-8", errors="surrogateescape")
            if rel.endswith(".py") and rel not in baseline_by_path:
                baseline_by_path[rel] = None

    exit_code = 0
    for rel in sorted(baseline_by_path):
        full = repo_root / rel
        if not full.is_file() or is_test_file(Path(rel)):
            continue
        after = _decode_python_bytes(full.read_bytes())
        if after is None:
            continue
        base_rel = baseline_by_path[rel]
        before_bytes = (
            _git_bytes(repo_root, "show", f"{merge_base}:{base_rel}")
            if base_rel is not None
            else None
        )
        before = (
            (_decode_python_bytes(before_bytes) or "")
            if before_bytes is not None
            else ""
        )
        for finding in new_findings(before, after):
            print(_format_finding(rel, finding))
            exit_code = 1
    return exit_code


def _parse_hook_payload(raw: str) -> HookPayload | None:
    """Parse PostToolUse JSON payload into HookPayload, or return None."""
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        return None
    if not isinstance(data, dict):
        return None
    tool_input = data.get("tool_input")
    if not isinstance(tool_input, dict):
        return None
    file_path = tool_input.get("file_path")
    if file_path is not None and not isinstance(file_path, str):
        return None
    return HookPayload(tool_input=HookToolInput(file_path=file_path))


def _run_hook() -> int:
    """Run PostToolUse hook reading JSON from stdin."""
    payload = _parse_hook_payload(sys.stdin.read())
    if payload is None or not payload.tool_input.file_path:
        return 0
    path = Path(payload.tool_input.file_path)
    if path.suffix != ".py" or not path.is_file():
        return 0

    top_raw = _git_output(path.parent, "rev-parse", "--show-toplevel")
    before = ""
    display_path = str(path)
    check_path = path
    if top_raw is not None:
        repo_root = Path(top_raw.rstrip("\n"))
        try:
            rel = path.resolve().relative_to(repo_root.resolve())
            display_path = str(rel)
            check_path = rel
            before_bytes = _git_bytes(repo_root, "show", f"HEAD:{rel.as_posix()}")
            before = (
                (_decode_python_bytes(before_bytes) or "")
                if before_bytes is not None
                else ""
            )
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
    check_p.add_argument("--base", default="origin/main", help="Base ref for --changes.")

    sub.add_parser("hook", help="Run as Claude Code PostToolUse hook.")

    args = parser.parse_args(argv)
    if args.command == "hook":
        return _run_hook()
    if args.changes:
        return _run_check_changes(args.base)
    return _run_check_files(args.files)


if __name__ == "__main__":
    raise SystemExit(main())
