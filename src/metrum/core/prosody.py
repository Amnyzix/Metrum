from metrum.core.models import (
    GrammaticalCategory,
    Hiatus,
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
        "hais",
        "hait",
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


_ORAL_VOWEL_LETTERS: frozenset[str] = frozenset("aàâéèêëiîïoôuùûüy")


def _ends_with_hiatus_vowel(token: Token) -> bool:
    word = token.token.lower().lstrip("-")
    if not word:
        return False
    # La conjonction « et » ne fait jamais liaison et crée un hiatus devant voyelle.
    if word == "et":
        return True
    if word[-1] not in _ORAL_VOWEL_LETTERS:
        return False
    best = token.best_prononciation
    if best is not None and best.phon:
        return best.phon[-1] in LEXIQUE_VOWELS
    return True


def _starts_with_hiatus_vowel(token: Token) -> bool:
    word = token.token.lower().lstrip("-")
    lemma = (token.lemma or "").lower()
    if not word or word in NON_ELIDING_LEMMAS or lemma in NON_ELIDING_LEMMAS:
        return False
    # Exclut les mots commençant par y semi-vocalique (yeux, yacht), garde « y ».
    if word.startswith("y") and word != "y":
        return False
    return _starts_with_vowel_sound(token)


def detect_verse_hiatus(
    verse: Verse,
    *,
    mode: SyllableMode = SyllableMode.METRIC,
    raw_line: str | None = None,
) -> list[Hiatus]:
    """Repère les hiatus entre mots consécutifs en versification classique."""
    if mode != SyllableMode.METRIC:
        return []

    leading = 0
    if raw_line is not None and raw_line.strip() == verse.text:
        leading = len(raw_line) - len(raw_line.lstrip())

    token_offsets: dict[int, tuple[int, int]] = {}
    cursor = 0
    lowered_text = verse.text.lower()
    for tok in verse.tokens:
        pos = verse.text.find(tok.token, cursor)
        if pos == -1:
            pos = lowered_text.find(tok.token.lower(), cursor)
        if pos == -1:
            continue
        start = leading + pos
        end = start + len(tok.token)
        cursor = pos + len(tok.token)
        token_offsets[tok.index] = (start, end)

    words = [tok for tok in verse.tokens if tok.pos != GrammaticalCategory.PUNCT]
    hiatuses: list[Hiatus] = []
    for i in range(len(words) - 1):
        w1 = words[i]
        w2 = words[i + 1]
        if _ends_with_hiatus_vowel(w1) and _starts_with_hiatus_vowel(w2):
            off1 = token_offsets.get(w1.index)
            off2 = token_offsets.get(w2.index)
            hiatuses.append(
                Hiatus(
                    verse_index=verse.index,
                    line_number=verse.line_number,
                    left_word=w1.token,
                    right_word=w2.token,
                    left_token_index=w1.index,
                    right_token_index=w2.index,
                    start=off1[0] if off1 is not None else None,
                    end=off2[1] if off2 is not None else None,
                )
            )

    return hiatuses
