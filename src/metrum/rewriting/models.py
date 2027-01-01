from dataclasses import dataclass

from metrum.analysis.rhymes import RhymeGender, RhymeQuality
from metrum.core.models import GrammaticalCategory, SyllableMode


@dataclass(frozen=True)
class ThesaurusSense:
    """Représente un sens d'une entrée MyThes et ses synonymes ordonnés."""

    categories: frozenset[GrammaticalCategory]
    synonyms: tuple[str, ...]


@dataclass
class RawSynonym:
    """Accumulateur interne des statistiques d'un synonyme avant accord."""

    word: str
    best_rank: int
    sense_hits: int = 1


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
class RhymeCandidate:
    word: str
    lemma: str
    pos: str
    phon: str
    ipa: str
    syllables: int
    gender: RhymeGender
    quality: RhymeQuality
    common_phonemes: int
    freq: float


@dataclass
class RhymeSearchResult:
    found: bool
    query: str
    mode: str
    resolved_phon: str | None = None
    resolved_ipa: str | None = None
    rhyme_sound_ipa: str | None = None
    query_gender: RhymeGender | None = None
    counts_by_quality: dict[str, int] | None = None
    total_matching: int = 0
    filtered_total: int = 0
    has_more: bool = False
    candidates: list[RhymeCandidate] | None = None


@dataclass
class WordSynonymCandidate:
    word: str
    lemma: str
    pos: str
    ipa: str
    syllables: int
    freq: float
    score: float
    keeps_rhyme: bool = False


@dataclass
class WordSynonymSearchResult:
    found: bool
    query: str
    resolved_word: str | None = None
    query_rhyme_ipa: str | None = None
    has_same_rhyme: bool = False
    total_matching: int = 0
    candidates: list[WordSynonymCandidate] | None = None


@dataclass
class DefinitionSection:
    pos: str
    pos_key: str
    definitions: list[str]


@dataclass
class DefinitionResult:
    found: bool
    word: str
    lookup_term: str
    resolved_title: str | None = None
    sections: list[DefinitionSection] | None = None
    source_url: str | None = None
    from_cache: bool = False
    offline: bool = False
