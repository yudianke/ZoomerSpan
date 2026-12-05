"""Narrow input interface: the knowledge layer only needs chunks of text with a location."""
from dataclasses import dataclass


@dataclass(frozen=True)
class Chunk:
    doc_id: str
    section_id: str
    page: int
    text: str
