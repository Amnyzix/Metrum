import pytest

from metrum.analysis.rhymes import analyze_rhymes
from metrum.core.g2p import estimate_prononciation
from metrum.core.models import GrammaticalCategory, SyllableMode
from metrum.core.parser import PoemParser
from metrum.core.phonetics import enrich_poem_phonetics
from metrum.core.prosody import count_verse_syllables
from metrum.core.tokenizer import tokenize_poem
from metrum.rewriting import find_rhymes


@pytest.mark.parametrize(
    ("word", "pos", "expected_phon", "expected_syll"),
    [
        ("Baudelaire", GrammaticalCategory.PROPN, "bod°lER", 3),
        ("Verlaine", GrammaticalCategory.PROPN, "vERlEn", 2),
        ("Rimbaud", GrammaticalCategory.PROPN, "R5bo", 2),
        ("Ophélie", GrammaticalCategory.PROPN, "ofeli", 3),
        ("Versailles", GrammaticalCategory.PROPN, "vERsaj", 2),
        ("Brocéliande", GrammaticalCategory.PROPN, "bRoselj@d", 3),
        ("Apollinaire", GrammaticalCategory.PROPN, "apolinER", 4),
        ("Zorglub", GrammaticalCategory.PROPN, "zORglyb", 2),
        ("Orphée", GrammaticalCategory.PROPN, "ORfe", 2),
        ("Eurydice", GrammaticalCategory.PROPN, "9Ridis", 3),
    ],
)
def test_estimate_proper_nouns(word, pos, expected_phon, expected_syll):
    pron = estimate_prononciation(word, pos=pos)
    assert pron is not None
    assert pron.is_estimated is True
    assert pron.phon == expected_phon
    assert pron.nb_syll == expected_syll


@pytest.mark.parametrize(
    ("word", "pos", "expected_phon", "expected_syll"),
    [
        ("romphes", GrammaticalCategory.NOUN, "R§f", 1),
        ("naguères", GrammaticalCategory.ADV, "nagER", 2),
        ("brumeusement", GrammaticalCategory.ADV, "bRym2z°m@", 4),
        ("brumaient", GrammaticalCategory.VERB, "bRymE", 2),
        ("brument", GrammaticalCategory.VERB, "bRym", 1),
        ("luneux", GrammaticalCategory.ADJ, "lyn2", 2),
        ("nocturnales", GrammaticalCategory.ADJ, "nOktyRnal", 3),
    ],
)
def test_estimate_archaisms_and_neologisms(word, pos, expected_phon, expected_syll):
    pron = estimate_prononciation(word, pos=pos)
    assert pron is not None
    assert pron.is_estimated is True
    assert pron.phon == expected_phon
    assert pron.nb_syll == expected_syll


@pytest.mark.parametrize(
    ("word", "expected_syll"),
    [
        ("porte-lune", 2),
        ("brise-nuit", 2),
    ],
)
def test_estimate_compounds(word, expected_syll):
    pron = estimate_prononciation(word)
    assert pron is not None
    assert pron.is_estimated is True
    assert pron.nb_syll == expected_syll
    assert "-" in pron.syll


@pytest.mark.parametrize("word", ["", "   ", "12345", "###", "zzzqxx"])
def test_estimate_unpronounceable_returns_none(word):
    assert estimate_prononciation(word) is None


def test_integration_verse_and_rhyme_with_unknown_word():
    text = (
        "Où l'amour triomphe\n"
        "Où fleurissent les étoiles du romphes"
    )
    poem = PoemParser.parse(text)
    tokenize_poem(poem)
    enrich_poem_phonetics(poem)

    sylls = [
        count_verse_syllables(v, mode=SyllableMode.METRIC)
        for s in poem.stanzas
        for v in s.verses
    ]
    assert sylls[0].nb_unknown == 0
    assert sylls[1].nb_unknown == 0
    assert sylls[1].nb_estimated == 1

    rhymes = analyze_rhymes(poem)
    assert rhymes.scheme == "AA"


def test_rhyme_dict_supports_out_of_lexicon_word():
    res = find_rhymes("Zorglub", limit=20)
    assert res.found is True
    assert res.mode == "word"
    assert res.candidates

    assert find_rhymes("zzzqxx").found is False
