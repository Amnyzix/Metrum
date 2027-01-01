from metrum.core.models import SyllableMode
from metrum.pipeline import analyze_poem


def test_analyze_poem_end_to_end():
    text = (
        "Vaste comme la nuit et comme la clarté,\n"
        "Comme l'ambre, le musc, le benjoin et l'encens."
    )
    result = analyze_poem(
        text,
        syllable_mode=SyllableMode.METRIC,
        tolerant_rhymes=True,
        target_form="distiques",
        target_meter=12,
    )
    assert len(result.poem.stanzas) == 1
    assert len(result.verse_syllables) == 2
    assert result.lexical.nb_words > 0
    assert result.rhymes.scheme == "--"
    assert result.form.detected_form_id == "libre"
    assert result.form.is_valid is False
    assert any(f.figure_type == "simile" for f in result.figures.figures)
    assert any(f.figure_type == "antithesis" for f in result.figures.figures)
    assert any(f.figure_type == "enumeration" for f in result.figures.figures)
