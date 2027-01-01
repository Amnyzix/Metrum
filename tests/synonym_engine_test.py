import pytest

from metrum.core.models import GrammaticalCategory, SyllableMode, Token, Verse
from metrum.core.parser import PoemParser
from metrum.core.phonetics import enrich_poem_phonetics
from metrum.core.tokenizer import tokenize_poem
from metrum.rewriting import (
    find_synonyms,
    find_synonyms_for_word,
    load_thesaurus,
)
from metrum.rewriting import parse_pos_header as _parse_pos_header
from metrum.rewriting import resolve_target_infover as _resolve_target_infover
from metrum.rewriting import stanza_feats_to_infover as _stanza_feats_to_infover


def _build_verse(text: str) -> Verse:
    poem = PoemParser.parse(text)
    tokenize_poem(poem)
    enrich_poem_phonetics(poem)
    return poem.stanzas[0].verses[0]


def test_load_thesaurus_and_pos_parsing():
    thes = load_thesaurus()
    assert len(thes) > 30000
    assert "sombre" in thes
    assert "nuit" in thes

    assert _parse_pos_header("(Nom)") == frozenset({GrammaticalCategory.NOUN})
    assert _parse_pos_header("(adj)") == frozenset({GrammaticalCategory.ADJ})
    assert _parse_pos_header("(Adjectif Nom)") == frozenset(
        {GrammaticalCategory.ADJ, GrammaticalCategory.NOUN}
    )
    assert _parse_pos_header("(?)") == frozenset()


def test_stanza_feats_to_infover():
    assert (
        _stanza_feats_to_infover(
            {"Mood": "Ind", "Tense": "Imp", "Person": "3", "Number": "Plur"}
        )
        == "ind:imp:3p"
    )
    assert _stanza_feats_to_infover({"VerbForm": "Inf"}) == "inf"
    assert _stanza_feats_to_infover({"VerbForm": "Part", "Tense": "Past"}) == "par:pas"
    assert _stanza_feats_to_infover({"VerbForm": "Part", "Voice": "Pass"}) == "par:pas"
    assert _stanza_feats_to_infover({"VerbForm": "Part", "Tense": "Pres"}) == "par:pre"
    assert _stanza_feats_to_infover({}) is None


def test_adjective_inflection_feminine_plural():
    verse = _build_verse("Les longues nuits d'hiver")
    # Token 2 = "longues" (ADJ, Fem, Plur)
    result = find_synonyms(verse, token_index=2, limit=15)
    assert result.original_word == "longues"
    assert result.candidates
    words = [c.word for c in result.candidates]
    assert all(w.endswith("s") for w in words if c_exact(result, w))


def c_exact(result, word: str) -> bool:
    return next(c for c in result.candidates if c.word == word).exact_agreement


def test_verb_inflection_imperfect_third_plural():
    verse = _build_verse("Les oiseaux chantaient doucement.")
    # Token 3 = "chantaient" (VERB, Ind, Imp, 3p)
    result = find_synonyms(verse, token_index=3, limit=15)
    assert result.original_word == "chantaient"
    assert result.candidates
    assert any(
        c.exact_agreement and c.word.endswith("aient") for c in result.candidates
    )


def test_verb_inflection_refugiais_imperfect_override():
    verse = _build_verse("Où je me réfugiais dans tes bras.")
    # Token 4 = "réfugiais" (étiqueté à tort Tense=Pres par Stanza)
    target = next(tok for tok in verse.tokens if tok.index == 4)
    assert _resolve_target_infover(target) == "ind:imp:1s"

    result = find_synonyms(verse, token_index=4, limit=30)
    assert result.original_word == "réfugiais"
    assert result.candidates

    words = {c.word for c in result.candidates}
    assert all(c.word.endswith("ais") for c in result.candidates)
    assert {"abritais", "cachais", "couvrais", "protégeais"}.issubset(words)
    assert words.isdisjoint({"couvre", "cache", "protège", "abrite", "tapi", "tapis"})


def test_verb_inflection_subjunctive_and_passive_participle():
    subj_verse = _build_verse("Que je me souvienne de ce soir.")
    subj_tok = next(tok for tok in subj_verse.tokens if tok.token == "souvienne")
    assert _resolve_target_infover(subj_tok) == "sub:pre:1s"
    subj_res = find_synonyms(subj_verse, token_index=subj_tok.index, limit=20)
    assert subj_res.candidates

    part_verse = _build_verse("Elles étaient cachées dans la nuit.")
    part_tok = next(tok for tok in part_verse.tokens if tok.token == "cachées")
    assert _resolve_target_infover(part_tok) == "par:pas"
    part_res = find_synonyms(part_verse, token_index=part_tok.index, limit=20)
    assert part_res.candidates
    assert all(
        c.word.endswith("ées") or c.word.endswith("es")
        for c in part_res.candidates
        if c.exact_agreement
    )


def test_preserves_capitalization():
    verse = _build_verse("Sombre est la nuit")
    result = find_synonyms(verse, token_index=1, limit=10)
    assert result.candidates
    assert all(c.word[0].isupper() for c in result.candidates)


def test_target_verse_syllables_simulates_context_elision():
    verse = _build_verse("Une sombre forêt")
    # "U-ne som-bre fo-rêt" = 6 syllabes en mode métrique
    base = find_synonyms(verse, token_index=2, syllable_mode=SyllableMode.METRIC)
    assert base.original_verse_syllables == 6

    target_6 = find_synonyms(
        verse,
        token_index=2,
        target_verse_syllables=6,
        syllable_mode=SyllableMode.METRIC,
        limit=50,
    )
    assert target_6.candidates
    assert all(c.verse_syllables == 6 for c in target_6.candidates)
    assert all(c.delta_syllables == 0 for c in target_6.candidates)


def test_verse_end_and_rhyme_filter():
    verse = _build_verse("Le ciel est sombre")
    all_res = find_synonyms(verse, token_index=4, limit=50)
    assert all_res.is_verse_end is True
    assert all(c.keeps_rhyme is not None for c in all_res.candidates)

    same_rhyme = find_synonyms(
        verse, token_index=4, require_same_rhyme=True, limit=20
    )
    assert all(c.keeps_rhyme is True for c in same_rhyme.candidates)


def test_edge_cases_punctuation_unknown_and_missing_index():
    verse = _build_verse("Bonjour Zorglub.")
    punct_res = find_synonyms(verse, token_index=3)
    assert punct_res.candidates == []

    unknown_res = find_synonyms(verse, token_index=2)
    assert unknown_res.candidates == []

    with pytest.raises(ValueError):
        find_synonyms(verse, token_index=99)


def test_missing_token_does_not_require_stanza():
    v = Verse(
        index=1,
        text=".",
        tokens=[Token(token=".", index=1, pos=GrammaticalCategory.PUNCT, lemma=".")],
    )
    res = find_synonyms(v, token_index=1)
    assert res.candidates == []
    assert res.original_verse_syllables == 0


def test_find_synonyms_for_word_and_filters():
    res = find_synonyms_for_word("sombre", pos="adjectif", limit=30)
    assert res.found is True
    assert res.candidates
    assert all(c.pos == "adjectif" for c in res.candidates)

    inflected = find_synonyms_for_word("obscures", pos="adjectif", syllables=2)
    assert inflected.found is True
    assert inflected.candidates
    assert all(c.pos == "adjectif" and c.syllables == 2 for c in inflected.candidates)

    assert find_synonyms_for_word("").found is False
    assert find_synonyms_for_word("zzzqxx").found is False


def test_find_synonyms_for_word_keep_rhyme():
    all_res = find_synonyms_for_word("douleur", limit=50)
    assert all_res.found is True
    assert all_res.query_rhyme_ipa is not None
    assert all_res.has_same_rhyme is True

    rhyme_res = find_synonyms_for_word(
        "douleur", require_same_rhyme=True, tolerant_rhymes=True, limit=50
    )
    assert rhyme_res.found is True
    assert rhyme_res.query_rhyme_ipa == all_res.query_rhyme_ipa
    assert rhyme_res.has_same_rhyme is True
    assert rhyme_res.candidates
    assert all(c.keeps_rhyme is True for c in rhyme_res.candidates)

    no_rhyme = find_synonyms_for_word("sombre", require_same_rhyme=True)
    assert no_rhyme.found is True
    assert no_rhyme.has_same_rhyme is False
    assert no_rhyme.candidates == []
