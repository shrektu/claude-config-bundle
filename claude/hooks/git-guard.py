#!/usr/bin/env python3
"""PreToolUse(Bash) hook: denies git commands that discard or overwrite work."""

import json
import re
import sys

import shell_lexer

OPERATORS = {";", ";;", "&&", "||", "|", "|&", "&", "(", ")", "{", "}"}
KEYWORDS = {
    "if",
    "then",
    "elif",
    "else",
    "fi",
    "while",
    "until",
    "do",
    "done",
    "case",
    "esac",
    "!",
    "function",
}
ENV_ASSIGNMENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")
WRAPPERS = {
    "env",
    "command",
    "builtin",
    "exec",
    "sudo",
    "doas",
    "nice",
    "ionice",
    "time",
    "nohup",
    "xargs",
    "timeout",
    "stdbuf",
    "chronic",
    "unbuffer",
    "watch",
}
SHELLS = {"sh", "bash", "zsh", "dash", "ksh"}
SHELL_OPTS_WITH_ARG = {"-o", "+o", "-O", "+O", "--rcfile", "--init-file"}
GIT_GLOBAL_OPTS_WITH_ARG = {
    "-C",
    "-c",
    "--git-dir",
    "--work-tree",
    "--namespace",
    "--exec-path",
    "--config-env",
}
VALUE_SHORT_OPTS = {
    "checkout": "bB",
    "switch": "cC",
    "restore": "s",
    "clean": "e",
    "push": "o",
    "stash": "m",
}
STASH_READ_ONLY = {"list", "show", "create"}
PLACEHOLDER = "__subst__"
MAX_DEPTH = 12
HINT = " If a revert or cleanup is really needed, STOP and report it to the orchestrator/user instead."


def deny(reason):
    print(
        json.dumps(
            {
                "hookSpecificOutput": {
                    "hookEventName": "PreToolUse",
                    "permissionDecision": "deny",
                    "permissionDecisionReason": f"git-guard: {reason}{HINT}",
                }
            }
        )
    )
    sys.exit(0)


class Scanner(shell_lexer.Scanner):
    """Splits a bash command into its outer text (quotes kept, comments/redirects/heredocs removed,
    substitutions replaced by a placeholder) and the inner commands of every substitution."""

    def backtick(self):
        t = self.t
        j = self.i + 1
        while j < self.n and t[j] != "`":
            j += 2 if t[j] == "\\" else 1
        self.inner.append(t[self.i + 1 : j].replace("\\`", "`"))
        self.out.append(PLACEHOLDER)
        self.i = min(j + 1, self.n)

    def paren_subst(self, start):
        j = shell_lexer.matching_paren(self.t, start)
        self.inner.append(self.t[start:j])
        self.out.append(PLACEHOLDER)
        self.i = min(j + 1, self.n)

    def redirect(self):
        m = shell_lexer.REDIRECT_OP.match(self.t, self.i)
        if not m:
            return False
        self.i = m.end()
        while self.i < self.n and self.t[self.i] in " \t":
            self.i += 1
        target = self.read_word()
        self.inner.extend(Scanner(target).run().inner)
        self.out.append(" ")
        return True

    def heredoc_operator(self):
        delimiter, literal, strip_tabs = self.parse_heredoc_header()
        self.heredocs.append((delimiter, literal, strip_tabs))
        self.out.append(" ")

    def consume_heredocs(self):
        t = self.t
        for delimiter, literal, strip_tabs in self.heredocs:
            body = []
            while self.i < self.n:
                j = t.find("\n", self.i)
                j = self.n if j < 0 else j
                line = t[self.i : j]
                self.i = min(j + 1, self.n)
                if (line.lstrip("\t") if strip_tabs else line) == delimiter:
                    break
                body.append(line)
            if not literal and body:
                self.inner.extend(shell_lexer.substitutions_in("\n".join(body)))
        self.heredocs = []


def segments(tokens):
    current = []
    for tok in tokens:
        if tok in OPERATORS:
            if current:
                yield current
            current = []
        else:
            current.append(tok)
    if current:
        yield current


def git_calls(command, depth=0):
    if depth > MAX_DEPTH:
        return
    scanner = Scanner(command.replace(shell_lexer.NEWLINE_MARK, "\n")).run()
    for line in "".join(scanner.out).replace("\\\n", " ").split("\n"):
        for seg in segments(shell_lexer.tokenize(line)):
            yield from analyze(seg, depth)
    for inner in scanner.inner:
        yield from git_calls(inner, depth + 1)


def analyze(tokens, depth):
    i = 0
    while i < len(tokens) and (
        tokens[i] in KEYWORDS or ENV_ASSIGNMENT.match(tokens[i])
    ):
        i += 1
    if i >= len(tokens):
        return
    prog = shell_lexer.basename(tokens[i])
    if prog in WRAPPERS:
        for k in range(i + 1, len(tokens)):
            if shell_lexer.basename(tokens[k]) in SHELLS | {
                "git",
                "eval",
            } and not tokens[k].startswith("-"):
                yield from analyze(tokens[k:], depth)
                return
        return
    if prog in SHELLS:
        seen_c, k = False, i + 1
        while k < len(tokens):
            tok = tokens[k]
            if tok in SHELL_OPTS_WITH_ARG:
                k += 2
                continue
            if tok == "--":
                k += 1
                if seen_c and k < len(tokens):
                    yield from git_calls(tokens[k], depth + 1)
                return
            if tok[:1] in "-+" and len(tok) > 1:
                if not tok.startswith("--"):
                    seen_c = seen_c or "c" in tok[1:]
                    k += 2 if any(ch in "oO" for ch in tok[1:]) else 1
                else:
                    k += 1
                continue
            if seen_c:
                yield from git_calls(tok, depth + 1)
            return
        return
    if prog == "eval":
        yield from git_calls(" ".join(tokens[i + 1 :]), depth + 1)
        return
    if prog != "git":
        return
    j = i + 1
    while j < len(tokens) and tokens[j].startswith("-"):
        j += 2 if tokens[j] in GIT_GLOBAL_OPTS_WITH_ARG else 1
    if j < len(tokens):
        yield tokens[j], tokens[j + 1 :]


def parse(sub, args):
    events, positional, skip = [], [], False
    value_opts = VALUE_SHORT_OPTS.get(sub, "")
    for idx, arg in enumerate(args):
        if skip:
            skip = False
            continue
        if arg == "--":
            positional.extend(args[idx + 1 :])
            break
        if arg.startswith("--") and len(arg) > 2:
            events.append(arg.split("=", 1)[0])
        elif arg.startswith("-") and len(arg) > 1:
            cluster = arg[1:]
            for pos, ch in enumerate(cluster):
                events.append("-" + ch)
                if ch in value_opts:
                    skip = pos == len(cluster) - 1
                    break
        else:
            positional.append(arg)
    return events, positional


def _verdict_checkout(events: list[str], _positional: list[str]) -> str | None:
    """Deny a checkout unless it creates a new branch."""
    if "-B" in events:
        return "`git checkout -B` resets an existing branch."
    if "-b" in events or "--orphan" in events:
        return None
    return "`git checkout` overwrites working-tree files; use `git switch <branch>` or `git switch -c <new>`."


def _verdict_switch(events: list[str], _positional: list[str]) -> str | None:
    """Deny a switch that resets a branch or discards changes."""
    if "-C" in events or "--force-create" in events:
        return "`git switch -C/--force-create` resets an existing branch; use `-c`."
    if shell_lexer.toggled(
        events,
        {"-f", "--force", "--discard-changes"},
        {"--no-force", "--no-discard-changes"},
    ):
        return "`git switch --force/--discard-changes` throws away local changes."
    return None


def _verdict_restore(events: list[str], _positional: list[str]) -> str | None:
    """Deny a restore that touches the working tree."""
    staged = shell_lexer.toggled(events, {"-S", "--staged"}, {"--no-staged"})
    worktree = shell_lexer.toggled(events, {"-W", "--worktree"}, {"--no-worktree"})
    if staged and not worktree:
        return None
    return "`git restore` overwrites working-tree files."


def _verdict_stash(_events: list[str], positional: list[str]) -> str | None:
    """Deny a stash unless the subcommand only reads stashes."""
    if positional and positional[0] in STASH_READ_ONLY:
        return None
    return "`git stash` removes uncommitted work from the tree."


def _verdict_reset(events: list[str], _positional: list[str]) -> str | None:
    """Deny a reset whose last mode discards uncommitted work."""
    modes = [
        ev
        for ev in events
        if ev in {"--hard", "--merge", "--keep", "--soft", "--mixed"}
    ]
    if modes and modes[-1] in {"--hard", "--merge", "--keep"}:
        return "`git reset --hard/--merge/--keep` destroys uncommitted work."
    return None


def _verdict_clean(events: list[str], _positional: list[str]) -> str | None:
    """Deny a clean unless it is a dry run."""
    if shell_lexer.toggled(events, {"-n", "--dry-run"}, {"--no-dry-run"}):
        return None
    return "`git clean` deletes untracked files."


def _verdict_push(events: list[str], _positional: list[str]) -> str | None:
    """Deny a plain forced push."""
    if shell_lexer.toggled(events, {"-f", "--force"}, {"--no-force"}):
        return "`git push --force` disables every safety check, including `--force-with-lease`; use `--force-with-lease` alone."
    return None


_VERDICT_HANDLERS = {
    "checkout": _verdict_checkout,
    "switch": _verdict_switch,
    "restore": _verdict_restore,
    "stash": _verdict_stash,
    "reset": _verdict_reset,
    "clean": _verdict_clean,
    "push": _verdict_push,
}


def verdict(sub: str, args: list[str]) -> str | None:
    """Return the denial reason for a git subcommand, if any."""
    handler = _VERDICT_HANDLERS.get(sub)
    if handler is None:
        return None
    events, positional = parse(sub, args)
    return handler(events, positional)


def main():
    try:
        payload = json.load(sys.stdin)
        if not isinstance(payload, dict) or payload.get("tool_name") not in (
            None,
            "Bash",
        ):
            return
        tool_input = payload.get("tool_input")
        command = tool_input.get("command") if isinstance(tool_input, dict) else None
        if not isinstance(command, str):
            return
        for sub, args in git_calls(command):
            reason = verdict(sub, args)
            if reason:
                deny(reason)
    except SystemExit:
        raise
    except Exception:
        return


if __name__ == "__main__":
    main()
