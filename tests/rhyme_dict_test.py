import pytest

from metrum.rewriting import find_rhymes, ipa_to_lexique


def test_ipa_to_lexique():
    assert ipa_to_lexique("[waʁ]") == "waR"
    assert ipa_to_lexique("/ɔ̃/") == "§"
    assert ipa_to_lexique("uʁ") == "uR"
    assert ipa_to_lexique("ʃɑ̃sɔ̃") == "S@s§"
    assert ipa_to_lexique("") is None
    assert ipa_to_lexique("[k]") is None  # aucune voyelle tonique


def test_find_rhymes_by_word_order_and_exclusions():
    res = find_rhymes("chanson", limit=120)
    assert res.found is True
    assert res.mode == "word"
    assert res.rhyme_sound_ipa == "ɔ̃"
    assert res.counts_by_quality["riche"] > 0
    assert res.counts_by_quality["suffisante"] > 0
    assert res.counts_by_quality["pauvre"] > 0

    words = {c.word.lower() for c in res.candidates}
    assert "chanson" not in words
    assert "chansons" not in words
    assert "les" not in words
    assert "mon" not in words

    # Vérifie l'ordre riche -> suffisante -> pauvre
    order = {"riche": 0, "suffisante": 1, "pauvre": 2}
    ranks = [order[c.quality.value] for c in res.candidates]
    assert ranks == sorted(ranks)


@pytest.mark.parametrize(
    ("query", "expected_rhyme_ipa"),
    [
        ("-oir", "waʁ"),
        ("oir", "waʁ"),
        ("-tion", "sjɔ̃"),
        ("ière", "jɛʁ"),
        ("eur", "œʁ"),
    ],
)
def test_find_rhymes_by_suffix(query, expected_rhyme_ipa):
    res = find_rhymes(query, limit=30)
    assert res.found is True
    assert res.mode == "suffix"
    assert res.resolved_ipa == expected_rhyme_ipa
    assert res.candidates


def test_find_rhymes_by_ipa():
    res = find_rhymes("[waʁ]", limit=40)
    assert res.found is True
    assert res.mode == "ipa"
    assert res.resolved_ipa == "waʁ"
    words = {c.word.lower() for c in res.candidates}
    assert {"voir", "soir", "noir"} & words


def test_find_rhymes_filters_and_tolerance():
    rich_only = find_rhymes("chanson", quality="riche", limit=40)
    assert rich_only.candidates
    assert all(c.quality.value == "riche" for c in rich_only.candidates)

    two_syll_nom = find_rhymes("amour", pos="nom", syllables=2, limit=40)
    assert two_syll_nom.candidates
    assert all(c.pos == "nom" and c.syllables == 2 for c in two_syll_nom.candidates)

    four_plus = find_rhymes("lumière", syllables_min=4, limit=30)
    assert four_plus.candidates
    assert all(c.syllables >= 4 for c in four_plus.candidates)

    fem_only = find_rhymes("lumière", gender="feminine", limit=30)
    assert fem_only.candidates
    assert all(c.gender.value == "feminine" for c in fem_only.candidates)

    tol = find_rhymes("farandole", tolerant=True, limit=200)
    strict = find_rhymes("farandole", tolerant=False, limit=200)
    assert tol.total_matching >= strict.total_matching


def test_find_rhymes_empty_and_unknown():
    assert find_rhymes("").found is False
    assert find_rhymes("zzzqxx").found is False


def test_find_rhymes_pagination():
    page1 = find_rhymes("chanson", offset=0, limit=20)
    page2 = find_rhymes("chanson", offset=20, limit=20)
    assert page1.filtered_total == page2.filtered_total == page1.total_matching
    assert page1.has_more is True
    assert page2.has_more is True
    assert len(page1.candidates) == 20
    assert len(page2.candidates) == 20
    words1 = {c.word.lower() for c in page1.candidates}
    words2 = {c.word.lower() for c in page2.candidates}
    assert words1.isdisjoint(words2)

    last_page = find_rhymes(
        "chanson", offset=max(0, page1.filtered_total - 5), limit=20
    )
    assert last_page.has_more is False
    assert len(last_page.candidates) == 5
