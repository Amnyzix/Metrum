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


class RhymeGender(Enum):
    MASCULINE = "masculine"
    FEMININE = "feminine"


class RhymeQuality(Enum):
    POOR = "pauvre"
    SUFFICIENT = "suffisante"
    RICH = "riche"


class StanzaRhymePattern(Enum):
    COUPLET = "suivies"
    ALTERNATING = "croisées"
    ENCLOSED = "embrassées"
    MONORHYME = "monorimes"
    OTHER = "libre"


@dataclass
class VerseRhyme:
    verse_index: int
    word: str | None
    phon: str | None
    rhyme_sound: str | None
    gender: RhymeGender | None
    label: str


@dataclass
class RhymeGroup:
    label: str
    sound: str
    verse_indexes: list[int]
    words: list[str]
    quality: RhymeQuality
    genders: set[RhymeGender]
    has_identical_words: bool = False


@dataclass
class RhymeAnalysis:
    verse_rhymes: list[VerseRhyme]
    groups: list[RhymeGroup]
    scheme: str
    stanza_schemes: list[str]
    stanza_patterns: list[StanzaRhymePattern]


@dataclass
class SynonymCandidate:
    word: str
    lemma: str
    pos: GrammaticalCategory
    phon: str
    ipa: str
    word_syllables: int
    verse_syllables: int
    delta_syllables: int
    keeps_rhyme: bool | None = None
    exact_agreement: bool = True
    freq: float = 0.0
    score: float = 0.0


@dataclass
class SynonymSearchResult:
    verse_index: int
    token_index: int
    original_word: str
    original_lemma: str | None
    pos: GrammaticalCategory
    original_verse_syllables: int
    target_verse_syllables: int | None
    syllable_mode: SyllableMode
    is_verse_end: bool
    candidates: list[SynonymCandidate]


@dataclass
class PoemAnalysis:
    poem: Poem
    lexical: LexicalAnalysis
    rhymes: RhymeAnalysis | None = None
