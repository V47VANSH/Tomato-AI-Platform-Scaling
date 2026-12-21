"""Start a new version of a design document.

Example:
    python scripts/new_doc_version.py docs/database-v1.md --what "Added invoices" --why "Finance checks bills"

It does four things:
1. copies the current version to docs/archive/
2. renames the document to its new version
3. updates every link to it
4. adds a row to docs/CHANGELOG.md

Then edit the new file. The rules are in CONTRIBUTING.md, under "The documents are nearly frozen".
"""

import argparse
import os
import re
import subprocess
import sys
from datetime import date
from pathlib import Path

REPOSITORY = Path(__file__).resolve().parent.parent
DOCS = REPOSITORY / "docs"
ARCHIVE = DOCS / "archive"
CHANGELOG = DOCS / "CHANGELOG.md"

# database-v1.md  ->  name "database", version "1"
VERSIONED_NAME = re.compile(r"^(?P<name>.+)-v(?P<version>\d+)\.md$")

# **Version:** 1
VERSION_LINE = re.compile(r"\*\*Version:\*\* .*")

# [text](target)  ->  the part "](target"
LINK = re.compile(r"\]\((?P<target>[^)\s]+)")

# The line under the header of the change log table. New rows go directly below it.
TABLE_START = "|---|---|---|---|---|\n"


def read(path):
    return path.read_text(encoding="utf-8")


def write(path, text):
    path.write_text(text, encoding="utf-8", newline="\n")


def today():
    now = date.today()
    return f"{now.day} {now:%B %Y}"


def move_links(text, old_folder, new_folder):
    """Rewrite relative links so that they still work after the text moves to another folder."""

    def rewrite(match):
        target = match["target"]
        is_website_or_same_page = "://" in target or target.startswith("#")
        if is_website_or_same_page:
            return match[0]
        absolute = os.path.normpath(old_folder / target)
        relative = os.path.relpath(absolute, new_folder).replace(os.sep, "/")
        return f"]({relative}"

    return LINK.sub(rewrite, text)


def archive_current_version(document):
    archived = ARCHIVE / document.relative_to(DOCS)
    archived.parent.mkdir(parents=True, exist_ok=True)
    write(archived, move_links(read(document), document.parent, archived.parent))
    return archived


def list_text_files():
    """Return the files Git tracks or would track. Ignored files are left alone."""
    command = ["git", "ls-files", "--cached", "--others", "--exclude-standard"]
    result = subprocess.run(command, cwd=REPOSITORY, check=True, capture_output=True, text=True)
    files = [REPOSITORY / name for name in result.stdout.splitlines()]
    return [path for path in files if path.is_file()]


def update_references(old_name, new_name):
    # "database-v1.md" must not match the end of "0023-separate-telemetry-database-v1.md".
    whole_name = re.compile(r"(?<![\w-])" + re.escape(old_name))

    for path in list_text_files():
        if path == CHANGELOG:
            continue  # history keeps the names it was written with
        text = read(path)
        if whole_name.search(text):
            write(path, whole_name.sub(new_name, text))


def add_changelog_row(name, version, what, why):
    row = f"| {today()} | `{name}` | {version} | {what} | {why} |\n"
    text = read(CHANGELOG)
    write(CHANGELOG, text.replace(TABLE_START, TABLE_START + row, 1))


def find_mistake(document):
    """Return what is wrong with the request, or None."""
    if not document.is_file():
        return f"There is no file {document}"
    if DOCS not in document.parents or ARCHIVE in document.parents:
        return "Only current documents in docs/ get a new version"
    if VERSIONED_NAME.match(document.name) is None:
        return "The file name must end with its version, such as database-v1.md"
    return None


def main():
    parser = argparse.ArgumentParser(description="Start a new version of a design document.")
    parser.add_argument("document", help="for example docs/database-v1.md")
    parser.add_argument("--what", required=True, help="what changes in this version")
    parser.add_argument("--why", required=True, help="the reason for the change")
    options = parser.parse_args()

    document = Path(options.document).resolve()
    mistake = find_mistake(document)
    if mistake:
        print(mistake)
        return 1

    parts = VERSIONED_NAME.match(document.name)
    name = parts["name"]
    new_version = int(parts["version"]) + 1
    new_document = document.with_name(f"{name}-v{new_version}.md")

    archived = archive_current_version(document)
    document.rename(new_document)
    update_references(document.name, new_document.name)

    # The archived copy keeps its own version line; the new document gets a new one.
    new_line = f"**Version:** {new_version}"
    write(new_document, VERSION_LINE.sub(new_line, read(new_document), count=1))
    add_changelog_row(name, new_version, options.what, options.why)

    print(f"Archived  {archived.relative_to(REPOSITORY)}")
    print(f"Now edit  {new_document.relative_to(REPOSITORY)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
