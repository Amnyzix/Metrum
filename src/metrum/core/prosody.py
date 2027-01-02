import re

from metrum.core.models import (
    Caesura,
    DieresisCandidate,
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


_LEXIQUE_VOWELS_CLS = "".join(sorted(LEXIQUE_VOWELS))
_SYN_J_RE = re.compile(rf"(?<!i)j[{_LEXIQUE_VOWELS_CLS}]")
_SYN_8_RE = re.compile(rf"8[{_LEXIQUE_VOWELS_CLS}]")
_SYN_W_RE = re.compile(rf"w[{_LEXIQUE_VOWELS_CLS}]")
_DIE_I_RE = re.compile(rf"ij?[{_LEXIQUE_VOWELS_CLS}]")
_DIE_Y_RE = re.compile(rf"y[{_LEXIQUE_VOWELS_CLS}]")
_DIE_U_RE = re.compile(rf"u[{_LEXIQUE_VOWELS_CLS}]")

_ORTHO_I_V_RE = re.compile(r"(?<![aeoéèê])i(?!ll)[aàâeéèêëoôuùû]")
_ORTHO_U_V_RE = re.compile(r"(?<!o)u[aàâeéèêëiîïoô]")
_ORTHO_OU_V_RE = re.compile(r"ou[aàâeéèêëiîïoô]")


def detect_token_dieresis(token: Token) -> tuple[str, str] | None:
    """Repère un groupe vocalique ambigu pour la diérèse/synérèse.

    Retourne ``(cluster, default_mode)`` où ``default_mode`` vaut
    ``"syneresis"`` ou ``"dieresis"`` selon ``Lexique383``, ou ``None``.
    """
    if token.pos == GrammaticalCategory.PUNCT:
        return None
    best = token.best_prononciation
    if best is None or not best.phon or best.nb_syll <= 0:
        return None

    phon = best.phon
    word = token.token.lower()

    if _SYN_J_RE.search(phon):
        m = _ORTHO_I_V_RE.search(word)
        if m:
            return (m.group(0), "syneresis")
    if _SYN_8_RE.search(phon):
        m = _ORTHO_U_V_RE.search(word)
        if m:
            return (m.group(0), "syneresis")
    if _SYN_W_RE.search(phon):
        m = _ORTHO_OU_V_RE.search(word)
        if m:
            return (m.group(0), "syneresis")

    if _DIE_I_RE.search(phon):
        m = _ORTHO_I_V_RE.search(word)
        if m:
            return (m.group(0), "dieresis")
    if _DIE_Y_RE.search(phon):
        m = _ORTHO_U_V_RE.search(word)
        if m:
            return (m.group(0), "dieresis")
    if _DIE_U_RE.search(phon):
        m = _ORTHO_OU_V_RE.search(word)
        if m:
            return (m.group(0), "dieresis")

    return None


def resolve_token_dieresis_mode(
    token: Token,
    dieresis_overrides: dict[str, str] | None = None,
) -> tuple[str, str, str] | None:
    """Retourne ``(cluster, default_mode, active_mode)`` avec overrides."""
    detected = detect_token_dieresis(token)
    if detected is None:
        return None
    cluster, default_mode = detected
    active_mode = default_mode
    if dieresis_overrides:
        override = dieresis_overrides.get(token.token.lower())
        if override not in ("dieresis", "syneresis") and token.lemma:
            override = dieresis_overrides.get(token.lemma.lower())
        if override in ("dieresis", "syneresis"):
            active_mode = override
    return (cluster, default_mode, active_mode)


def apply_dieresis_to_phon(
    phon: str,
    default_mode: str,
    active_mode: str,
) -> str:
    """Adapte une chaîne phonétique ``Lexique383`` selon diérèse/synérèse."""
    if not phon or default_mode == active_mode:
        return phon
    if default_mode == "syneresis" and active_mode == "dieresis":
        if _SYN_J_RE.search(phon):
            return _SYN_J_RE.sub(lambda m: "i" + m.group(0)[1:], phon, count=1)
        if _SYN_8_RE.search(phon):
            return _SYN_8_RE.sub(lambda m: "y" + m.group(0)[1:], phon, count=1)
        if _SYN_W_RE.search(phon):
            return _SYN_W_RE.sub(lambda m: "u" + m.group(0)[1:], phon, count=1)
    elif default_mode == "dieresis" and active_mode == "syneresis":
        if _DIE_I_RE.search(phon):
            return _DIE_I_RE.sub(lambda m: "j" + m.group(0)[-1], phon, count=1)
        if _DIE_Y_RE.search(phon):
            return _DIE_Y_RE.sub(lambda m: "8" + m.group(0)[-1], phon, count=1)
        if _DIE_U_RE.search(phon):
            return _DIE_U_RE.sub(lambda m: "w" + m.group(0)[-1], phon, count=1)
    return phon


def count_verse_syllables(
    verse: Verse,
    mode: SyllableMode = SyllableMode.METRIC,
    dieresis_overrides: dict[str, str] | None = None,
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
        if mode == SyllableMode.METRIC:
            if i < len(words) - 1 and _has_final_e_caduc(tok, best):
                word = tok.token.lower().lstrip("-")
                if word.endswith(("es", "ent")):
                    syll += 1
                elif not _starts_with_vowel_sound(words[i + 1]):
                    syll += 1

            if dieresis_overrides:
                resolved = resolve_token_dieresis_mode(tok, dieresis_overrides)
                if resolved is not None:
                    _, default_mode, active_mode = resolved
                    if active_mode != default_mode:
                        delta = 1 if active_mode == "dieresis" else -1
                        syll = max(1, syll + delta)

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
        has_unelided_e = False
        if (
            best is not None
            and i < len(words) - 1
            and _has_final_e_caduc(w, best)
        ):
            w_low = w.token.lower().lstrip("-")
            if w_low.endswith(("es", "ent")) or not _starts_with_vowel_sound(
                words[i + 1]
            ):
                has_unelided_e = True

        base_without_e = metric_syll - (1 if has_unelided_e else 0)
        next_word_tok = words[i + 1] if i + 1 < len(words) else None

        tok_pos = pos_in_tokens.get(w.index, -1)
        following_punct: Token | None = None
        if 0 <= tok_pos < len(verse.tokens) - 1:
            cand_punct = verse.tokens[tok_pos + 1]
            if cand_punct.pos == GrammaticalCategory.PUNCT:
                following_punct = cand_punct

        if new_cum > cut:
            if has_unelided_e and prev_cum + base_without_e == cut:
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


def detect_verse_dieresis(
    verse: Verse,
    verse_syllables: VerseSyllables | None = None,
    *,
    mode: SyllableMode = SyllableMode.METRIC,
    raw_line: str | None = None,
    dieresis_overrides: dict[str, str] | None = None,
) -> list[DieresisCandidate]:
    """Repère les mots du vers présentant un groupe vocalique ambigu."""
    if mode != SyllableMode.METRIC:
        return []

    syll_info = verse_syllables or count_verse_syllables(
        verse, mode=mode, dieresis_overrides=dieresis_overrides
    )
    token_offsets = _compute_token_offsets(verse, raw_line)
    words = [tok for tok in verse.tokens if tok.pos != GrammaticalCategory.PUNCT]
    candidates: list[DieresisCandidate] = []

    for i, w in enumerate(words):
        resolved = resolve_token_dieresis_mode(w, dieresis_overrides)
        if resolved is None:
            continue
        cluster, default_mode, active_mode = resolved
        active_syll = (
            syll_info.token_syllables[i]
            if i < len(syll_info.token_syllables)
            else None
        )
        if active_syll is None:
            continue

        is_overridden = active_mode != default_mode
        if is_overridden:
            delta_applied = 1 if active_mode == "dieresis" else -1
            default_syll = max(1, active_syll - delta_applied)
        else:
            default_syll = active_syll

        alt_syll = (
            default_syll + 1
            if default_mode == "syneresis"
            else max(1, default_syll - 1)
        )
        off = token_offsets.get(w.index)
        candidates.append(
            DieresisCandidate(
                verse_index=verse.index,
                line_number=verse.line_number,
                token_index=w.index,
                word=w.token,
                cluster=cluster,
                default_mode=default_mode,
                active_mode=active_mode,
                is_overridden=is_overridden,
                default_syllables=default_syll,
                active_syllables=active_syll,
                alt_syllables=alt_syll,
                start=off[0] if off is not None else None,
                end=off[1] if off is not None else None,
            )
        )

    return candidates
