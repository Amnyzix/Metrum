from metrum.analysis.figures import analyze_figures
from metrum.analysis.lexical import extract_lexical_fields
from metrum.core.parser import PoemParser
from metrum.core.phonetics import enrich_poem_phonetics
from metrum.core.tokenizer import tokenize_poem
from metrum.rewriting import (
    find_antonyms,
    find_antonyms_for_word,
    find_lexical_field_for_word,
)


def _build_poem(text: str):
    poem = PoemParser.parse(text)
    tokenize_poem(poem)
    enrich_poem_phonetics(poem)
    return poem


def test_open_lexical_fields_music_and_correspondances():
    music = _build_poem(
        "Le violon pleure une douce mélodie,\n"
        "La harpe répond en accords argentés,\n"
        "Les notes s'envolent en symphonie\n"
        "Sur un rythme lent de chants enchantés."
    )
    fields = extract_lexical_fields(music)
    assert fields
    top = fields[0]
    assert {"violon", "harpe", "symphonie", "mélodie"}.issubset(set(top.lemmas))
    assert top.cohesion >= 0.48
    assert top.pairwise_cohesion >= 0.24
    assert top.spans
    assert top.noun_count >= 2

    # Vérifie que les spans pointent vers les mots exacts dans le texte source
    lines = music.source_text.split("\n")
    slices = {lines[sp.line_number - 1][sp.start : sp.end].lower() for sp in top.spans}
    assert {"violon", "harpe", "symphonie", "mélodie"}.issubset(slices)

    correspondances = _build_poem(
        "La Nature est un temple où de vivants piliers\n"
        "Laissent parfois sortir de confuses paroles ;\n"
        "L'homme y passe à travers des forêts de symboles\n"
        "Qui l'observent avec des regards familiers.\n\n"
        "Comme l'ambre, le musc, le benjoin et l'encens,\n"
        "Les parfums, les couleurs et les sons se répondent."
    )
    c_fields = extract_lexical_fields(correspondances)
    assert any(
        {"parfum", "ambre", "musc", "benjoin", "encens"}.issubset(set(f.lemmas))
        for f in c_fields
    )


def test_open_lexical_fields_stanza_music_sea_and_night():
    stanza = _build_poem(
        "Laissé comme seul musicien\n"
        "D'une mélodie à quatre mains,\n"
        "J'entends ce leitmotiv coupable,\n"
        "Accompagner ton silence, palpable."
    )
    fields = extract_lexical_fields(stanza)
    assert fields
    top = fields[0]
    assert top.label == "Musique"
    assert {"musicien", "mélodie", "leitmotiv"}.issubset(set(top.lemmas))
    assert "palpable" not in top.lemmas
    assert "coupable" not in top.lemmas

    figs = analyze_figures(stanza, lexical_fields=fields)
    assert any(
        f.figure_type == "lexical_field" and "Musique" in f.description
        for f in figs.figures
    )

    sea = _build_poem(
        "Sur le rivage où meurt la vague blanche,\n"
        "Le vieux navire attend la marée haute,\n"
        "Les voiles tremblent sous le sel du large."
    )
    sea_fields = extract_lexical_fields(sea)
    assert sea_fields
    assert sea_fields[0].label == "Mer"
    assert {"marée", "rivage", "vague", "navire"}.issubset(set(sea_fields[0].lemmas))

    night = _build_poem(
        "La lune veille au fond du ciel obscur,\n"
        "Les étoiles pâlissent dans la nuit froide,\n"
        "Une ombre glisse sur le vieux mur."
    )
    night_fields = extract_lexical_fields(night)
    assert night_fields
    assert all(f.label != "Soleil" for f in night_fields)


def test_lexical_field_promoted_in_figures_only_when_salient():
    music = _build_poem(
        "Le violon pleure une douce mélodie,\n"
        "La harpe répond en accords argentés,\n"
        "Les notes s'envolent en symphonie\n"
        "Sur un rythme lent de chants enchantés."
    )
    figs = analyze_figures(music, lexical_fields=extract_lexical_fields(music))
    lf_figs = [f for f in figs.figures if f.figure_type == "lexical_field"]
    assert lf_figs
    assert lf_figs[0].confidence == "semantic"
    assert lf_figs[0].spans

    short = _build_poem("Le vent souffle sur la ville.")
    short_figs = analyze_figures(short, lexical_fields=extract_lexical_fields(short))
    assert not any(f.figure_type == "lexical_field" for f in short_figs.figures)


def test_find_antonyms_free_and_contextual():
    lum = find_antonyms_for_word("lumière", pos="nom", limit=20)
    assert lum.found is True
    words = {c.word.lower() for c in (lum.candidates or [])}
    assert words & {"ombre", "obscurité", "nuit"}
    assert "lumière" not in words

    # Expansion par thésaurus / axes polaires sur un mot absent d'antonyms_fr.dat
    ten = find_antonyms_for_word("ténébreux", pos="adjectif", limit=20)
    assert ten.found is True
    assert ten.candidates

    verse = _build_poem("Dans la lumière du matin").stanzas[0].verses[0]
    ctx = find_antonyms(verse, token_index=3, limit=15)
    assert ctx.original_word == "lumière"
    assert ctx.candidates
    ctx_words = {c.word.lower() for c in ctx.candidates}
    assert ctx_words & {"ombre", "obscurité", "nuit"}


def test_find_lexical_field_for_word_filters_and_rhyme():
    mer = find_lexical_field_for_word("mer", pos="nom", limit=30)
    assert mer.found is True
    assert mer.query_rhyme_ipa is not None
    words = {c.word.lower() for c in (mer.candidates or [])}
    assert words & {"océan", "vague", "navire", "rivage", "marée", "plage"}
    assert "mer" not in words
    assert all(c.pos == "nom" for c in (mer.candidates or []))

    mer_2 = find_lexical_field_for_word("mer", pos="nom", syllables=2, limit=20)
    assert mer_2.found is True
    assert all(c.syllables == 2 for c in (mer_2.candidates or []))

    rhyme_res = find_lexical_field_for_word(
        "mer", pos="nom", require_same_rhyme=True, limit=20
    )
    assert rhyme_res.found is True
    assert all(c.keeps_rhyme is True for c in (rhyme_res.candidates or []))
