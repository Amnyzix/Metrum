from metrum.analysis.form import IssueCategory, IssueSeverity, analyze_form
from metrum.analysis.rhymes import analyze_rhymes
from metrum.core.models import (
    GrammaticalCategory,
    Poem,
    Prononciation,
    Stanza,
    SyllableMode,
    Token,
    Verse,
    VerseSyllables,
)


def _make_poem_from_spec(
    stanzas_spec: list[list[tuple[str, str, int]]],
) -> tuple[Poem, list[VerseSyllables]]:
    """Construit un ``Poem`` synthétique à partir de ``(mot_rime, phon, nb_syll)``."""
    stanzas: list[Stanza] = []
    sylls: list[VerseSyllables] = []
    verse_idx = 1
    line_no = 1

    for s_idx, verses_spec in enumerate(stanzas_spec, start=1):
        verses: list[Verse] = []
        for word, phon, nb_syll in verses_spec:
            tok = Token(
                token=word,
                index=1,
                pos=GrammaticalCategory.NOUN,
                lemma=word,
                prononciations=[
                    Prononciation(ortho=word, phon=phon, syll=phon, nb_syll=nb_syll)
                ],
            )
            verses.append(
                Verse(
                    index=verse_idx,
                    text=word,
                    tokens=[tok],
                    line_number=line_no,
                )
            )
            sylls.append(
                VerseSyllables(
                    nb_syll=nb_syll,
                    nb_unknown=0,
                    mode=SyllableMode.METRIC,
                    token_syllables=[nb_syll],
                )
            )
            verse_idx += 1
            line_no += 1
        stanzas.append(Stanza(index=s_idx, verses=verses))
        line_no += 1  # ligne vide entre strophes

    return Poem(source_text="", stanzas=stanzas), sylls


def _french_sonnet_spec() -> list[list[tuple[str, str, int]]]:
    # ABBA ABBA CCD EDE alterné : A(F)=ose, B(M)=ir, C(F)=ale, D(M)=on, E(F)=ie
    return [
        [
            ("rose", "Roz", 12),
            ("soupir", "supiR", 12),
            ("plaisir", "plEziR", 12),
            ("pose", "poz", 12),
        ],
        [
            ("chose", "Soz", 12),
            ("choisir", "SwaziR", 12),
            ("saisir", "sEziR", 12),
            ("close", "kloz", 12),
        ],
        [
            ("pâle", "pal", 12),
            ("ovale", "oval", 12),
            ("saison", "sEz§", 12),
        ],
        [
            ("vie", "vi", 12),
            ("horizon", "oRiz§", 12),
            ("pluie", "pl8i", 12),
        ],
    ]


def test_empty_poem():
    poem = Poem(source_text="", stanzas=[])
    rhymes = analyze_rhymes(poem)
    res = analyze_form(poem, rhymes, [], target_form="sonnet", target_meter=12)
    assert res.total_verses == 0
    assert res.detected_form_label == "Aucun vers"
    assert res.is_valid is False
    assert res.issues == []
    assert res.expected_syllables_by_line == {}


def test_haiku_detection_and_validation():
    poem, sylls = _make_poem_from_spec(
        [[("matin", "mat5", 5), ("lumière", "lymjER", 7), ("silence", "sil@s", 5)]]
    )
    rhymes = analyze_rhymes(poem)
    res = analyze_form(poem, rhymes, sylls, target_form="haiku")
    assert res.detected_form_id == "haiku"
    assert res.detected_form_label == "Haïku"
    assert res.detected_meter_label == "5–7–5"
    assert res.is_valid is True
    assert res.issues == []
    assert res.expected_syllables_by_line == {1: 5, 2: 7, 3: 5}


def test_haiku_syllable_and_extra_verse_errors():
    poem, sylls = _make_poem_from_spec(
        [
            [
                ("matin", "mat5", 6),
                ("lumière", "lymjER", 7),
                ("silence", "sil@s", 5),
                ("vent", "v@", 4),
            ]
        ]
    )
    rhymes = analyze_rhymes(poem)
    res = analyze_form(poem, rhymes, sylls, target_form="haiku")
    assert res.is_valid is False
    assert any(
        i.category == IssueCategory.STRUCTURE and "1 vers en trop" in i.message
        for i in res.issues
    )
    assert any(
        i.category == IssueCategory.METER
        and i.verse_index == 1
        and "6 syllabes au lieu de 5" in i.message
        for i in res.issues
    )


def test_tanka_single_and_split_stanzas():
    for spec in (
        [
            [
                ("a", "a", 5),
                ("b", "b", 7),
                ("c", "c", 5),
                ("d", "d", 7),
                ("e", "e", 7),
            ]
        ],
        [
            [("a", "a", 5), ("b", "b", 7), ("c", "c", 5)],
            [("d", "d", 7), ("e", "e", 7)],
        ],
    ):
        poem, sylls = _make_poem_from_spec(spec)
        rhymes = analyze_rhymes(poem)
        res = analyze_form(poem, rhymes, sylls, target_form="tanka")
        assert res.detected_form_id == "tanka"
        assert res.is_valid is True


def test_classic_french_and_italian_sonnets():
    fr_poem, fr_sylls = _make_poem_from_spec(_french_sonnet_spec())
    fr_rhymes = analyze_rhymes(fr_poem)
    fr_res = analyze_form(
        fr_poem, fr_rhymes, fr_sylls, target_form="sonnet", target_meter=12
    )
    assert fr_res.detected_form_id == "sonnet"
    assert fr_res.detected_form_label == "Sonnet classique (français)"
    assert fr_res.is_valid is True
    assert all(i.severity != IssueSeverity.ERROR for i in fr_res.issues)

    # Sonnet italien : CCD EED
    it_spec = _french_sonnet_spec()
    it_spec[3] = [
        ("vie", "vi", 12),
        ("pluie", "pl8i", 12),
        ("horizon", "oRiz§", 12),
    ]
    it_poem, it_sylls = _make_poem_from_spec(it_spec)
    it_rhymes = analyze_rhymes(it_poem)
    it_res = analyze_form(
        it_poem, it_rhymes, it_sylls, target_form="sonnet", target_meter=12
    )
    assert it_res.detected_form_label == "Sonnet classique (italien)"
    assert it_res.is_valid is True


def test_sonnet_alexandrin_extra_verse_in_stanza_2_and_bad_meter():
    spec = _french_sonnet_spec()
    # Ajoute un vers en trop à la strophe 2 et passe un vers à 11 syllabes
    spec[1].append(("matin", "mat5", 12))
    spec[0][1] = ("soupir", "supiR", 11)
    poem, sylls = _make_poem_from_spec(spec)
    rhymes = analyze_rhymes(poem)
    res = analyze_form(poem, rhymes, sylls, target_form="sonnet", target_meter=12)

    assert res.is_valid is False
    assert any(
        i.category == IssueCategory.STRUCTURE
        and i.stanza_index == 2
        and "1 vers en trop" in i.message
        and "5 au lieu de 4" in i.message
        for i in res.issues
    )
    assert any(
        i.category == IssueCategory.METER
        and i.verse_index == 2
        and "11 syllabes au lieu de 12" in i.message
        for i in res.issues
    )


def test_sonnet_libre_vs_classic_and_gender_warning():
    spec = _french_sonnet_spec()
    # Remplace ABBA ABBA par ABAB CDCD (accepté en sonnet libre, refusé en classique)
    # et garde toutes les rimes masculines -> WARNING sur alternance des genres
    spec[0] = [
        ("soir", "swaR", 12),
        ("matin", "mat5", 12),
        ("noir", "nwaR", 12),
        ("destin", "dEst5", 12),
    ]
    poem, sylls = _make_poem_from_spec(spec)
    rhymes = analyze_rhymes(poem)

    classic = analyze_form(poem, rhymes, sylls, target_form="sonnet", target_meter=12)
    assert classic.is_valid is False
    assert any(i.category == IssueCategory.RHYME for i in classic.issues)
    assert any(
        i.category == IssueCategory.GENDER and i.severity == IssueSeverity.WARNING
        for i in classic.issues
    )

    libre = analyze_form(
        poem, rhymes, sylls, target_form="sonnet_libre", target_meter=12
    )
    assert libre.is_valid is True
    assert libre.detected_form_id == "sonnet_libre"


def test_quatrains_distiques_and_free_with_meter():
    # Quatrain régulier ABAB
    q_poem, q_sylls = _make_poem_from_spec(
        [
            [
                ("jour", "ZuR", 8),
                ("nuit", "n8i", 8),
                ("amour", "amuR", 8),
                ("bruit", "bR8i", 8),
            ]
        ]
    )
    q_res = analyze_form(
        q_poem, analyze_rhymes(q_poem), q_sylls, target_form="quatrains"
    )
    assert q_res.detected_form_label == "Quatrain"
    assert q_res.is_valid is True

    # Distique
    d_poem, d_sylls = _make_poem_from_spec(
        [[("soleil", "solEj", 12), ("sommeil", "somEj", 12)]]
    )
    d_res = analyze_form(
        d_poem,
        analyze_rhymes(d_poem),
        d_sylls,
        target_form="distiques",
        target_meter=12,
    )
    assert d_res.detected_form_label == "Distique"
    assert d_res.is_valid is True

    # Poème libre avec mètre octosyllabe imposé
    f_poem, f_sylls = _make_poem_from_spec(
        [[("a", "a", 8), ("b", "b", 9), ("c", "c", 8)]]
    )
    f_res = analyze_form(
        f_poem, analyze_rhymes(f_poem), f_sylls, target_form="libre", target_meter=8
    )
    assert f_res.is_active_target is True
    assert f_res.is_valid is False
    assert len(f_res.issues) == 1
    assert f_res.issues[0].verse_index == 2


def test_analyze_form_hiatus_metric_oral_and_haiku():
    from metrum.core.parser import PoemParser
    from metrum.core.phonetics import enrich_poem_phonetics
    from metrum.core.prosody import count_verse_syllables
    from metrum.core.tokenizer import tokenize_poem

    poem = PoemParser.parse("Tu as vu la nuit")
    tokenize_poem(poem)
    enrich_poem_phonetics(poem)
    rhymes = analyze_rhymes(poem)

    metric_sylls = [
        count_verse_syllables(v, mode=SyllableMode.METRIC)
        for s in poem.stanzas
        for v in s.verses
    ]
    oral_sylls = [
        count_verse_syllables(v, mode=SyllableMode.ORAL)
        for s in poem.stanzas
        for v in s.verses
    ]

    free_res = analyze_form(
        poem,
        rhymes,
        metric_sylls,
        target_form="libre",
        syllable_mode=SyllableMode.METRIC,
    )
    assert len(free_res.hiatuses) == 1
    assert free_res.hiatuses[0].left_word == "Tu"
    assert free_res.hiatuses[0].right_word == "as"
    assert free_res.issues == []

    target_res = analyze_form(
        poem,
        rhymes,
        metric_sylls,
        target_form="libre",
        target_meter=5,
        syllable_mode=SyllableMode.METRIC,
    )
    assert target_res.is_valid is True
    assert any(
        i.category == IssueCategory.HIATUS
        and i.severity == IssueSeverity.WARNING
        and i.start == 0
        and i.end == 5
        for i in target_res.issues
    )

    oral_res = analyze_form(
        poem,
        rhymes,
        oral_sylls,
        target_form="libre",
        target_meter=5,
        syllable_mode=SyllableMode.ORAL,
    )
    assert oral_res.hiatuses == []
    assert not any(i.category == IssueCategory.HIATUS for i in oral_res.issues)

    haiku_res = analyze_form(
        poem,
        rhymes,
        metric_sylls,
        target_form="haiku",
        syllable_mode=SyllableMode.METRIC,
    )
    assert not any(i.category == IssueCategory.HIATUS for i in haiku_res.issues)


def test_form_analyzer_caesura_warnings_and_free_mode():
    from metrum.core.parser import PoemParser
    from metrum.core.phonetics import enrich_poem_phonetics
    from metrum.core.prosody import count_verse_syllables
    from metrum.core.tokenizer import tokenize_poem

    poem = PoemParser.parse(
        "La Nature est un temple où de vivants piliers\n"
        "Il regarde la merveilleuse aurore d'or\n"
        "Sur le vieux pont de bois chante le vent"
    )
    tokenize_poem(poem)
    enrich_poem_phonetics(poem)
    rhymes = analyze_rhymes(poem)
    metric_sylls = [
        count_verse_syllables(v, SyllableMode.METRIC)
        for s in poem.stanzas
        for v in s.verses
    ]

    free_res = analyze_form(
        poem, rhymes, metric_sylls, syllable_mode=SyllableMode.METRIC
    )
    assert len(free_res.caesuras) == 3
    assert free_res.caesuras[0].is_valid is True
    assert free_res.caesuras[1].is_valid is False
    assert free_res.caesuras[1].status == "mid_word"
    assert free_res.caesuras[2].is_valid is True
    assert free_res.issues == []

    target_res = analyze_form(
        poem,
        rhymes,
        metric_sylls,
        target_form="libre",
        target_meter=12,
        syllable_mode=SyllableMode.METRIC,
    )
    assert any(
        i.category == IssueCategory.CAESURA
        and i.severity == IssueSeverity.WARNING
        and i.line_number == 2
        and "merveilleuse" in i.message
        for i in target_res.issues
    )
