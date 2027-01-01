import pytest

from metrum.core.models import GrammaticalCategory, Prononciation, Token
from metrum.core.phonetics import (
    get_best_prononciation,
    get_prononciations,
    lexique_to_ipa,
)


def _tok(
    text: str,
    pos: GrammaticalCategory,
    lemma: str | None = None,
    feats: dict[str, str] | None = None,
) -> Token:
    return Token(
        token=text,
        index=1,
        pos=pos,
        lemma=lemma,
        feats=feats or {},
    )


def test_punctuation_returns_empty():
    assert get_prononciations(_tok(".", GrammaticalCategory.PUNCT, ".")) == []


@pytest.mark.parametrize(
    ("text", "pos", "lemma", "expected_phon"),
    [
        ("les", GrammaticalCategory.DET, "le", "le"),
        ("de", GrammaticalCategory.ADP, "de", "d°"),
        ("mon", GrammaticalCategory.DET, "son", "m§"),
        ("ont", GrammaticalCategory.VERB, "avoir", "§"),
        ("plus", GrammaticalCategory.ADV, "plus", "ply"),
        ("un", GrammaticalCategory.DET, "un", "1"),
        ("peu", GrammaticalCategory.NOUN, "peu", "p2"),
        ("que", GrammaticalCategory.SCONJ, "que", "k°"),
        ("tout", GrammaticalCategory.ADJ, "tout", "tu"),
        ("autres", GrammaticalCategory.PRON, "autre", "otR"),
        ("elles", GrammaticalCategory.PRON, "lui", "El"),
        ("trois", GrammaticalCategory.NUM, "trois", "tRwa"),
    ],
)
def test_unambiguous_words_with_divergent_stanza_tags(
    text, pos, lemma, expected_phon
):
    result = get_prononciations(_tok(text, pos, lemma))
    assert len(result) == 1
    assert result[0].phon == expected_phon


@pytest.mark.parametrize(
    ("text", "pos", "lemma", "expected_phon"),
    [
        ("est", GrammaticalCategory.AUX, "être", "e"),
        ("est", GrammaticalCategory.NOUN, "est", "Est"),
        ("couvent", GrammaticalCategory.VERB, "couver", "kuv"),
        ("couvent", GrammaticalCategory.NOUN, "couvent", "kuv@"),
        ("as", GrammaticalCategory.AUX, "avoir", "a"),
        ("as", GrammaticalCategory.NOUN, "as", "as"),
        ("chut", GrammaticalCategory.INTJ, "chut", "Syt"),
        ("chut", GrammaticalCategory.VERB, "choir", "Sy"),
        ("plus", GrammaticalCategory.ADV, "plus", "ply"),
        ("plus", GrammaticalCategory.NOUN, "plus", "plys"),
    ],
)
def test_homographs_disambiguated_by_upos(text, pos, lemma, expected_phon):
    result = get_prononciations(_tok(text, pos, lemma))
    assert len(result) == 1
    assert result[0].phon == expected_phon


def test_fils_disambiguated_by_lemma_and_feats():
    sing_lemma = _tok(
        "fils",
        GrammaticalCategory.NOUN,
        lemma="fils",
        feats={"Number": "Sing"},
    )
    assert [p.phon for p in get_prononciations(sing_lemma)] == ["fis"]

    plur_fil = _tok(
        "fils",
        GrammaticalCategory.NOUN,
        lemma="fil",
        feats={"Number": "Plur"},
    )
    assert [p.phon for p in get_prononciations(plur_fil)] == ["fil"]

    sing_no_lemma = _tok(
        "fils",
        GrammaticalCategory.NOUN,
        lemma=None,
        feats={"Number": "Sing"},
    )
    assert [p.phon for p in get_prononciations(sing_no_lemma)] == ["fis"]

    plur_no_lemma = _tok(
        "fils",
        GrammaticalCategory.NOUN,
        lemma=None,
        feats={"Number": "Plur"},
    )
    assert [p.phon for p in get_prononciations(plur_no_lemma)] == ["fis", "fil"]


def test_convient_disambiguated_by_number_feat():
    sing = _tok(
        "convient",
        GrammaticalCategory.VERB,
        lemma=None,
        feats={"Number": "Sing"},
    )
    plur = _tok(
        "convient",
        GrammaticalCategory.VERB,
        lemma=None,
        feats={"Number": "Plur"},
    )
    assert [p.phon for p in get_prononciations(sing)] == ["k§vj5"]
    assert [p.phon for p in get_prononciations(plur)] == ["k§vi"]


@pytest.mark.parametrize(
    ("text", "pos", "lemma", "expected_phon", "expected_syll", "expected_nb_syll"),
    [
        ("Lorsqu'", GrammaticalCategory.SCONJ, "lorsque", "lORsk", "lORsk", 1),
        ("Lorsqu’", GrammaticalCategory.SCONJ, "lorsque", "lORsk", "lORsk", 1),
        ("qu'", GrammaticalCategory.SCONJ, "que", "k", "k", 0),
        ("j'", GrammaticalCategory.PRON, "moi", "Z", "Z", 0),
        ("c'", GrammaticalCategory.PRON, "ce", "s", "s", 0),
        ("m'", GrammaticalCategory.PRON, "lui", "m", "m", 0),
        ("l'", GrammaticalCategory.DET, "le", "l", "l", 0),
        ("s'", GrammaticalCategory.PRON, "soi", "s", "s", 0),
        ("d'", GrammaticalCategory.ADP, "de", "d", "d", 0),
        ("n'", GrammaticalCategory.ADV, "ne", "n", "n", 0),
        ("t'", GrammaticalCategory.PRON, "toi", "t", "t", 0),
        ("-tu", GrammaticalCategory.PRON, "toi", "ty", "ty", 1),
        ("-il", GrammaticalCategory.PRON, "lui", "il", "il", 1),
        ("-t-il", GrammaticalCategory.PRON, "lui", "til", "til", 1),
    ],
)
def test_elisions_do_not_crash(
    text, pos, lemma, expected_phon, expected_syll, expected_nb_syll
):
    result = get_prononciations(_tok(text, pos, lemma))
    assert len(result) == 1
    assert result[0].phon == expected_phon
    assert result[0].syll == expected_syll
    assert result[0].nb_syll == expected_nb_syll


def test_unknown_word_estimated_and_non_alpha_empty():
    unknown = _tok("Zorglub", GrammaticalCategory.PROPN, "Zorglub")
    prons = get_prononciations(unknown)
    assert len(prons) == 1
    assert prons[0].is_estimated is True
    assert prons[0].nb_syll == 2

    for non_word in ("12345", "###"):
        tok = _tok(non_word, GrammaticalCategory.X, non_word)
        assert get_prononciations(tok) == []
        assert get_best_prononciation(tok) is None


def test_get_best_prononciation():
    tok = _tok("fils", GrammaticalCategory.NOUN, feats={"Number": "Plur"})
    best = get_best_prononciation(tok)
    assert isinstance(best, Prononciation)
    assert best.phon == "fis"


@pytest.mark.parametrize(
    ("lexique_phon", "expected_ipa"),
    [
        ("l°", "lə"),
        ("sjEl", "sjɛl"),
        ("pORt", "pɔʁt"),
        ("p2", "pø"),
        ("f9j", "fœj"),
        ("v@", "vɑ̃"),
        ("s§bR", "sɔ̃bʁ"),
        ("l§g", "lɔ̃g"),
        ("mat5", "matɛ̃"),
        ("1", "œ̃"),
        ("n8i", "nɥi"),
        ("S@t", "ʃɑ̃t"),
        ("Z°", "ʒə"),
        ("aNo", "aɲo"),
        ("paRkiG", "paʁkiŋ"),
        ("du-s°-m@", "du-sə-mɑ̃"),
    ],
)
def test_lexique_to_ipa(lexique_phon, expected_ipa):
    assert lexique_to_ipa(lexique_phon) == expected_ipa
