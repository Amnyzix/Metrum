from metrum.analysis.figures.imagery import (
    detect_lexical_field_figures,
    detect_metaphors,
    detect_oppositions,
    detect_personifications,
    detect_simile,
    load_antonyms,
)
from metrum.analysis.figures.models import FigureCategory, FiguresAnalysis, StyleFigure
from metrum.analysis.figures.repetition import (
    detect_anadiploses,
    detect_anaphoras,
    detect_epiphoras,
    detect_verse_constructions,
)
from metrum.analysis.figures.sound import detect_sound_figures
from metrum.analysis.figures.syntax import (
    build_poem_token_spans,
    build_stanza_dep_index,
)
from metrum.core.models import Poem


def analyze_figures(
    poem: Poem,
    *,
    tolerant: bool = True,
    use_semantics: bool = True,
    lexical_fields: list | None = None,
) -> FiguresAnalysis:
    """Repère les figures de style d'un poème déjà tokenisé et phonétisé."""
    if not poem.stanzas or not any(s.verses for s in poem.stanzas):
        return FiguresAnalysis(
            figures=[],
            counts_by_category={
                FigureCategory.SOUND.value: 0,
                FigureCategory.REPETITION.value: 0,
                FigureCategory.IMAGERY.value: 0,
            },
        )

    token_spans = build_poem_token_spans(poem)
    antonyms = load_antonyms()
    figures: list[StyleFigure] = []
    figures.extend(detect_anaphoras(poem, token_spans=token_spans))

    for stanza in poem.stanzas:
        dep_index = build_stanza_dep_index(stanza)
        figures.extend(detect_epiphoras(stanza, token_spans=token_spans))
        figures.extend(detect_anadiploses(stanza, token_spans=token_spans))
        figures.extend(
            detect_oppositions(
                stanza,
                dep_index,
                use_semantics=use_semantics,
                antonyms=antonyms,
                token_spans=token_spans,
            )
        )
        if use_semantics:
            figures.extend(
                detect_personifications(stanza, dep_index, token_spans=token_spans)
            )
            figures.extend(
                detect_metaphors(stanza, dep_index, token_spans=token_spans)
            )

        for verse in stanza.verses:
            figures.extend(
                detect_verse_constructions(stanza, verse, token_spans=token_spans)
            )
            figures.extend(
                detect_sound_figures(
                    stanza,
                    verse,
                    tolerant=tolerant,
                    token_spans=token_spans,
                )
            )
            simile = detect_simile(stanza, verse, token_spans=token_spans)
            if simile is not None:
                figures.append(simile)

    if use_semantics:
        figures.extend(
            detect_lexical_field_figures(poem, lexical_fields=lexical_fields)
        )

    figures.sort(
        key=lambda fig: (
            min(fig.verse_indexes) if fig.verse_indexes else 0,
            fig.figure_type,
        )
    )

    counts = {
        FigureCategory.SOUND.value: 0,
        FigureCategory.REPETITION.value: 0,
        FigureCategory.IMAGERY.value: 0,
    }
    for fig in figures:
        counts[fig.category.value] = counts.get(fig.category.value, 0) + 1

    return FiguresAnalysis(figures=figures, counts_by_category=counts)
