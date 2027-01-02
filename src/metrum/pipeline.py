"""Façade unique d'analyse d'un poème (NLP, métrique, rimes, forme, figures)."""

from dataclasses import dataclass
from functools import lru_cache

from metrum.analysis.atmosphere import AtmosphereAnalysis, analyze_atmosphere
from metrum.analysis.figures import FiguresAnalysis, analyze_figures
from metrum.analysis.form import FormAnalysis, analyze_form
from metrum.analysis.lexical import LexicalAnalysis, extract_lexical_fields
from metrum.analysis.lexical import analyze as analyze_lexical
from metrum.analysis.rhymes import RhymeAnalysis, analyze_rhymes
from metrum.core.models import Poem, SyllableMode, VerseSyllables
from metrum.core.parser import PoemParser
from metrum.core.phonetics import enrich_poem_phonetics
from metrum.core.prosody import count_verse_syllables
from metrum.core.tokenizer import tokenize_poem


@dataclass
class PoemAnalysis:
    poem: Poem
    lexical: LexicalAnalysis
    rhymes: RhymeAnalysis
    form: FormAnalysis
    figures: FiguresAnalysis
    atmosphere: AtmosphereAnalysis
    verse_syllables: list[VerseSyllables]


@lru_cache(maxsize=32)
def enrich_poem(source_text: str) -> tuple[Poem, LexicalAnalysis]:
    """Parse, tokenise (avec ``depparse``), phonétise et calcule le lexique."""
    poem = PoemParser.parse(source_text)
    tokenize_poem(poem)
    enrich_poem_phonetics(poem)
    all_tokens = [
        token
        for stanza in poem.stanzas
        for verse in stanza.verses
        for token in verse.tokens
    ]
    lexical = analyze_lexical(all_tokens)
    lexical.lexical_fields = extract_lexical_fields(poem)
    return poem, lexical


def analyze_poem(
    source_text: str,
    *,
    syllable_mode: SyllableMode = SyllableMode.METRIC,
    tolerant_rhymes: bool = True,
    target_form: str = "libre",
    target_meter: str | int = "libre",
    dieresis_overrides: dict[str, str] | None = None,
) -> PoemAnalysis:
    """Exécute le pipeline complet d'analyse en lecture seule sur ``source_text``."""
    poem, lexical = enrich_poem(source_text)
    verse_syllables = [
        count_verse_syllables(
            verse,
            mode=syllable_mode,
            dieresis_overrides=dieresis_overrides,
        )
        for stanza in poem.stanzas
        for verse in stanza.verses
    ]
    rhymes = analyze_rhymes(poem, tolerant=tolerant_rhymes)
    form = analyze_form(
        poem,
        rhymes,
        verse_syllables,
        target_form=target_form,
        target_meter=target_meter,
        syllable_mode=syllable_mode,
        dieresis_overrides=dieresis_overrides,
    )
    figures = analyze_figures(
        poem,
        tolerant=tolerant_rhymes,
        lexical_fields=lexical.lexical_fields,
    )
    atmosphere = analyze_atmosphere(poem, rhymes, figures, verse_syllables)
    return PoemAnalysis(
        poem=poem,
        lexical=lexical,
        rhymes=rhymes,
        form=form,
        figures=figures,
        atmosphere=atmosphere,
        verse_syllables=verse_syllables,
    )
