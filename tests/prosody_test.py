import pytest

from metrum.core.models import SyllableMode
from metrum.core.parser import PoemParser
from metrum.core.phonetics import enrich_poem_phonetics
from metrum.core.prosody import count_verse_syllables, detect_verse_hiatus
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
