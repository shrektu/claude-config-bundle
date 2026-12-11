import re
from typing import NamedTuple, Protocol

REMOTE_SETTING_KEY = re.compile(
    r"^remote\.(?P<remote>.+)\.(?P<variable>push|mirror)$", re.IGNORECASE
)
MIRROR_VARIABLE = "mirror"
PUSH_VARIABLE = "push"
TRUE_VALUES = frozenset({"", "true", "yes", "on", "1"})
DANGEROUS_REFSPEC_PREFIXES = ("+", ":")
MIN_EXPLICIT_REFSPEC_ARGS = 2
BROAD_REFSPECS = (":", "+:")
REFSPEC_GLOB = "*"
PUSH_DEFAULT_MATCHING = "matching"
PUSH_CONFIG_PATTERN = r"^(remote\..*\.(push|mirror)|push\.default)$"
PUSH_DEFAULT_KEY = "push.default"
EPIC_BRANCH_PREFIX = "epic/"
EPIC_HINT = (
    " On `epic/*` only these are allowed: creating it from develop (or, "
    "after Bitbucket deleted it at the epic PR merge, from the tested RC "
    "tag), `git merge develop` (with the commit that concludes it) and "
    "`git push` without force; task code lands there only through "
    "merged `feature/*` PRs."
)
HOTFIX_BRANCH_PREFIX = "hotfix/"
HOTFIX_HINT = (
    " On `hotfix/*` push only without force; squash fixups before the "
    'first push, later fixes go as new commits; after "Into RC" or QA '
    "approve ask the user before any push."
)
PROTECTED_PREFIXES = (HOTFIX_BRANCH_PREFIX, EPIC_BRANCH_PREFIX)
UNRESOLVED_BRANCHES = "branches it cannot resolve"
PROTECTED_HINTS = (
    (HOTFIX_BRANCH_PREFIX, HOTFIX_HINT),
    (EPIC_BRANCH_PREFIX, EPIC_HINT),
)
PUSH_DELETE_LONG_OPTS = (
    "--delete",
    "--force",
    "--force-with-lease",
    "--force-if-includes",
    "--mirror",
    "--prune",
)
PUSH_DELETE_SHORT_OPTS = frozenset({"-d", "-f"})
BROAD_PUSH_LONG_OPTS = ("--all", "--branches", "--mirror")


class RemoteSetting(NamedTuple):
    """A remote.<name>.push or remote.<name>.mirror config value."""

    remote: str
    variable: str
    value: str | None


class PushConfig(NamedTuple):
    """The remote push settings and push.default in effect."""

    settings: list[RemoteSetting]
    push_default: str | None


class PushArgs(Protocol):
    """The options and positional arguments parsed from a git call."""

    @property
    def events(self) -> tuple[str, ...]:
        """Return the options in the order they were given."""

    @property
    def positional(self) -> tuple[str, ...]:
        """Return the positional arguments."""


class PushCall(Protocol):
    """The subcommand and raw arguments of a git call."""

    @property
    def sub(self) -> str:
        """Return the git subcommand."""

    @property
    def args(self) -> tuple[str, ...]:
        """Return the raw arguments after the subcommand."""


def is_option_of(
    event: str, long_opts: tuple[str, ...], short_opts: frozenset[str] = frozenset()
) -> bool:
    """Tell whether an event matches any of the given short or long options."""
    if event in short_opts:
        return True
    return event.startswith("--") and any(
        option.startswith(event) for option in long_opts
    )


def is_dangerous_option(event: str) -> bool:
    """Tell whether a push option forces, deletes, mirrors or prunes."""
    return is_option_of(event, PUSH_DELETE_LONG_OPTS, PUSH_DELETE_SHORT_OPTS)


def remote_setting(key: str, value: str | None) -> RemoteSetting | None:
    """Return the remote push or mirror setting a config key names."""
    match = REMOTE_SETTING_KEY.fullmatch(key)
    if match is None:
        return None
    return RemoteSetting(match["remote"], match["variable"].lower(), value)


def inline_settings(value: str, *, from_env: bool) -> list[RemoteSetting]:
    """Return the remote setting given by a global -c or --config-env."""
    key, _, setting = value.partition("=")
    found = remote_setting(key, None if from_env else setting)
    return [found] if found else []


def push_config(
    inline: tuple[RemoteSetting, ...], configured: str | None
) -> PushConfig:
    """Return the inline and repository push settings and push.default."""
    settings = list(inline)
    push_default = None
    for line in (configured or "").splitlines():
        key, _, value = line.partition(" ")
        if key.lower() == PUSH_DEFAULT_KEY:
            push_default = value.lower()
        elif found := remote_setting(key, value):
            settings.append(found)
    return PushConfig(settings, push_default)


def setting_forces(setting: RemoteSetting) -> bool:
    """Tell whether a remote setting forces the push it applies to."""
    if setting.value is None:
        return True
    if setting.variable == MIRROR_VARIABLE:
        return setting.value.lower() in TRUE_VALUES
    return setting.value.startswith(DANGEROUS_REFSPEC_PREFIXES)


def push_is_dangerous(parsed: PushArgs, settings: list[RemoteSetting]) -> bool:
    """Tell whether a push may force, delete or prune refs."""
    return (
        any(is_dangerous_option(event) for event in parsed.events)
        or any(arg.startswith(DANGEROUS_REFSPEC_PREFIXES) for arg in parsed.positional)
        or any(setting_forces(setting) for setting in settings)
    )


def push_is_broad(
    parsed: PushArgs, settings: list[RemoteSetting], push_default: str | None
) -> bool:
    """Tell whether a push may update branches it does not name."""
    explicit = len(parsed.positional) >= MIN_EXPLICIT_REFSPEC_ARGS
    return (
        any(is_option_of(event, BROAD_PUSH_LONG_OPTS) for event in parsed.events)
        or any(
            arg in BROAD_REFSPECS or REFSPEC_GLOB in arg for arg in parsed.positional
        )
        or any(
            setting.variable == PUSH_VARIABLE or setting_forces(setting)
            for setting in settings
        )
        or (not explicit and push_default == PUSH_DEFAULT_MATCHING)
    )


def protected_name(call: PushCall, current: str | None) -> str | None:
    """Return the protected branch or argument a push names, if any."""
    if current and current.startswith(PROTECTED_PREFIXES):
        return current
    return next(
        (
            arg
            for arg in call.args
            if any(prefix in arg for prefix in PROTECTED_PREFIXES)
        ),
        None,
    )


def push_touches_protected(
    call: PushCall,
    parsed: PushArgs,
    settings: list[RemoteSetting],
    current: str | None,
    push_default: str | None,
) -> bool:
    """Tell whether a push may update a hotfix or epic branch."""
    return protected_name(call, current) is not None or push_is_broad(
        parsed, settings, push_default
    )


def push_verdict(
    call: PushCall,
    action: str,
    parsed: PushArgs,
    current: str | None,
    config: PushConfig,
) -> str | None:
    """Return the denial for a dangerous push that may hit hotfix or epic."""
    if not push_is_dangerous(parsed, config.settings):
        return None
    if not push_touches_protected(
        call, parsed, config.settings, current, config.push_default
    ):
        return None
    name = protected_name(call, current)
    hint = "".join(
        text for prefix, text in PROTECTED_HINTS if prefix in (name or "")
    ) or "".join(text for _, text in PROTECTED_HINTS)
    target = f"`{name}`" if name else UNRESOLVED_BRANCHES
    return (
        f"`git {call.sub}` {action} {target} with force, delete or prune, "
        "but hotfix and epic branches are shared: other PRs target them "
        f"and an RC tag sits on them.{hint}"
    )
