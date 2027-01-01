from metrum.analysis.figures import FigureCategory, analyze_figures, load_antonyms
from metrum.core.models import Poem
from metrum.core.parser import PoemParser
from metrum.core.phonetics import enrich_poem_phonetics
from metrum.core.tokenizer import tokenize_poem


def _analyze_text(text: str, *, tolerant: bool = True):
    poem = PoemParser.parse(text)
    tokenize_poem(poem)
    enrich_poem_phonetics(poem)
    return analyze_figures(poem, tolerant=tolerant)


def test_empty_poem():
    poem = Poem(source_text="", stanzas=[])
    res = analyze_figures(poem)
    assert res.figures == []
    assert res.counts_by_category == {
        FigureCategory.SOUND.value: 0,
        FigureCategory.REPETITION.value: 0,
        FigureCategory.IMAGERY.value: 0,
    }


def test_load_antonyms_from_dat_and_missing_file(tmp_path):
    antonyms = load_antonyms()
    assert "nuit" in antonyms["jour"]
    assert "jour" in antonyms["nuit"]
    assert "obscurité" in antonyms["clarté"]
    assert "clarté" in antonyms["obscurité"]
    assert load_antonyms(tmp_path / "missing.dat") == {}


def test_alliteration_and_no_noise_on_demain_des_laube():
    racine = _analyze_text("Pour qui sont ces serpents qui sifflent sur vos têtes ?")
    assert any(
        f.figure_type == "alliteration" and "[s]" in f.description
        for f in racine.figures
    )

    hugo = _analyze_text(
        "Demain, dès l'aube, à l'heure où blanchit la campagne,\n"
        "Je partirai. Vois-tu, je sais que tu m'attends.\n"
        "J'irai par la forêt, j'irai par la montagne.\n"
        "Je ne puis demeurer loin de toi plus longtemps."
    )
    assert not any(
        f.figure_type == "assonance" for f in hugo.figures
    )


def test_assonance_polyptoton_and_no_homograph_antithesis():
    res = _analyze_text(
        "Tout m'afflige et me nuit et conspire à me nuire.\n"
        "Cette obscure clarté qui tombe des étoiles."
    )
    assert any(
        f.figure_type == "assonance"
        and "[i]" in f.description
        and f.verse_indexes == [1]
        for f in res.figures
    )
    assert any(
        f.figure_type == "polyptoton"
        and "nuire" in f.description
        and f.verse_indexes == [1]
        for f in res.figures
    )
    assert any(
        f.figure_type == "oxymoron"
        and f.verse_indexes == [2]
        and "obscure clarté" in f.excerpt
        for f in res.figures
    )
    # Le verbe "nuit" (lemme "nuire") ne doit pas déclencher d'antithèse avec "clarté".
    assert not any(
        f.figure_type == "antithesis" and f.verse_indexes == [1, 2]
        for f in res.figures
    )


def test_anaphora_epiphora_anadiplosis_epanadiplosis():
    anaphora_res = _analyze_text(
        "J'ai rêvé de la mer,\n"
        "J'ai rêvé de la nuit,\n"
        "\n"
        "Je marche dans le vent,\n"
        "Je marche sous la pluie."
    )
    assert any(
        f.figure_type == "anaphora" and f.verse_indexes == [1, 2]
        for f in anaphora_res.figures
    )
    assert any(
        f.figure_type == "anaphora" and f.verse_indexes == [3, 4]
        for f in anaphora_res.figures
    )

    stanza_anaphora = _analyze_text(
        "Quand la nuit descend sur la plaine,\n"
        "Les oiseaux s'endorment.\n"
        "\n"
        "Quand la nuit s'éteint sur le mont,\n"
        "Le jour se réveille."
    )
    assert any(
        f.figure_type == "anaphora" and f.verse_indexes == [1, 3]
        for f in stanza_anaphora.figures
    )

    epiphora_res = _analyze_text(
        "Je cherche mon étoile\n"
        "Je poursuis mon étoile"
    )
    assert any(f.figure_type == "epiphora" for f in epiphora_res.figures)

    anadiplosis_res = _analyze_text(
        "Dans le jardin fleurit une rose\n"
        "Rose qui tremble au vent du matin"
    )
    assert any(f.figure_type == "anadiplosis" for f in anadiplosis_res.figures)

    epanadiplosis_res = _analyze_text("Rêver de toi toujours pour encore rêver")
    assert any(
        f.figure_type == "epanadiplosis" for f in epanadiplosis_res.figures
    )


def test_polysyndeton_and_enumeration():
    poly_res = _analyze_text("Et la nuit et le vent et la mer et le ciel")
    assert any(f.figure_type == "polysyndeton" for f in poly_res.figures)

    enum_res = _analyze_text("Comme l'ambre, le musc, le benjoin et l'encens,")
    enum_figs = [f for f in enum_res.figures if f.figure_type == "enumeration"]
    assert enum_figs
    assert "4 noms" in enum_figs[0].description
    assert "ambre" in enum_figs[0].excerpt
    assert "encens" in enum_figs[0].excerpt


def test_simile_and_antithesis():
    res = _analyze_text(
        "Vaste comme la nuit et comme la clarté,\n"
        "Tel un navire errant sur les vagues amères."
    )
    similes = [f for f in res.figures if f.figure_type == "simile"]
    assert [s.verse_indexes for s in similes] == [[1], [2]]
    assert any(
        f.figure_type == "antithesis" and f.verse_indexes == [1]
        for f in res.figures
    )


def test_semantic_oxymoron_at_distance():
    res = _analyze_text("Dans la claire et douce obscurité")
    oxymorons = [f for f in res.figures if f.figure_type == "oxymoron"]
    assert any(
        "claire" in f.description
        and "obscurité" in f.description
        and f.confidence == "semantic"
        for f in oxymorons
    )
    assert not any(
        "douce" in f.description and "obscurité" in f.description for f in oxymorons
    )


def test_semantic_personification_and_metaphor():
    res = _analyze_text("La ville s'endort, un manteau de brume sur les épaules,")
    assert any(
        f.figure_type == "personification"
        and "ville" in f.description
        and "endort" in f.description
        and f.confidence == "semantic"
        for f in res.figures
    )
    assert any(
        f.figure_type == "metaphor"
        and "manteau" in f.description
        and "brume" in f.description
        and f.confidence == "semantic"
        for f in res.figures
    )


def test_no_false_positive_personification_or_metaphor():
    birds = _analyze_text("Les oiseaux chantent dans la grande forêt")
    assert not any(
        f.figure_type in ("personification", "metaphor") for f in birds.figures
    )

    literal = _analyze_text("Un manteau de laine sur un mur de pierre")
    assert not any(
        f.figure_type in ("personification", "metaphor") for f in literal.figures
    )


def _span_slices(text: str, fig) -> list[str]:
    lines = text.split("\n")
    return [lines[sp.line_number - 1][sp.start : sp.end] for sp in fig.spans]


def test_figure_spans_oxymoron_personification_and_metaphor():
    oxy_text = "Dans la claire et douce obscurité"
    oxy_res = _analyze_text(oxy_text)
    oxy = next(
        f
        for f in oxy_res.figures
        if f.figure_type == "oxymoron" and "claire" in f.description
    )
    assert _span_slices(oxy_text, oxy) == ["claire", "obscurité"]

    pm_text = "La ville s'endort, un manteau de brume sur les épaules,"
    pm_res = _analyze_text(pm_text)
    pers = next(f for f in pm_res.figures if f.figure_type == "personification")
    meta = next(f for f in pm_res.figures if f.figure_type == "metaphor")
    assert _span_slices(pm_text, pers) == ["ville", "endort"]
    assert _span_slices(pm_text, meta) == ["manteau", "brume"]


def test_figure_spans_alliteration_anaphora_and_indentation():
    sound_text = "Pour qui sont ces serpents qui sifflent sur vos têtes ?"
    sound_res = _analyze_text(sound_text)
    allit = next(
        f
        for f in sound_res.figures
        if f.figure_type == "alliteration" and "[s]" in f.description
    )
    slices = [s.lower() for s in _span_slices(sound_text, allit)]
    assert slices == ["s", "c", "s", "s", "s"]

    anaphora_text = "J'ai rêvé de la mer,\nJ'ai rêvé de la nuit,"
    anaphora_res = _analyze_text(anaphora_text)
    anaphora = next(f for f in anaphora_res.figures if f.figure_type == "anaphora")
    assert [(sp.line_number, _span_slices(anaphora_text, anaphora)[i])
            for i, sp in enumerate(anaphora.spans)] == [
        (1, "J'ai rêvé de la"),
        (2, "J'ai rêvé de la"),
    ]

    indented = "  Cette obscure clarté qui tombe des étoiles."
    indented_res = _analyze_text(indented)
    oxy = next(f for f in indented_res.figures if f.figure_type == "oxymoron")
    assert _span_slices(indented, oxy) == ["obscure", "clarté"]
    assert oxy.spans[0].start == indented.index("obscure")
