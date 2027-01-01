from dataclasses import dataclass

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
