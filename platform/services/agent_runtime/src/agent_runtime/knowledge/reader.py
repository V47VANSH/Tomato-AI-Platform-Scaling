"""Gets the text out of a file:  python -m agent_runtime.knowledge.reader pdf < file

It runs as a process of its own, because a file comes from outside and can be made to fill the memory or to never end.
Then only this process is stopped (see reading.py). It writes the sections as JSON.
"""

import json
import re
import resource
import sys
import zipfile
from dataclasses import asdict, dataclass
from io import BytesIO
from xml.etree import ElementTree

from pypdf import PdfReader

LARGEST_TEXT = 50_000_000  # bytes of the text inside a Word file. It is packed, so a small file can hold a huge one
MOST_PAGES = 2000

MOST_SECONDS = 60
MOST_MEMORY = 768 << 20  # 768 MB


@dataclass(frozen=True)
class Section:
    heading: str  # "Refunds > Cold food", or "Page 3". Empty: before the first heading
    text: str


class CannotRead(Exception):
    """The message is for whoever uploaded the file."""


def read(kind: str, content: bytes) -> list[Section]:
    readers = {"markdown": read_markdown, "text": read_text, "pdf": read_pdf, "word": read_word}
    sections = [section for section in readers[kind](content) if section.text.strip()]
    if not sections:
        raise CannotRead("There is no text in this file. If its pages are pictures, somebody has to type them.")
    return sections


def read_text(content: bytes) -> list[Section]:
    return [Section("", decode(content))]


def decode(content: bytes) -> str:
    try:
        return content.decode("utf-8-sig")
    except UnicodeDecodeError as error:
        raise CannotRead("This file is no text in UTF-8. Please save it again in this form.") from error


HEADING = re.compile(r"(#{1,6})\s+(.+?)\s*#*$")
FENCE = re.compile(r"\s*(```|~~~)")


def read_markdown(content: bytes) -> list[Section]:
    sections, path = [Section("", "")], Path()
    is_code = False  # there, "#" begins no heading
    for line in decode(content).splitlines():
        if FENCE.match(line):
            is_code = not is_code
        found = None if is_code else HEADING.match(line)
        if found:
            sections.append(Section(path.go_to(len(found[1]), found[2]), ""))
        else:
            sections[-1] = Section(sections[-1].heading, f"{sections[-1].text}{line}\n")
    return sections


class Path:
    """The headings above a text: "Refunds > Cold food"."""

    def __init__(self) -> None:
        self._levels: dict[int, str] = {}

    def go_to(self, level: int, heading: str) -> str:
        self._levels = {above: name for above, name in self._levels.items() if above < level} | {level: heading}
        return " > ".join(self._levels.values())


def read_pdf(content: bytes) -> list[Section]:
    """A PDF knows where letters stand, and not what is a heading. So its pages are the sections."""
    reader = PdfReader(BytesIO(content))
    if reader.is_encrypted and not reader.decrypt(""):
        raise CannotRead("This PDF is protected by a password. Please upload it without one.")
    if len(reader.pages) > MOST_PAGES:
        raise CannotRead(f"This PDF has more than {MOST_PAGES} pages. Please divide it.")
    return [Section(f"Page {number}", page.extract_text()) for number, page in enumerate(reader.pages, start=1)]


WORD = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


def read_word(content: bytes) -> list[Section]:
    """A .docx is a ZIP file with an XML file in it."""
    with zipfile.ZipFile(BytesIO(content)) as archive:
        body = open_part(archive, "word/document.xml").find(f"{WORD}body")
        levels = read_heading_styles(archive)
    if body is None:
        raise CannotRead("This Word file has no text.")
    sections, path = [Section("", "")], Path()
    for block in body:
        if block.tag == f"{WORD}tbl":
            text = "\n".join(
                " | ".join(text_of(cell) for cell in row.iter(f"{WORD}tc")) for row in block.iter(f"{WORD}tr")
            )
        else:
            text = text_of(block)
        style = block.find(f"{WORD}pPr/{WORD}pStyle")
        level = None if style is None else levels.get(style.get(f"{WORD}val", ""))
        if level is not None and text:
            sections.append(Section(path.go_to(level, text), ""))
        else:
            sections[-1] = Section(sections[-1].heading, f"{sections[-1].text}{text}\n")
    return sections


def open_part(archive: zipfile.ZipFile, name: str) -> ElementTree.Element:
    if archive.getinfo(name).file_size > LARGEST_TEXT:
        raise CannotRead("The text in this file is too large. Please divide it.")
    return ElementTree.fromstring(archive.read(name))  # noqa: S314  this process has little memory and time


def read_heading_styles(archive: zipfile.ZipFile) -> dict[str, int]:
    """Which styles are headings, and of which level. Their ids depend on the language of the program."""
    if "word/styles.xml" not in archive.namelist():
        return {}
    levels = {}
    for style in open_part(archive, "word/styles.xml").iter(f"{WORD}style"):
        name = style.find(f"{WORD}name")
        found = re.fullmatch(r"heading (\d)", "" if name is None else name.get(f"{WORD}val", ""), re.IGNORECASE)
        if found:
            levels[style.get(f"{WORD}styleId", "")] = int(found[1])
    return levels


def text_of(block: ElementTree.Element) -> str:
    pieces = {f"{WORD}tab": "\t", f"{WORD}br": "\n"}
    return "".join(
        part.text or "" if part.tag == f"{WORD}t" else pieces.get(part.tag, "") for part in block.iter()
    ).strip()


def main() -> None:
    resource.setrlimit(resource.RLIMIT_AS, (MOST_MEMORY, MOST_MEMORY))
    resource.setrlimit(resource.RLIMIT_CPU, (MOST_SECONDS, MOST_SECONDS))
    try:
        answer: dict[str, object] = {
            "sections": [asdict(section) for section in read(sys.argv[1], sys.stdin.buffer.read())]
        }
    except CannotRead as problem:
        answer = {"problem": str(problem)}
    except Exception:  # noqa: BLE001  whatever is wrong with a file from outside, somebody has to hear about it
        answer = {"problem": "This file is damaged, or it is of another kind than its name says."}
    json.dump(answer, sys.stdout)


if __name__ == "__main__":
    main()
