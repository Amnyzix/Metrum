from main import analyze_poem_file, format_analysis
from models import (
    GrammaticalCategory,
    LexicalAnalysis,
    Poem,
    PoemAnalysis,
    Prononciation,
    Stanza,
    Token,
    Verse,
)


def test_analyze_poem_file():
    analysis = analyze_poem_file("tests/poem_test.txt")

    assert len(analysis.poem.stanzas) == 2
    verses = [v for s in analysis.poem.stanzas for v in s.verses]
    assert len(verses) == 4
    assert all(verse.tokens for verse in verses)
    assert all(
        tok.prononciations
        for verse in verses
        for tok in verse.tokens
        if tok.pos != GrammaticalCategory.PUNCT
    )

    lex = analysis.lexical
    assert lex.nb_tokens == 14
    assert lex.nb_words == 14
    assert lex.nb_punctuation == 0
    assert lex.nb_distinct_words == 12


def test_format_analysis_displays_verses_phonetics_syllables_and_lexical():
    analysis = analyze_poem_file("tests/poem_test.txt")
    output = format_analysis(analysis)

    assert "=== Analyse du poème ===" in output
    assert "[Strophe 1]" in output
    assert "[Strophe 2]" in output
    assert "Le ciel est sombre" in output
    assert "lə sjɛl e sɔ̃bʁ" in output
    assert "La nuit est longue" in output
    assert "la nɥi e lɔ̃g" in output
    assert "Le vent souffle" in output
    assert "lə vɑ̃ sufl" in output
    assert "Les feuilles tombent" in output
    assert "le fœj tɔ̃b" in output
    assert "syll." in output
    assert "=== Analyse lexicale ===" in output
    assert "Tokens         : 14" in output
    assert "Mots           : 14" in output
    assert "Mots distincts : 12" in output


def test_format_analysis_marks_ambiguous_and_unknown_words():
    tokens = [
        Token(
            token="fils",
            index=1,
            pos=GrammaticalCategory.NOUN,
            lemma="fils",
            prononciations=[
                Prononciation(ortho="fils", phon="fis", syll="fis", nb_syll=1),
                Prononciation(ortho="fils", phon="fil", syll="fil", nb_syll=1),
            ],
        ),
        Token(
            token="Zorglub",
            index=2,
            pos=GrammaticalCategory.PROPN,
            lemma="Zorglub",
            prononciations=[],
        ),
        Token(token=".", index=3, pos=GrammaticalCategory.PUNCT, lemma="."),
    ]
    poem = Poem(
        source_text="fils Zorglub.",
        stanzas=[
            Stanza(
                index=1,
                verses=[Verse(index=1, text="fils Zorglub.", tokens=tokens)],
            )
        ],
    )
    lexical = LexicalAnalysis(
        nb_tokens=3,
        nb_words=2,
        nb_punctuation=1,
        nb_distinct_words=2,
        word_freq={"fils": 1, "zorglub": 1},
        lemma_freq={"fils": 1, "Zorglub": 1},
    )
    output = format_analysis(PoemAnalysis(poem=poem, lexical=lexical))

    assert "fis/fil [Zorglub?]" in output
    assert "1+ syll., 1 inconnu(s)" in output
