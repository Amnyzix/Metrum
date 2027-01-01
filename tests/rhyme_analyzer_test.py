import pytest

from metrum.analysis.rhymes import (
    RhymeGender,
    RhymeQuality,
    StanzaRhymePattern,
    analyze_rhymes,
    classify_rhyme_quality,
    common_suffix_length,
    detect_rhyme_gender,
    detect_stanza_pattern,
    extract_rhyme_sound,
)
from metrum.core.models import GrammaticalCategory, Prononciation, Token
from metrum.core.parser import PoemParser
from metrum.core.phonetics import enrich_poem_phonetics
from metrum.core.tokenizer import tokenize_poem


def _build_enriched_poem(text: str):
    poem = PoemParser.parse(text)
    tokenize_poem(poem)
    enrich_poem_phonetics(poem)
    return poem


@pytest.mark.parametrize(
    ("phon", "expected"),
    [
        ("f5", "5"),
        ("faR@dOl", "Ol"),
        ("s§bR", "§bR"),
        ("l°", "°"),
        ("l", None),
        ("", None),
    ],
)
def test_extract_rhyme_sound(phon, expected):
    assert extract_rhyme_sound(phon) == expected


@pytest.mark.parametrize(
    ("word", "pos", "phon", "expected"),
    [
        ("fin", GrammaticalCategory.NOUN, "f5", RhymeGender.MASCULINE),
        ("farandole", GrammaticalCategory.NOUN, "faR@dOl", RhymeGender.FEMININE),
        ("Mages", GrammaticalCategory.PROPN, "maZ", RhymeGender.FEMININE),
        ("les", GrammaticalCategory.DET, "le", RhymeGender.MASCULINE),
        ("disparaissent", GrammaticalCategory.VERB, "dispaREs", RhymeGender.FEMININE),
        ("vent", GrammaticalCategory.NOUN, "v@", RhymeGender.MASCULINE),
        ("vie", GrammaticalCategory.NOUN, "vi", RhymeGender.FEMININE),
        ("clarté", GrammaticalCategory.NOUN, "klaRte", RhymeGender.MASCULINE),
    ],
)
def test_detect_rhyme_gender(word, pos, phon, expected):
    tok = Token(token=word, index=1, pos=pos, lemma=word.lower())
    pron = Prononciation(ortho=word.lower(), phon=phon, syll=phon, nb_syll=1)
    assert detect_rhyme_gender(tok, pron) == expected


def test_rhyme_quality_and_identical_words():
    assert classify_rhyme_quality(common_suffix_length(["fini", "paRti"])) == (
        RhymeQuality.POOR
    )
    assert classify_rhyme_quality(common_suffix_length(["vizaZ", "maZ"])) == (
        RhymeQuality.SUFFICIENT
    )
    assert classify_rhyme_quality(common_suffix_length(["s§bR", "§bR"])) == (
        RhymeQuality.RICH
    )

    poem = _build_enriched_poem("Je chante l'amour\nEt toujours l'amour")
    analysis = analyze_rhymes(poem)
    assert analysis.scheme == "AA"
    assert analysis.groups[0].has_identical_words is True


def test_stanza_patterns():
    assert detect_stanza_pattern("AABB") == StanzaRhymePattern.COUPLET
    assert detect_stanza_pattern("ABAB") == StanzaRhymePattern.ALTERNATING
    assert detect_stanza_pattern("ABBA") == StanzaRhymePattern.ENCLOSED
    assert detect_stanza_pattern("AAA") == StanzaRhymePattern.MONORHYME
    assert detect_stanza_pattern("-A-A") == StanzaRhymePattern.OTHER
    assert detect_stanza_pattern("ABCA") == StanzaRhymePattern.OTHER


def test_abab_demain_des_laube():
    text = (
        "Demain, dès l'aube, à l'heure où blanchit la campagne\n"
        "Je partirai. Vois-tu, je sais que tu m'attends.\n"
        "J'irai par la forêt, j'irai par la montagne.\n"
        "Je ne puis demeurer loin de toi plus longtemps."
    )
    analysis = analyze_rhymes(_build_enriched_poem(text))
    assert analysis.scheme == "ABAB"
    assert analysis.stanza_patterns == [StanzaRhymePattern.ALTERNATING]
    assert analysis.groups[0].genders == {RhymeGender.FEMININE}
    assert analysis.groups[1].genders == {RhymeGender.MASCULINE}


def test_abba_correspondances():
    text_abba = (
        "Le ciel est sombre\n"
        "La mer s'enfuit\n"
        "Au fond de la nuit\n"
        "Comme une ombre"
    )
    analysis = analyze_rhymes(_build_enriched_poem(text_abba))
    assert analysis.scheme == "ABBA"
    assert analysis.stanza_patterns == [StanzaRhymePattern.ENCLOSED]
    assert analysis.groups[0].quality == RhymeQuality.RICH


def test_sonnet_cross_stanza_scheme():
    sonnet = (
        "Je vois un beau matin\n"
        "Qui brille sur la mer\n"
        "Sous un ciel doux et clair\n"
        "Loin du cruel destin\n\n"
        "Il suit son long chemin\n"
        "Dans un silence amer\n"
        "Malgré le vent d'hiver\n"
        "Et garde en main son pain\n\n"
        "La nuit porte la lune\n"
        "Et cache une eau très brune\n"
        "Où dort la rose rouge\n\n"
        "Au loin la vague court\n"
        "Rien dans l'ombre ne bouge\n"
        "Avant le nouveau jour"
    )
    analysis = analyze_rhymes(_build_enriched_poem(sonnet))
    assert analysis.scheme == "ABBA ABBA CCD EDE"


def test_orphans_and_unknown_word():
    text = (
        "L'amour se vit sans fin\n"
        "Aussi rythmé qu'une farandole\n"
        "Voilà que mes pensées disparaissent\n"
        "Comme un oiseau qui s'envole.\n"
        "C'est quand je vois son visage\n"
        "Que le mien s'illumine\n"
        "Comme l'étoile des Rois Mages\n"
        "Elle m'aide et me guide.\n"
        "Vers une vie meilleure,\n"
        "Où l'amour triomphe\n"
        "Au paradis du bonheur\n"
        "Où fleurissent les étoiles du romphes\n"
        "Et s'effacent les pleurs."
    )
    analysis = analyze_rhymes(_build_enriched_poem(text))
    assert analysis.scheme == "-A-AB-B-CDCDC"
    assert analysis.stanza_patterns == [StanzaRhymePattern.OTHER]
    assert [g.sound for g in analysis.groups] == ["Ol", "aZ", "9R", "§f"]
    assert analysis.groups[2].genders == {
        RhymeGender.FEMININE,
        RhymeGender.MASCULINE,
    }


def test_tolerant_vs_strict_matching():
    text_nasal = "Le fil du brin\nLe ton du brun"
    poem_nasal = _build_enriched_poem(text_nasal)
    assert analyze_rhymes(poem_nasal, tolerant=True).scheme == "AA"
    assert analyze_rhymes(poem_nasal, tolerant=False).scheme == "--"

    text_o = "Une farandole\nUn petit rôle"
    poem_o = _build_enriched_poem(text_o)
    assert analyze_rhymes(poem_o, tolerant=True).scheme == "AA"
    assert analyze_rhymes(poem_o, tolerant=False).scheme == "--"
