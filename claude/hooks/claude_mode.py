import os  # noqa: INP001

MODE_VAR = "CLAUDE_MODE"
PERSONAL_MODE = "personal"


def is_personal_mode() -> bool:
    """Return whether CLAUDE_MODE is set to personal."""
    return os.environ.get(MODE_VAR, "").strip().lower() == PERSONAL_MODE
