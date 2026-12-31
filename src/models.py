from dataclasses import dataclass
from enum import Enum, auto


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


class TokenType(Enum):
    WORD = auto()
    PUNCTUATION = auto()


@dataclass
class Token:
    token: str
    token_type: TokenType
    index: int
