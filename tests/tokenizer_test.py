from metrum.core.models import GrammaticalCategory, Poem
from metrum.core.parser import PoemParser
from metrum.core.tokenizer import tokenize, tokenize_poem


def test_tokenize_words():
    tokens = tokenize("Toi qui oubliais le monde autour")

    assert [token.token for token in tokens] == [
        "Toi",
        "qui",
        "oubliais",
        "le",
        "monde",
        "autour",
    ]
    assert [token.pos for token in tokens] == [
        GrammaticalCategory.PRON,
        GrammaticalCategory.PRON,
        GrammaticalCategory.VERB,
        GrammaticalCategory.DET,
        GrammaticalCategory.NOUN,
        GrammaticalCategory.ADV,
    ]
    assert [token.lemma for token in tokens] == [
        "toi",
        "qui",
        "oublier",
        "le",
        "monde",
        "autour",
    ]


def test_tokenize_punctuation():
    tokens = tokenize(", ? . : ; ... !")

    assert [token.token for token in tokens] == [",", "?", ".", ":", ";", "...", "!"]
    assert all(token.pos == GrammaticalCategory.PUNCT for token in tokens)


def test_tokenize_hyphen():
    tokens = tokenize("arc-en-ciel")

    assert [token.token for token in tokens] == ["arc-en-ciel"]
    assert tokens[0].lemma == "arc-en-ciel"


def test_tokenize_empty_verse():
    assert tokenize("") == []


def test_tokenize_elision():
    tokens = tokenize("Lorsqu'elles chantaient doucement.")

    assert [token.token for token in tokens] == [
        "Lorsqu'",
        "elles",
        "chantaient",
        "doucement",
        ".",
    ]
    assert [token.pos for token in tokens] == [
        GrammaticalCategory.SCONJ,
        GrammaticalCategory.PRON,
        GrammaticalCategory.VERB,
        GrammaticalCategory.ADV,
        GrammaticalCategory.PUNCT,
    ]
    assert [token.lemma for token in tokens] == [
        "lorsque",
        "lui",
        "chanter",
        "doucement",
        ".",
    ]


def test_tokenize_multiple_spaces():
    tokens = tokenize("Me manquent  ces moments")

    assert [token.token for token in tokens] == ["Me", "manquent", "ces", "moments"]
    assert all(token.token.strip() != "" for token in tokens)


def test_token_indexes():
    tokens = tokenize("Les oiseaux chantaient doucement.")

    assert [token.index for token in tokens] == [1, 2, 3, 4, 5]


def test_tokenize_grammatical_categories():
    tokens = tokenize("Les oiseaux chantaient doucement.")

    expected = [
        (GrammaticalCategory.DET, "le"),
        (GrammaticalCategory.NOUN, "oiseau"),
        (GrammaticalCategory.VERB, "chanter"),
        (GrammaticalCategory.ADV, "doucement"),
        (GrammaticalCategory.PUNCT, "."),
    ]

    assert [(token.pos, token.lemma) for token in tokens] == expected


def test_tokenize_preserves_original_tokens():
    verse = "Les oiseaux chantaient doucement."
    tokens = tokenize(verse)

    assert "".join(token.token for token in tokens) != verse
    assert [token.token for token in tokens] == [
        "Les",
        "oiseaux",
        "chantaient",
        "doucement",
        ".",
    ]


def test_tokenize_contraction_mwt():
    tokens = tokenize("Les poules du couvent")

    assert [token.token for token in tokens] == ["Les", "poules", "du", "couvent"]
    assert tokens[2].pos == GrammaticalCategory.DET
    assert tokens[2].lemma == "du"


def test_tokenize_poem_whole_poem():
    text = (
        "Le ciel est sombre\n"
        "La nuit est longue\n\n"
        "Le vent souffle\n"
        "Les feuilles tombent"
    )
    poem = PoemParser.parse(text)
    tokenize_poem(poem)

    assert len(poem.stanzas) == 2
    assert [
        [token.token for token in verse.tokens]
        for stanza in poem.stanzas
        for verse in stanza.verses
    ] == [
        ["Le", "ciel", "est", "sombre"],
        ["La", "nuit", "est", "longue"],
        ["Le", "vent", "souffle"],
        ["Les", "feuilles", "tombent"],
    ]
    for stanza in poem.stanzas:
        for verse in stanza.verses:
            assert [tok.index for tok in verse.tokens] == list(
                range(1, len(verse.tokens) + 1)
            )


def test_tokenize_empty_poem():
    poem = Poem(source_text="", stanzas=[], title=None)
    result = tokenize_poem(poem)
    assert result.stanzas == []
