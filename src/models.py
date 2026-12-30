from dataclasses import dataclass


@dataclass
class Verse:
    index: int
    text: str


@dataclass
class Stanza:
    index: int
    verses: list[Verse]


@dataclass
class Poem:
    source_text: str
    stanzas: list[Stanza]
    title: str | None = None
