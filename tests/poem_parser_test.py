from metrum.core.models import Poem, Stanza, Verse
from metrum.core.parser import PoemParser


def test_empty_poem():
    poem = ""
    assert PoemParser.parse(poem) == Poem(source_text="", stanzas=[], title=None)


def test_poem():
    poem = "Le ciel est sombre\nLa nuit est longue\n\nLe vent souffle\nLes feuilles tombent"
    assert PoemParser.parse(poem) == Poem(
        source_text="Le ciel est sombre\nLa nuit est longue\n\nLe vent souffle\nLes feuilles tombent",
        stanzas=[
            Stanza(
                index=1,
                verses=[
                    Verse(index=1, text="Le ciel est sombre"),
                    Verse(index=2, text="La nuit est longue"),
                ],
            ),
            Stanza(
                index=2,
                verses=[
                    Verse(index=3, text="Le vent souffle"),
                    Verse(index=4, text="Les feuilles tombent"),
                ],
            ),
        ],
        title=None,
    )


def test_begin_empty_line():
    poem = "\nLe ciel est sombre\nLa nuit est longue\n\nLe vent souffle\nLes feuilles tombent"
    poem_parsed = PoemParser.parse(poem)
    stanzas = poem_parsed.stanzas
    assert all(stanza.verses for stanza in stanzas)
    assert len(stanzas) == 2


def test_multiple_empty_lines():
    poem = "Le ciel est sombre\nLa nuit est longue\n\n\n\nLe vent souffle\nLes feuilles tombent"
    poem_parsed = PoemParser.parse(poem)
    stanzas = poem_parsed.stanzas
    assert all(stanza.verses for stanza in stanzas)
    assert len(stanzas) == 2


def test_one_stanza_poem():
    poem = "Le ciel est sombre\nLa nuit est longue"
    poem_parsed = PoemParser.parse(poem)
    stanzas = poem_parsed.stanzas
    assert len(stanzas) == 1
    assert len(stanzas[0].verses) == 2


def test_final_line_return():
    poem = "Le ciel est sombre\nLa nuit est longue\n"
    poem_parsed = PoemParser.parse(poem)
    stanzas = poem_parsed.stanzas
    assert len(stanzas) == 1
    assert len(stanzas[0].verses) == 2


def test_verse_line_numbers_across_empty_lines():
    poem = "Vers un\nVers deux\n\nVers trois\nVers quatre"
    parsed = PoemParser.parse(poem)
    assert [v.line_number for v in parsed.stanzas[0].verses] == [1, 2]
    assert [v.line_number for v in parsed.stanzas[1].verses] == [4, 5]
