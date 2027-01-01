from metrum.core.models import (
    GrammaticalCategory,
    Prononciation,
    SyllableMode,
    Token,
    Verse,
    VerseSyllables,
)
from metrum.core.phonetics import LEXIQUE_SEMIVOWELS, LEXIQUE_VOWELS

NON_ELIDING_LEMMAS: frozenset[str] = frozenset(
    {
        "haine",
        "haïr",
        "halte",
        "hamac",
        "hameau",
        "hanche",
        "handicap",
        "hangar",
        "hanter",
        "happer",
        "harceler",
        "hardi",
        "hareng",
        "hargne",
        "haricot",
        "harnais",
        "harpe",
        "hasard",
        "hâte",
        "hâter",
        "hausse",
        "hausser",
        "haut",
        "hauteur",
        "havre",
        "hérisser",
        "hérisson",
        "héron",
        "héros",
        "hêtre",
        "heurter",
        "hibou",
        "hideux",
        "hiérarchie",
        "hisser",
        "hocher",
        "homard",
        "honte",
        "hoquet",
        "horde",
        "hors",
        "hotte",
        "houle",
        "houppe",
        "hourra",
        "housse",
        "houx",
        "hublot",
        "huer",
        "huit",
        "huitième",
        "humer",
        "huppe",
        "hurler",
        "hussard",
        "hutte",
        "onze",
        "onzième",
        "oui",
        "ouate",
        "yacht",
        "yaourt",
        "yoga",
    }
)


def _starts_with_vowel_sound(token: Token) -> bool:
    word = token.token.lower()
    lemma = (token.lemma or "").lower()
    if word in NON_ELIDING_LEMMAS or lemma in NON_ELIDING_LEMMAS:
        return False

    best = token.best_prononciation
    if best is not None and best.phon:
        return best.phon[0] in (LEXIQUE_VOWELS | LEXIQUE_SEMIVOWELS)

    return word[:1] in "aeiouyàâäéèêëîïôöùûüœæh"


def _has_final_e_caduc(token: Token, pron: Prononciation) -> bool:
    if not pron.phon or pron.phon[-1] in LEXIQUE_VOWELS:
        return False

    word = token.token.lower().lstrip("-")
    return word.endswith(("e", "es", "ent"))


def count_verse_syllables(
    verse: Verse,
    mode: SyllableMode = SyllableMode.METRIC,
) -> VerseSyllables:
    words = [tok for tok in verse.tokens if tok.pos != GrammaticalCategory.PUNCT]
    total = 0
    nb_unknown = 0
    nb_estimated = 0
    token_syllables: list[int | None] = []

    for i, tok in enumerate(words):
        best = tok.best_prononciation
        if best is None:
            nb_unknown += 1
            token_syllables.append(None)
            continue

        if best.is_estimated:
            nb_estimated += 1

        syll = best.nb_syll
        if (
            mode == SyllableMode.METRIC
            and i < len(words) - 1
            and _has_final_e_caduc(tok, best)
        ):
            word = tok.token.lower().lstrip("-")
            if word.endswith(("es", "ent")):
                syll += 1
            elif not _starts_with_vowel_sound(words[i + 1]):
                syll += 1

        total += syll
        token_syllables.append(syll)

    return VerseSyllables(
        nb_syll=total,
        nb_unknown=nb_unknown,
        mode=mode,
        token_syllables=token_syllables,
        nb_estimated=nb_estimated,
    )
