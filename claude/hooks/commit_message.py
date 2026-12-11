import re
import shlex
from collections.abc import Iterable

import shell_lexer

FORBIDDEN_TRAILERS = (
    "Signed-off-by",
    "Co-Authored-By",
    "Generated with",
    "Claude-Session",
)
MAX_MESSAGE_WORDS = 7
SENTENCE_BREAK_RE = re.compile(r"[.!?]\s+\S")
NON_IMPERATIVE_SUFFIXES = ("ed", "ing")
MIN_SUFFIX_STEM = 2
THIRD_PERSON_SUFFIXES = ("es", "s")
COMMON_VERBS = frozenset(
    {
        "add",
        "allow",
        "apply",
        "avoid",
        "bump",
        "call",
        "change",
        "check",
        "clean",
        "convert",
        "create",
        "define",
        "delete",
        "disable",
        "drop",
        "enable",
        "ensure",
        "expose",
        "extract",
        "fetch",
        "fix",
        "handle",
        "hide",
        "implement",
        "improve",
        "include",
        "introduce",
        "keep",
        "limit",
        "load",
        "log",
        "make",
        "map",
        "merge",
        "move",
        "parse",
        "pass",
        "prevent",
        "read",
        "refactor",
        "reject",
        "remove",
        "rename",
        "replace",
        "resolve",
        "restore",
        "return",
        "reuse",
        "revert",
        "run",
        "save",
        "send",
        "set",
        "share",
        "show",
        "simplify",
        "skip",
        "sort",
        "split",
        "start",
        "stop",
        "store",
        "support",
        "switch",
        "take",
        "test",
        "track",
        "update",
        "use",
        "validate",
        "write",
    }
)
TRAILER_EVENTS = ("--trailer",)
EMOJI_RE = re.compile("[\u2600-\u27bf\U0001f300-\U0001faff]")
NON_BMP_MIN = 0x10000
SIGNOFF_EVENTS = {"-s", "--signoff"}
NO_SIGNOFF_EVENTS = {"--no-signoff"}
MESSAGE_EVENTS = {"-m", "--message"}
REUSE_EVENTS = {"-F", "--file", "-C", "--reuse-message", "-c", "--reedit-message"}


def has_emoji(text: str) -> bool:
    """Return True if text contains an emoji or non-BMP character."""
    return bool(EMOJI_RE.search(text)) or any(ord(ch) >= NON_BMP_MIN for ch in text)


def clean_message(message: str) -> str:
    """Strip trailers, emoji, and extra lines from a commit message."""
    first = message.replace(shell_lexer.NEWLINE_MARK, "\n").split("\n", 1)[0]
    for trailer in FORBIDDEN_TRAILERS:
        cut = first.lower().find(trailer.lower())
        if cut >= 0:
            first = first[:cut]
    return "".join(ch for ch in first if not has_emoji(ch)).strip()


def suggest_commit(sub: str, args: Iterable[str], message: str | None) -> str:
    """Build a suggested git commit command with a cleaned message."""
    keep: list[str] = []
    skip_next = False
    for arg in args:
        if skip_next:
            skip_next = False
            continue
        if arg in MESSAGE_EVENTS or arg in TRAILER_EVENTS:
            skip_next = True
            continue
        if arg in SIGNOFF_EVENTS or arg in NO_SIGNOFF_EVENTS or arg in REUSE_EVENTS:
            continue
        if (
            arg.startswith(("--message=", "--trailer="))
            or arg.startswith("-m")
            and len(arg) > 2
        ):
            continue
        keep.append(arg)
    cleaned = clean_message(message) if message is not None else ""
    words = cleaned.split()[:MAX_MESSAGE_WORDS]
    return shlex.join(["git", sub, *keep, "-m", " ".join(words) or "Fix the thing"])


def first_word_is_not_imperative(text: str) -> bool:
    """Return True if the leading word of text is not imperative mood."""
    words = text.split()
    if not words:
        return False
    word = words[0].strip(".,:;!?").lower()
    if any(
        word.endswith(suffix) and len(word) - len(suffix) > MIN_SUFFIX_STEM
        for suffix in NON_IMPERATIVE_SUFFIXES
    ):
        return True
    return any(
        word.endswith(suffix) and word[: -len(suffix)] in COMMON_VERBS
        for suffix in THIRD_PERSON_SUFFIXES
    )


def message_verdict(text: str, fix: str) -> str | None:
    """Return a denial reason if commit message text violates policy."""
    if "\n" in text or shell_lexer.NEWLINE_MARK in text:
        return f"the commit message is ONE sentence with no body, but this one contains a newline. Use: {fix}"
    for trailer in FORBIDDEN_TRAILERS:
        if trailer.lower() in text.lower():
            return f"`{trailer}` is not allowed in a commit message; commits carry no trailers. Use: {fix}"
    if has_emoji(text):
        return f"commit messages carry no emoji. Use: {fix}"
    if SENTENCE_BREAK_RE.search(text.strip()):
        return f"the commit message is ONE sentence. Use: {fix}"
    if len(text.split()) > MAX_MESSAGE_WORDS:
        return (
            f"the commit message has {len(text.split())} words; the limit is {MAX_MESSAGE_WORDS}, "
            f"and fewer is better. Use: {fix}"
        )
    if first_word_is_not_imperative(text):
        return (
            f'the commit message starts in the imperative mood ("Add", "Fix", "Remove"), '
            f'not "{text.split()[0]}". Use: {fix}'
        )
    return None
