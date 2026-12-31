from dataclasses import dataclass, field
from enum import Enum, auto


class GrammaticalCategory(Enum):
    ADJ = auto()
    ADP = auto()
    ADV = auto()
    AUX = auto()
    CCONJ = auto()
    DET = auto()
    INTJ = auto()
    NOUN = auto()
    NUM = auto()
    PART = auto()
    PRON = auto()
    PROPN = auto()
    PUNCT = auto()
    SCONJ = auto()
    SYM = auto()
    VERB = auto()
    X = auto()


@dataclass(frozen=True)
class Prononciation:
    ortho: str
    phon: str
    syll: str
    nb_syll: int


@dataclass
class Token:
    token: str
    index: int
    pos: GrammaticalCategory
    lemma: str | None = None
    feats: dict[str, str] = field(default_factory=dict)
    prononciations: list[Prononciation] = field(default_factory=list)

    @property
    def best_prononciation(self) -> Prononciation | None:
        return self.prononciations[0] if self.prononciations else None


@dataclass
class Verse:
    index: int
    text: str
    tokens: list[Token] = field(default_factory=list)


@dataclass
class Stanza:
    index: int
    verses: list[Verse]


@dataclass
class Poem:
    source_text: str
    stanzas: list[Stanza]
    title: str | None = None


@dataclass
class LexicalAnalysis:
    nb_tokens: int
    nb_words: int
    nb_punctuation: int
    nb_distinct_words: int

    word_freq: dict[str, int]
    lemma_freq: dict[str, int]


class SyllableMode(Enum):
    METRIC = "metric"
    ORAL = "oral"


@dataclass
class VerseSyllables:
    nb_syll: int
    nb_unknown: int
    mode: SyllableMode
    token_syllables: list[int | None] = field(default_factory=list)


@dataclass
class PoemAnalysis:
    poem: Poem
    lexical: LexicalAnalysis
