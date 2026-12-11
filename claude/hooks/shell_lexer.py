import re  # noqa: INP001
import shlex
from abc import ABC, abstractmethod

PUNCTUATION = set("();|&")
MULTI_CHAR = {"&&", "||", ";;", "|&"}
NEWLINE_MARK = ""
WORD_END = set(" \t\n;|&()<>")
REDIRECT_OP = re.compile(r"(\d*)(&>>|&>|>>|>&|<&|>\||<<<|>|<)")
HEREDOC_FD = re.compile(r"\d+<<(?!<)")


def matching_paren(text: str, start: int) -> int:
    """Return index of the matching ')' for '(' at start-1, or len(text)."""
    depth, j, n = 1, start, len(text)
    while j < n:
        c = text[j]
        if c == "\\":
            j += 2
            continue
        if c == "'":
            k = text.find("'", j + 1)
            j = n if k < 0 else k + 1
            continue
        if c == "(":
            depth += 1
        elif c == ")":
            depth -= 1
            if not depth:
                return j
        j += 1
    return n


def substitutions_in(text: str) -> list[str]:
    """Return $(...) and `...` bodies in text whose quotes are literal."""
    found, i, n = [], 0, len(text)
    while i < n:
        c = text[i]
        if c == "\\":
            i += 2
        elif text.startswith("$(", i):
            j = matching_paren(text, i + 2)
            found.append(text[i + 2 : j])
            i = j + 1
        elif c == "`":
            j = i + 1
            while j < n and text[j] != "`":
                j += 2 if text[j] == "\\" else 1
            found.append(text[i + 1 : j].replace("\\`", "`"))
            i = j + 1
        else:
            i += 1
    return found


def tokenize(line: str) -> list[str]:
    """Split a shell line into tokens, separating punctuation operators."""
    try:
        lexer = shlex.shlex(line, posix=True, punctuation_chars="();|&")
        lexer.whitespace_split = True
        lexer.commenters = ""
        tokens = list(lexer)
    except ValueError:
        tokens = [
            t
            for t in re.split(r"([ \t]+|&&|\|\||[;|()&])", line)
            if t and not t.isspace()
        ]
    split: list[str] = []
    for tok in tokens:
        if len(tok) > 1 and tok not in MULTI_CHAR and set(tok) <= PUNCTUATION:
            split.extend(tok)
        else:
            split.append(tok)
    return split


def basename(tok: str) -> str:
    """Return the final path component of a command token."""
    return tok.rsplit("/", 1)[-1]


def toggled(events: list[str], on: set[str], off: set[str]) -> bool:
    """Return whether the last matching event in events is in on."""
    state = False
    for ev in events:
        if ev in on:
            state = True
        elif ev in off:
            state = False
    return state


class Scanner(ABC):
    """Base bash scanner splitting outer text from substitution bodies."""

    def __init__(self, text: str) -> None:
        """Initialise the cursor and the output buffers for text."""
        self.t = text
        self.n = len(text)
        self.i = 0
        self.out: list[str] = []
        self.inner: list[str] = []
        self.heredocs: list[tuple[str | bool | int, ...]] = []

    @abstractmethod
    def backtick(self) -> None:
        """Scan a backtick substitution at the cursor."""

    @abstractmethod
    def paren_subst(self, start: int) -> None:
        """Scan a parenthesised substitution whose body begins at start."""

    @abstractmethod
    def redirect(self) -> bool:
        """Consume a redirect at the cursor; return whether one matched."""

    @abstractmethod
    def heredoc_operator(self) -> None:
        """Register the heredoc operator at the cursor."""

    @abstractmethod
    def consume_heredocs(self) -> None:
        """Consume the bodies of the pending heredocs."""

    def at_word_start(self) -> bool:
        """Return whether the cursor is at the start of a shell word."""
        return self.i == 0 or self.t[self.i - 1] in WORD_END

    def run(self) -> "Scanner":  # noqa: C901, PLR0912
        """Scan the command text and return self."""
        t = self.t
        while self.i < self.n:
            c = t[self.i]
            if c == "\\":
                self.out.append(t[self.i : self.i + 2])
                self.i += 2
            elif c == "'":
                j = t.find("'", self.i + 1)
                j = self.n if j < 0 else j
                self.out.append(t[self.i : j + 1].replace("\n", NEWLINE_MARK))
                self.i = j + 1
            elif c == '"':
                self.double_quoted()
            elif c == "`":
                self.backtick()
            elif t.startswith("$(", self.i) or (
                c in "<>" and t.startswith("(", self.i + 1)
            ):
                self.paren_subst(self.i + 2)
            elif t.startswith("<<", self.i) and not t.startswith("<<<", self.i):
                self.heredoc_operator()
            elif (
                c.isdigit()
                and self.at_word_start()
                and (fd := HEREDOC_FD.match(t, self.i))
            ):
                self.i = fd.end() - 2
                self.heredoc_operator()
            elif (
                c in "<>&" or (c.isdigit() and self.at_word_start())
            ) and self.redirect():
                pass
            elif c == "#" and self.at_word_start():
                j = t.find("\n", self.i)
                self.i = self.n if j < 0 else j
            elif c == "\n":
                self.out.append("\n")
                self.i += 1
                if self.heredocs:
                    self.consume_heredocs()
            else:
                self.out.append(c)
                self.i += 1
        return self

    def double_quoted(self) -> None:
        """Scan a double-quoted string, preserving substitutions."""
        t = self.t
        self.out.append('"')
        self.i += 1
        while self.i < self.n:
            c = t[self.i]
            if c == "\\":
                self.out.append(t[self.i : self.i + 2])
                self.i += 2
            elif c == '"':
                self.out.append('"')
                self.i += 1
                return
            elif c == "`":
                self.backtick()
            elif t.startswith("$(", self.i):
                self.paren_subst(self.i + 2)
            else:
                self.out.append(NEWLINE_MARK if c == "\n" else c)
                self.i += 1

    def read_word(self) -> str:
        """Read a single shell word starting at the current cursor."""
        t = self.t
        start = self.i
        while self.i < self.n and t[self.i] not in WORD_END:
            c = t[self.i]
            if c == "\\":
                self.i += 2
            elif c in "'\"`":
                k = t.find(c, self.i + 1)
                self.i = self.n if k < 0 else k + 1
            elif t.startswith("$(", self.i):
                self.i = matching_paren(t, self.i + 2) + 1
            else:
                self.i += 1
        return t[start : self.i]

    def parse_heredoc_header(self) -> tuple[str, bool, bool]:
        """Parse <<[-]DELIMITER and return (delimiter, literal, strip_tabs)."""
        t = self.t
        self.i += 2
        strip_tabs = self.i < self.n and t[self.i] == "-"
        if strip_tabs:
            self.i += 1
        while self.i < self.n and t[self.i] in " \t":
            self.i += 1
        raw = self.read_word()
        literal = any(ch in raw for ch in "'\"\\")
        delimiter = raw.strip("'\"").replace("\\", "")
        return delimiter, literal, strip_tabs
