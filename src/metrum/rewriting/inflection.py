from functools import lru_cache

from metrum.core.models import GrammaticalCategory, Prononciation, Token
from metrum.core.phonetics import (
    _item_freq,
    _matches_upos,
    _to_prononciation,
    get_lexique,
)

_MOOD_MAP: dict[str, str] = {
    "Ind": "ind",
    "Sub": "sub",
    "Cnd": "cnd",
    "Imp": "imp",
}
_TENSE_MAP: dict[str, str] = {
    "Pres": "pre",
    "Imp": "imp",
    "Past": "pas",
    "Fut": "fut",
}
_NUMBER_TO_LEX: dict[str, str] = {"Sing": "s", "Plur": "p"}
_GENDER_TO_LEX: dict[str, str] = {"Masc": "m", "Fem": "f"}

# Formes verbales strictement syncrétiques en français.
_SYNCRETIC_INFOVER: dict[str, tuple[str, ...]] = {
    "ind:imp:1s": ("ind:imp:2s",),
    "ind:imp:2s": ("ind:imp:1s",),
    "cnd:pre:1s": ("cnd:pre:2s",),
    "cnd:pre:2s": ("cnd:pre:1s",),
}


@lru_cache(maxsize=1)
def get_lexique_lemma_index() -> dict[str, list]:
    """Construit un index inverse ``lemme -> entrées Lexique383``."""
    lemma_index: dict[str, list] = {}
    for value in get_lexique().lexique.values():
        items = value if isinstance(value, list) else [value]
        for item in items:
            lemma_key = item.lemme.lower()
            lemma_index.setdefault(lemma_key, []).append(item)
    return lemma_index


def stanza_feats_to_infover(feats: dict[str, str]) -> str | None:
    """Traduit les traits verbaux UD (Stanza) en tag ``infover`` Lexique383."""
    verb_form = feats.get("VerbForm")
    if verb_form == "Inf":
        return "inf"
    if verb_form == "Part":
        tense = feats.get("Tense")
        if tense == "Past" or feats.get("Voice") == "Pass":
            return "par:pas"
        if tense == "Pres":
            return "par:pre"
        return None

    mood = _MOOD_MAP.get(feats.get("Mood", ""))
    tense = _TENSE_MAP.get(feats.get("Tense", ""))
    person = feats.get("Person", "")
    number = _NUMBER_TO_LEX.get(feats.get("Number", ""))

    if mood and tense and person in ("1", "2", "3") and number:
        return f"{mood}:{tense}:{person}{number}"
    return None


def extract_infover_tags(infover: str) -> list[str]:
    """Extrait les tags ``infover`` uniques et non vides d'une entrée Lexique."""
    if not infover:
        return []
    tags: list[str] = []
    seen: set[str] = set()
    for raw_tag in infover.strip().strip('"').split(";"):
        tag = raw_tag.strip()
        if tag and tag not in seen:
            seen.add(tag)
            tags.append(tag)
    return tags


def infover_has_tag(infover: str, expected_tag: str) -> bool:
    """Vérifie si ``expected_tag`` figure dans le champ ``infover`` Lexique383."""
    return expected_tag in extract_infover_tags(infover)


def _score_infover_against_feats(tag: str, feats: dict[str, str]) -> int:
    verb_form = feats.get("VerbForm")
    tense_feat = feats.get("Tense")
    if tag == "inf":
        return 4 if verb_form == "Inf" else 0
    if tag == "par:pas":
        score = 2 if verb_form == "Part" else 0
        if tense_feat == "Past" or feats.get("Voice") == "Pass":
            score += 2
        return score
    if tag == "par:pre":
        score = 2 if verb_form == "Part" else 0
        if tense_feat == "Pres":
            score += 2
        return score

    parts = tag.split(":")
    if len(parts) != 3:
        return 0

    mood, tense, person_number = parts
    score = 0
    if verb_form == "Fin" or feats.get("Mood"):
        score += 1
    if person_number and person_number[0] == feats.get("Person"):
        score += 3
    if person_number[1:] == _NUMBER_TO_LEX.get(feats.get("Number", "")):
        score += 2
    if mood == _MOOD_MAP.get(feats.get("Mood", "")):
        score += 2
    if tense == _TENSE_MAP.get(feats.get("Tense", "")):
        score += 1
    return score


def resolve_target_infover(target_token: Token) -> str | None:
    """Détermine l'``infover`` cible en croisant Stanza et ``Lexique383``."""
    stanza_tag = stanza_feats_to_infover(target_token.feats)
    raw_entry = get_lexique().lexique.get(target_token.token.lower())
    if raw_entry is None:
        return stanza_tag

    items = raw_entry if isinstance(raw_entry, list) else [raw_entry]
    pos_items = [it for it in items if _matches_upos(it, target_token.pos)]
    if target_token.lemma:
        lemma_lower = target_token.lemma.lower()
        lemma_items = [it for it in pos_items if it.lemme.lower() == lemma_lower]
        if lemma_items:
            pos_items = lemma_items

    lex_tags: list[str] = []
    seen: set[str] = set()
    for item in pos_items:
        for tag in extract_infover_tags(item.infover):
            if tag not in seen:
                seen.add(tag)
                lex_tags.append(tag)

    if not lex_tags:
        return stanza_tag
    if stanza_tag in lex_tags:
        return stanza_tag
    if len(lex_tags) == 1:
        return lex_tags[0]
    return max(
        lex_tags, key=lambda tag: _score_infover_against_feats(tag, target_token.feats)
    )


def _match_gender_number(
    items: list,
    gender: str | None,
    number: str | None,
    *,
    require_gender: bool,
) -> tuple[list, bool]:
    candidates = items
    exact = True

    if number:
        strict_num = [it for it in candidates if it.nombre == number]
        loose_num = [it for it in candidates if it.nombre in (number, "")]
        if strict_num:
            candidates = strict_num
        elif loose_num:
            candidates = loose_num
        else:
            exact = False

    if gender and require_gender:
        strict_gen = [it for it in candidates if it.genre == gender]
        loose_gen = [it for it in candidates if it.genre in (gender, "")]
        if strict_gen:
            candidates = strict_gen
        elif loose_gen:
            candidates = loose_gen
        else:
            exact = False

    return candidates, exact


def _pick_best_lexique_item(
    items: list,
    *,
    preferred_gender: str | None = None,
    preferred_number: str | None = None,
):
    def sort_key(item) -> tuple[int, int, float]:
        gen_bonus = int(bool(preferred_gender and item.genre == preferred_gender))
        num_bonus = int(bool(preferred_number and item.nombre == preferred_number))
        return (gen_bonus, num_bonus, _item_freq(item))

    return max(items, key=sort_key)


def _apply_case_like(source: str, replacement: str) -> str:
    if len(source) > 1 and source.isupper():
        return replacement.upper()
    if source and source[0].isupper():
        return replacement[0].upper() + replacement[1:]
    return replacement


def inflect_candidate(
    raw_syn: str,
    target_token: Token,
    lemma_index: dict[str, list],
) -> tuple[str, str, Prononciation, float, bool, bool] | None:
    """Accorde un synonyme brut sur les traits morphologiques du token cible."""
    raw_entry = get_lexique().lexique.get(raw_syn.lower())
    if raw_entry is None:
        return None
    seed_items = raw_entry if isinstance(raw_entry, list) else [raw_entry]

    seed_pos = [it for it in seed_items if _matches_upos(it, target_token.pos)]
    if not seed_pos:
        return None

    chosen_seed = _pick_best_lexique_item(seed_pos)
    lemma = chosen_seed.lemme.lower()

    family = [
        it
        for it in lemma_index.get(lemma, seed_pos)
        if _matches_upos(it, target_token.pos)
    ]
    if not family:
        family = seed_pos

    target_gender = _GENDER_TO_LEX.get(target_token.feats.get("Gender", ""))
    target_number = _NUMBER_TO_LEX.get(target_token.feats.get("Number", ""))
    exact_agreement = True
    same_gender = False

    if target_token.pos == GrammaticalCategory.ADJ:
        matched, exact_agreement = _match_gender_number(
            family, target_gender, target_number, require_gender=True
        )
        chosen = _pick_best_lexique_item(
            matched,
            preferred_gender=target_gender,
            preferred_number=target_number,
        )
        same_gender = bool(target_gender and chosen.genre in (target_gender, ""))

    elif target_token.pos == GrammaticalCategory.NOUN:
        matched, exact_agreement = _match_gender_number(
            family, target_gender, target_number, require_gender=False
        )
        chosen = _pick_best_lexique_item(
            matched,
            preferred_gender=target_gender,
            preferred_number=target_number,
        )
        same_gender = bool(target_gender and chosen.genre == target_gender)

    elif target_token.pos in (GrammaticalCategory.VERB, GrammaticalCategory.AUX):
        expected_infover = resolve_target_infover(target_token)
        matched = family
        if expected_infover:
            by_verb = [
                it for it in family if infover_has_tag(it.infover, expected_infover)
            ]
            if not by_verb:
                for alt_tag in _SYNCRETIC_INFOVER.get(expected_infover, ()):
                    by_verb = [
                        it for it in family if infover_has_tag(it.infover, alt_tag)
                    ]
                    if by_verb:
                        break
            if not by_verb:
                return None
            matched = by_verb

        if expected_infover == "par:pas" and (target_gender or target_number):
            matched, gn_exact = _match_gender_number(
                matched, target_gender, target_number, require_gender=True
            )
            exact_agreement = exact_agreement and gn_exact

        chosen = _pick_best_lexique_item(
            matched,
            preferred_gender=target_gender,
            preferred_number=target_number,
        )
        same_gender = bool(target_gender and chosen.genre in (target_gender, ""))

    else:
        chosen = _pick_best_lexique_item(family)

    pron = _to_prononciation(chosen)
    surface_word = _apply_case_like(target_token.token, chosen.ortho)
    freq = _item_freq(chosen)
    return surface_word, lemma, pron, freq, exact_agreement, same_gender
