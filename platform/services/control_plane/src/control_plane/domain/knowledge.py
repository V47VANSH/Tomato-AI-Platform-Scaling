"""Documents that agents, programs and people can search (docs/decisions/0057-knowledge-for-the-company-v1.md)."""

import difflib
from typing import Literal

from control_plane.domain.problems import Invalid

FileKind = Literal["markdown", "text", "pdf", "word"]
VersionState = Literal["queued", "reading", "ready", "failed"]
Decision = Literal["waiting", "approved", "refused"]

LARGEST_FILE = 5_000_000  # bytes
LONGEST_COMPARISON = 2000  # lines

ENDINGS: dict[str, FileKind] = {
    ".md": "markdown",
    ".markdown": "markdown",
    ".txt": "text",
    ".pdf": "pdf",
    ".docx": "word",
}


def kind_of(file_name: str) -> FileKind:
    for ending, kind in ENDINGS.items():
        if file_name.lower().endswith(ending):
            return kind
    raise Invalid("Markdown (.md), text (.txt), PDF and Word (.docx) can be read. Please save an old .doc as .docx.")


def compare(before: str, after: str) -> list[tuple[Literal["same", "removed", "added"], str]]:
    """Line by line, with three lines around every change. Empty: nothing is different."""
    signs: dict[str, Literal["same", "removed", "added"]] = {" ": "same", "-": "removed", "+": "added"}
    changes = difflib.unified_diff(before.splitlines(), after.splitlines(), lineterm="", n=3)
    found: list[tuple[Literal["same", "removed", "added"], str]] = []
    for number, line in enumerate(changes):
        if number < 2:  # the names of the files
            continue
        found.append(("same", "…") if line.startswith("@@") else (signs[line[0]], line[1:]))
        if len(found) == LONGEST_COMPARISON:
            break
    return found
