from metrum.core.models import GrammaticalCategory, Token
from metrum.core.semantics import (
    check_polar_opposition,
    is_human_action_verb,
    is_inanimate_noun,
    is_metaphoric_n_de_n,
)


def _tok(word: str, pos: GrammaticalCategory, lemma: str | None = None) -> Token:
    return Token(token=word, index=1, pos=pos, lemma=lemma or word.lower())


def test_polar_opposition_axes():
    claire = _tok("claire", GrammaticalCategory.ADJ, "clair")
    obscurite = _tok("obscurité", GrammaticalCategory.NOUN, "obscurité")
    opp = check_polar_opposition(claire, obscurite)
    assert opp is not None
    assert opp[0] == "lumière/obscurité"

    douce = _tok("douce", GrammaticalCategory.ADJ, "doux")
    agonie = _tok("agonie", GrammaticalCategory.NOUN, "agonie")
    opp_d = check_polar_opposition(douce, agonie)
    assert opp_d is not None
    assert opp_d[0] == "douceur/violence"

    # Rejets : paires neutres ou non opposées sur un même axe pertinent
    table = _tok("table", GrammaticalCategory.NOUN, "table")
    grande = _tok("grande", GrammaticalCategory.ADJ, "grand")
    foret = _tok("forêt", GrammaticalCategory.NOUN, "forêt")
    assert check_polar_opposition(table, obscurite) is None
    assert check_polar_opposition(douce, obscurite) is None
    assert check_polar_opposition(grande, foret) is None


def test_inanimate_noun_excludes_humans_and_animals():
    for word in ("ville", "forêt", "vent", "mer"):
        assert is_inanimate_noun(_tok(word, GrammaticalCategory.NOUN)), word

    for word in ("homme", "oiseau", "loup", "serpent"):
        assert not is_inanimate_noun(_tok(word, GrammaticalCategory.NOUN)), word


def test_human_action_verb():
    for word in ("endormir", "pleurer", "murmurer"):
        assert is_human_action_verb(_tok(word, GrammaticalCategory.VERB, word)), word

    for word in ("tomber", "couler", "passer"):
        assert not is_human_action_verb(
            _tok(word, GrammaticalCategory.VERB, word)
        ), word


def test_metaphoric_n_de_n():
    assert is_metaphoric_n_de_n(
        _tok("manteau", GrammaticalCategory.NOUN),
        _tok("brume", GrammaticalCategory.NOUN),
    )
    assert is_metaphoric_n_de_n(
        _tok("voile", GrammaticalCategory.NOUN),
        _tok("nuit", GrammaticalCategory.NOUN),
    )

    for head, mod in (
        ("manteau", "laine"),
        ("porte", "bois"),
        ("mur", "pierre"),
        ("verre", "eau"),
    ):
        assert not is_metaphoric_n_de_n(
            _tok(head, GrammaticalCategory.NOUN),
            _tok(mod, GrammaticalCategory.NOUN),
        ), f"{head} de {mod}"
