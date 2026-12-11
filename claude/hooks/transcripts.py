import re

SUBAGENT_DIR = "subagents"
SUBAGENT_FILE_RE = re.compile(r"^agent-.+\.jsonl$")


def is_subagent_transcript(path: str) -> bool:
    """Tell whether the transcript path belongs to a subagent."""
    parts = [part for part in path.replace("\\", "/").split("/") if part]
    return (
        bool(parts)
        and SUBAGENT_DIR in parts[:-1]
        and bool(SUBAGENT_FILE_RE.match(parts[-1]))
    )
