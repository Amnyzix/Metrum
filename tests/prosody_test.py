import pytest

from metrum.core.models import SyllableMode
from metrum.core.parser import PoemParser
from metrum.core.phonetics import enrich_poem_phonetics
from metrum.core.prosody import (
    analyze_verse_caesura,
    count_verse_syllables,
    detect_token_dieresis,
    detect_verse_dieresis,
    detect_verse_hiatus,
)
from metrum.core.tokenizer import tokenize_poem


def _analyze_verses(text: str):
    poem = PoemParser.parse(text)
    tokenize_poem(poem)
    enrich_poem_phonetics(poem)
    return [verse for stanza in poem.stanzas for verse in stanza.verses]


@pytest.mark.parametrize(
    "line",
    [
        "La Nature est un temple où de vivants piliers",
        "Laissent parfois sortir de confuses paroles",
        "Comme de longs échos qui de loin se confondent",
        "Dans une ténébreuse et profonde unité",
        "Vaste comme la nuit et comme la clarté",
        "Les parfums, les couleurs et les sons se répondent.",
        "Demain, dès l'aube, à l'heure où blanchit la campagne",
        "Je partirai. Vois-tu, je sais que tu m'attends.",
        "J'irai par la forêt, j'irai par la montagne.",
        "Je ne puis demeurer loin de toi plus longtemps.",
    ],
)
def test_classical_alexandrins_count_twelve_syllables(line):
    verse = _analyze_verses(line)[0]
    result = count_verse_syllables(verse)
    assert result.mode == SyllableMode.METRIC
    assert result.nb_syll == 12
    assert result.nb_unknown == 0


@pytest.mark.parametrize(
    ("line", "expected_metric", "expected_oral"),
    [
        ("Aussi rythmé qu'une farandole", 9, 8),
        ("Comme l'étoile des Rois Mages", 8, 6),
        ("Elle m'aide et me guide.", 6, 5),
        ("Les roses et les lys", 6, 5),
        ("Ils chantent encore", 5, 4),
        ("Une haute colline", 6, 4),
        ("Une heure heureuse", 4, 4),
        ("Une amie fidèle", 5, 5),
        ("Et s'effacent les pleurs.", 6, 5),
    ],
)
def test_metric_vs_oral_syllable_modes(line, expected_metric, expected_oral):
    verse = _analyze_verses(line)[0]
    metric = count_verse_syllables(verse, mode=SyllableMode.METRIC)
    oral = count_verse_syllables(verse, mode=SyllableMode.ORAL)
    assert metric.nb_syll == expected_metric
    assert oral.nb_syll == expected_oral


@pytest.mark.parametrize(
    ("line", "expected_slices"),
    [
        ("Tu as vu le jour", ["Tu as"]),
        ("Où est ton cœur", ["Où est"]),
        ("Il y a des fleurs", ["y a"]),
        ("Un beau arbre", ["beau arbre"]),
        ("J'ai aimé la nuit", ["ai aimé"]),
        ("Le soir et un ange", ["et un"]),
        ("Va, écoute le vent", ["Va, écoute"]),
    ],
)
def test_detect_verse_hiatus_metric_mode(line, expected_slices):
    verse = _analyze_verses(line)[0]
    found = detect_verse_hiatus(verse, mode=SyllableMode.METRIC, raw_line=line)
    assert [line[h.start : h.end] for h in found] == expected_slices
    assert detect_verse_hiatus(verse, mode=SyllableMode.ORAL, raw_line=line) == []


@pytest.mark.parametrize(
    "line",
    [
        "Les oiseaux chantent",
        "Un ange passe",
        "Est un temple",
        "Une amie heureuse",
        "Tu hais la nuit",
        "La Nature est un temple où de vivants piliers",
        "Demain, dès l'aube, à l'heure où blanchit la campagne",
    ],
)
def test_detect_verse_hiatus_excludes_false_positives(line):
    verse = _analyze_verses(line)[0]
    assert detect_verse_hiatus(verse, mode=SyllableMode.METRIC, raw_line=line) == []


@pytest.mark.parametrize(
    ("line", "expected_meter", "expected_cut", "expected_word"),
    [
        ("La Nature est un temple où de vivants piliers", 12, 6, "temple"),
        ("Laissent parfois sortir de confuses paroles ;", 12, 6, "sortir"),
        ("L'homme y passe à travers des forêts de symboles", 12, 6, "travers"),
        ("Demain, dès l'aube, à l'heure où blanchit la campagne,", 12, 6, "heure"),
        ("Je partirai. Vois-tu, je sais que tu m'attends.", 12, 6, "-tu"),
        ("Sur le vieux pont de bois chante le vent", 10, 4, "pont"),
    ],
)
def test_analyze_verse_caesura_valid(line, expected_meter, expected_cut, expected_word):
    verse = _analyze_verses(line)[0]
    caesura = analyze_verse_caesura(verse, mode=SyllableMode.METRIC, raw_line=line)
    assert caesura is not None
    assert caesura.is_valid is True
    assert caesura.status == "valid"
    assert caesura.meter == expected_meter
    assert caesura.cut_syllable == expected_cut
    assert caesura.word == expected_word
    assert caesura.cut_char is not None
    assert line[caesura.cut_char] == " "


@pytest.mark.parametrize(
    ("line", "expected_status", "expected_word"),
    [
        ("Il regarde la merveilleuse aurore d'or", "mid_word", "merveilleuse"),
        ("L'enfant regarde la lune dans la nuit noire", "proclitic", "la"),
        ("Qui l'observent avec des regards familiers.", "proclitic", "avec"),
        ("Dans l'ombre de la terre qui dort sous le ciel", "e_muet_post_cut", "terre"),
        ("Il s'en va vers la forêt où chante l'oiseau", "mid_word", "forêt"),
    ],
)
def test_analyze_verse_caesura_faulty(line, expected_status, expected_word):
    verse = _analyze_verses(line)[0]
    caesura = analyze_verse_caesura(verse, mode=SyllableMode.METRIC, raw_line=line)
    assert caesura is not None
    assert caesura.is_valid is False
    assert caesura.status == expected_status
    assert caesura.word == expected_word


def test_analyze_verse_caesura_skips_oral_and_other_meters():
    alex = _analyze_verses("La Nature est un temple où de vivants piliers")[0]
    assert analyze_verse_caesura(alex, mode=SyllableMode.ORAL) is None

    octo = _analyze_verses("Les roses et les lys fleuris")[0]
    assert analyze_verse_caesura(octo, mode=SyllableMode.METRIC) is None


def test_detect_verse_dieresis_identifies_ambiguous_clusters_and_skips_traps():
    line = (
        "La passion d'un nuage sur le lion du ciel, "
        "un cruel oiseau roi qui brille au soleil poète d'océan."
    )
    verse = _analyze_verses(line)[0]
    found = {d.word.lower(): d for d in detect_verse_dieresis(verse, raw_line=line)}
    assert found["passion"].default_mode == "syneresis"
    assert found["nuage"].default_mode == "syneresis"
    assert found["lion"].default_mode == "syneresis"
    assert found["ciel"].default_mode == "syneresis"
    assert found["cruel"].default_mode == "dieresis"

    for trap in ("oiseau", "roi", "brille", "soleil", "poète", "océan"):
        assert trap not in found

    louer_verse = _analyze_verses("Je veux louer et crier")[0]
    l_found = {
        tok.token.lower(): detect_token_dieresis(tok)
        for tok in louer_verse.tokens
    }
    assert l_found["louer"] == ("oue", "syneresis")
    assert l_found["crier"] == ("ie", "dieresis")

    assert detect_verse_dieresis(verse, mode=SyllableMode.ORAL) == []


def test_count_verse_syllables_and_caesura_with_dieresis_override():
    line = "Dans une passion qui dévore mon âme"
    verse = _analyze_verses(line)[0]

    default_syll = count_verse_syllables(verse, mode=SyllableMode.METRIC)
    assert default_syll.nb_syll == 11

    override = {"passion": "dieresis"}
    die_syll = count_verse_syllables(
        verse, mode=SyllableMode.METRIC, dieresis_overrides=override
    )
    assert die_syll.nb_syll == 12

    caesura = analyze_verse_caesura(
        verse, die_syll, mode=SyllableMode.METRIC, raw_line=line
    )
    assert caesura is not None
    assert caesura.meter == 12
    assert caesura.cut_syllable == 6
    assert caesura.word == "passion"
    assert caesura.is_valid is True
    assert caesura.status == "valid"

    cruel_verse = _analyze_verses("Un cruel destin pèse")[0]
    assert count_verse_syllables(cruel_verse, mode=SyllableMode.METRIC).nb_syll == 6
    assert (
        count_verse_syllables(
            cruel_verse,
            mode=SyllableMode.METRIC,
            dieresis_overrides={"cruel": "syneresis"},
        ).nb_syll
        == 5
    )

    oral_syll = count_verse_syllables(
        verse, mode=SyllableMode.ORAL, dieresis_overrides=override
    )
    assert (
        oral_syll.nb_syll
        == count_verse_syllables(verse, mode=SyllableMode.ORAL).nb_syll
    )
