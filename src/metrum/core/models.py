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
    is_estimated: bool = False


@dataclass
class Token:
    token: str
    index: int
    pos: GrammaticalCategory
    lemma: str | None = None
    feats: dict[str, str] = field(default_factory=dict)
    prononciations: list[Prononciation] = field(default_factory=list)
    sent_id: int | None = None
    word_id: int | None = None
    head_id: int | None = None
    deprel: str | None = None

    @property
    def best_prononciation(self) -> Prononciation | None:
        return self.prononciations[0] if self.prononciations else None


@dataclass
class Verse:
    index: int
    text: str
    tokens: list[Token] = field(default_factory=list)
    line_number: int | None = field(default=None, compare=False)


@dataclass
class Stanza:
    index: int
    verses: list[Verse]


@dataclass
class Poem:
    source_text: str
    stanzas: list[Stanza]
    title: str | None = None


class SyllableMode(Enum):
    METRIC = "metric"
    ORAL = "oral"


@dataclass
class VerseSyllables:
    nb_syll: int
    nb_unknown: int
    mode: SyllableMode
    token_syllables: list[int | None] = field(default_factory=list)
    nb_estimated: int = 0


@dataclass(frozen=True)
class Hiatus:
    verse_index: int
    line_number: int | None
    left_word: str
    right_word: str
    left_token_index: int
    right_token_index: int
    start: int | None = None
    end: int | None = None


@dataclass(frozen=True)
class Caesura:
    verse_index: int
    line_number: int | None
    meter: int
    cut_syllable: int
    status: str
    is_valid: bool
    word: str
    next_word: str | None
    cut_char: int | None
    start: int | None = None
    end: int | None = None


@dataclass(frozen=True)
class DieresisCandidate:
    verse_index: int
    line_number: int | None
    token_index: int
    word: str
    cluster: str
    default_mode: str
    active_mode: str
    is_overridden: bool
    default_syllables: int
    active_syllables: int
    alt_syllables: int
    start: int | None = None
    end: int | None = None
