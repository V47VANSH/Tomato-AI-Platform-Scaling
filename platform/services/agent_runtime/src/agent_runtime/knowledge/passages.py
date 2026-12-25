"""Cuts a document into passages: short enough to be about one thing, and long enough to be understood alone."""

import re
from dataclasses import dataclass

from agent_runtime.knowledge.reader import Section

# About 300 words of English. The small model reads twice as much, and Hindi needs more pieces for the same words.
LONGEST = 1200
SENTENCE_END = re.compile(r"(?<=[.!?।])\s+|\n")  # "।" ends a sentence in Hindi


@dataclass(frozen=True)
class Passage:
    heading: str
    text: str


def cut(sections: list[Section]) -> list[Passage]:
    return [Passage(section.heading, text) for section in sections for text in join(split(section.text))]


def split(text: str) -> list[str]:
    """Paragraphs. One that is too long becomes sentences, and a sentence without an end is cut where it is too long."""
    parts: list[str] = []
    for paragraph in re.split(r"\n\s*\n", text):
        clean = paragraph.strip()
        if len(clean) <= LONGEST:
            parts += [clean] if clean else []
            continue
        for sentence in SENTENCE_END.split(clean):
            parts += [sentence[start : start + LONGEST] for start in range(0, len(sentence), LONGEST)]
    return parts


def join(parts: list[str]) -> list[str]:
    """Small neighbours together, as long as they fit."""
    passages: list[str] = []
    for part in parts:
        if passages and len(passages[-1]) + len(part) < LONGEST:
            passages[-1] += f"\n\n{part}"
        else:
            passages.append(part)
    return passages
