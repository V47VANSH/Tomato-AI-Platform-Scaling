"""Check that the documents agree with each other.

Run:  python scripts/check_docs.py

It finds these mistakes:
1. links to a file or heading that does not exist
2. documents or decision records missing from their index
3. documents without a version, or with a version missing from the change log
4. database tables described twice
5. published files that point to the private folder, which other people do not have
6. published files that contain the name, email or home folder of whoever runs this, for example in the output of a test

It uses only Python's standard library, so it runs before anything is installed.
"""

import re
import subprocess
import sys
from pathlib import Path

REPOSITORY = Path(__file__).resolve().parent.parent
DOCS = REPOSITORY / "docs"
DECISIONS = DOCS / "decisions"

# These describe the other documents, so they are always current and carry no version.
# The list of smaller choices grows with the code, so a version for each row would say nothing.
UNVERSIONED = ["README.md", "CHANGELOG.md", "smaller-choices.md"]

# The one file that must name the private folder, because it is what hides it.
MAY_NAME_PRIVATE_FOLDER = [".gitignore", "check_docs.py"]

# [text](target)  ->  target
LINK = re.compile(r"\]\(([^)\s]+)\)")

# ## Some heading  ->  Some heading
HEADING = re.compile(r"^#+ (.+)$", re.MULTILINE)

# | `table_name` | `first_column`, ...  ->  table_name
TABLE_ROW = re.compile(r"^\| `([a-z_]+)` \| `", re.MULTILINE)


# database-v1.md  ->  name "database", version "1"
VERSIONED_NAME = re.compile(r"^(?P<name>.+)-v(?P<version>\d+)\.md$")

# "lab/plan" matches; "gitlab/plan" does not
PRIVATE_FOLDER = re.compile(r"(?<![\w-])lab/")


def read(path):
    return path.read_text(encoding="utf-8")


def list_published_files():
    """Return every file except those Git ignores, such as private notes."""
    command = ["git", "ls-files", "--cached", "--others", "--exclude-standard"]
    result = subprocess.run(command, cwd=REPOSITORY, check=True, capture_output=True, text=True)

    files = []
    for name in result.stdout.splitlines():
        path = REPOSITORY / name
        if path.exists():  # a deleted file stays in Git's list until the deletion is committed
            files.append(path)
    return files


def list_current_design_documents():
    """Return the documents that must carry a version: docs/ and docs/decisions/, without the archive."""
    documents = []
    for path in sorted(DOCS.glob("*.md")) + sorted(DECISIONS.glob("*.md")):
        if path.name not in UNVERSIONED:
            documents.append(path)
    return documents


def heading_to_anchor(heading):
    """Return the link name GitHub gives a heading: "Who may do what" becomes "who-may-do-what"."""
    lowercase = heading.strip().lower()
    without_punctuation = re.sub(r"[^\w\- ]", "", lowercase)
    return without_punctuation.replace(" ", "-")


def list_anchors(document):
    anchors = []
    for heading in HEADING.findall(read(document)):
        anchors.append(heading_to_anchor(heading))
    return anchors


def find_broken_links(document):
    problems = []
    name = document.relative_to(REPOSITORY)

    for link in LINK.findall(read(document)):
        is_website = "://" in link
        if is_website:
            continue

        file_part, _, anchor = link.partition("#")
        target = document.parent / file_part if file_part else document

        if not target.exists():
            problems.append(f"{name}: no such file: {link}")
        elif anchor and anchor not in list_anchors(target):
            problems.append(f"{name}: no such heading: {link}")
    return problems


def find_index_mistakes(document):
    """Every document must be listed in the README of its folder."""
    index = document.parent / "README.md"
    if f"({document.name})" in read(index):
        return []
    return [f"{index.relative_to(REPOSITORY)}: does not list {document.name}"]


def find_version_mistakes(document):
    """The file name, the version line inside and the change log must agree."""
    where = document.relative_to(REPOSITORY)
    parts = VERSIONED_NAME.match(document.name)
    if parts is None:
        return [f"{where}: the file name must end with a version, such as -v1.md"]

    problems = []
    name, version = parts["name"], parts["version"]

    if f"**Version:** {version}\n" not in read(document):
        problems.append(f"{where}: the version line inside must say {version}")

    current_versions = list(document.parent.glob(f"{name}-v*.md"))
    if len(current_versions) > 1:
        problems.append(f"{where}: older versions belong in docs/archive/")

    # The first version of a decision record gives its own reason, so it needs no row.
    is_first_decision = document.parent == DECISIONS and version == "1"
    has_row = f"| `{name}` | {version} |" in read(DOCS / "CHANGELOG.md")
    if not has_row and not is_first_decision:
        problems.append(f"{where}: docs/CHANGELOG.md has no row for version {version}")
    return problems


def find_repeated_tables(document):
    tables = TABLE_ROW.findall(read(document))
    problems = []
    for name in sorted(set(tables)):
        if tables.count(name) > 1:
            problems.append(f"{document.relative_to(REPOSITORY)}: table described twice: {name}")
    return problems


def find_private_references(path):
    if path.name in MAY_NAME_PRIVATE_FOLDER:
        return []
    if PRIVATE_FOLDER.search(read(path)):
        return [f"{path.relative_to(REPOSITORY)}: points to the private folder, which is not published"]
    return []


def list_personal_words():
    """Return what must not be published about whoever runs this. In CI there is no name, and nothing is found."""
    words = []
    for setting in ["user.name", "user.email"]:
        command = ["git", "config", setting]
        result = subprocess.run(command, cwd=REPOSITORY, capture_output=True, text=True)
        words.append(result.stdout.strip().lower())

    # C:\Users\someone  ->  users/someone
    home = "/".join(Path.home().parts[1:]).lower()
    words.append(home)
    return [word for word in words if word]


def find_personal_words(path, words):
    # Backslashes can be doubled, as in JSON.
    text = read(path).lower().replace("\\\\", "/").replace("\\", "/")
    if any(word in text for word in words):
        return [f"{path.relative_to(REPOSITORY)}: contains the name, email or home folder of the person who runs this"]
    return []


def main():
    files = list_published_files()
    design_documents = list_current_design_documents()

    personal_words = list_personal_words()

    problems = []
    for path in files:
        problems += find_private_references(path)
        problems += find_personal_words(path, personal_words)
        if path.suffix == ".md":
            problems += find_broken_links(path)
    for document in design_documents:
        problems += find_index_mistakes(document)
        problems += find_version_mistakes(document)
        if document.name.startswith("database-"):
            problems += find_repeated_tables(document)

    for problem in problems:
        print(problem)
    print(
        f"{len(files)} files checked, {len(design_documents)} of them design documents, {len(problems)} problems found"
    )
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
