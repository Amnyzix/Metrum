from metrum.core.models import (
    Caesura,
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


def _compute_token_offsets(
    verse: Verse,
    raw_line: str | None = None,
) -> dict[int, tuple[int, int]]:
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
    return token_offsets


def detect_verse_hiatus(
    verse: Verse,
    *,
    mode: SyllableMode = SyllableMode.METRIC,
    raw_line: str | None = None,
) -> list[Hiatus]:
    """Repère les hiatus entre mots consécutifs en versification classique."""
    if mode != SyllableMode.METRIC:
        return []

    token_offsets = _compute_token_offsets(verse, raw_line)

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


_PROCLITIC_POS: frozenset[GrammaticalCategory] = frozenset(
    {
        GrammaticalCategory.DET,
        GrammaticalCategory.ADP,
        GrammaticalCategory.CCONJ,
        GrammaticalCategory.SCONJ,
        GrammaticalCategory.PART,
    }
)
_ATONIC_CLITIC_PRONS: frozenset[str] = frozenset(
    {"je", "tu", "il", "on", "me", "te", "se", "ce", "qui", "que", "dont"}
)


def analyze_verse_caesura(
    verse: Verse,
    verse_syllables: VerseSyllables | None = None,
    *,
    mode: SyllableMode = SyllableMode.METRIC,
    raw_line: str | None = None,
) -> Caesura | None:
    """Analyse la césure classique (6 // 6 sur alexandrin, 4 // 6 sur décasyllabe)."""
    if mode != SyllableMode.METRIC:
        return None

    syll_info = verse_syllables or count_verse_syllables(verse, mode=mode)
    if syll_info.nb_unknown > 0 or syll_info.nb_syll not in (10, 12):
        return None

    meter = syll_info.nb_syll
    cut = 6 if meter == 12 else 4
    token_offsets = _compute_token_offsets(verse, raw_line)

    pos_in_tokens = {tok.index: idx for idx, tok in enumerate(verse.tokens)}
    words = [tok for tok in verse.tokens if tok.pos != GrammaticalCategory.PUNCT]

    cum = 0
    for i, w in enumerate(words):
        metric_syll = (
            syll_info.token_syllables[i]
            if i < len(syll_info.token_syllables)
            else None
        )
        if metric_syll is None:
            return None

        prev_cum = cum
        new_cum = cum + metric_syll
        cum = new_cum

        if not (prev_cum < cut <= new_cum):
            continue

        best = w.best_prononciation
        base_syll = best.nb_syll if best is not None else metric_syll
        has_unelided_e = metric_syll == base_syll + 1
        next_word_tok = words[i + 1] if i + 1 < len(words) else None

        tok_pos = pos_in_tokens.get(w.index, -1)
        following_punct: Token | None = None
        if 0 <= tok_pos < len(verse.tokens) - 1:
            cand_punct = verse.tokens[tok_pos + 1]
            if cand_punct.pos == GrammaticalCategory.PUNCT:
                following_punct = cand_punct

        if new_cum > cut:
            if has_unelided_e and prev_cum + base_syll == cut:
                status = "e_muet_post_cut"
            else:
                status = "mid_word"
        else:
            if has_unelided_e:
                status = "e_muet_at_cut"
            elif following_punct is None and (
                w.pos in _PROCLITIC_POS
                or (
                    w.pos == GrammaticalCategory.PRON
                    and not w.token.startswith("-")
                    and w.token.lower() in _ATONIC_CLITIC_PRONS
                )
            ):
                status = "proclitic"
            else:
                status = "valid"

        off = token_offsets.get(w.index)
        start = off[0] if off is not None else None
        end = off[1] if off is not None else None

        cut_char: int | None = None
        if status in ("valid", "e_muet_at_cut", "proclitic"):
            if following_punct is not None:
                p_off = token_offsets.get(following_punct.index)
                cut_char = p_off[1] if p_off is not None else end
            else:
                cut_char = end

        return Caesura(
            verse_index=verse.index,
            line_number=verse.line_number,
            meter=meter,
            cut_syllable=cut,
            status=status,
            is_valid=(status == "valid"),
            word=w.token,
            next_word=next_word_tok.token if next_word_tok is not None else None,
            cut_char=cut_char,
            start=start,
            end=end,
        )

    return None
