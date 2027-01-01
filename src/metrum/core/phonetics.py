import re
from functools import lru_cache

from pylexique import Lexique383

from metrum.core.g2p import estimate_prononciation
from metrum.core.models import GrammaticalCategory, Poem, Prononciation, Token


@lru_cache(maxsize=1)
def get_lexique() -> Lexique383:
    """Charge paresseusement le dictionnaire ``Lexique383``."""
    return Lexique383()


LEXIQUE_TO_UPOS: dict[str, set[GrammaticalCategory]] = {
    "ADJ": {GrammaticalCategory.ADJ},
    "ADJ:dem": {GrammaticalCategory.DET, GrammaticalCategory.ADJ},
    "ADJ:ind": {GrammaticalCategory.DET, GrammaticalCategory.ADJ},
    "ADJ:int": {GrammaticalCategory.DET, GrammaticalCategory.ADJ},
    "ADJ:num": {
        GrammaticalCategory.NUM,
        GrammaticalCategory.DET,
        GrammaticalCategory.ADJ,
    },
    "ADJ:pos": {GrammaticalCategory.DET, GrammaticalCategory.ADJ},
    "ADV": {GrammaticalCategory.ADV},
    "ART:def": {GrammaticalCategory.DET},
    "ART:ind": {GrammaticalCategory.DET},
    "AUX": {GrammaticalCategory.AUX, GrammaticalCategory.VERB},
    "CON": {GrammaticalCategory.CCONJ, GrammaticalCategory.SCONJ},
    "LIA": {GrammaticalCategory.DET, GrammaticalCategory.PART},
    "NOM": {GrammaticalCategory.NOUN, GrammaticalCategory.PROPN},
    "ONO": {GrammaticalCategory.INTJ, GrammaticalCategory.X},
    "PRE": {GrammaticalCategory.ADP},
    "PRO:dem": {GrammaticalCategory.PRON},
    "PRO:ind": {GrammaticalCategory.PRON},
    "PRO:int": {GrammaticalCategory.PRON, GrammaticalCategory.SCONJ},
    "PRO:per": {GrammaticalCategory.PRON},
    "PRO:pos": {GrammaticalCategory.PRON},
    "PRO:rel": {GrammaticalCategory.PRON, GrammaticalCategory.SCONJ},
    "VER": {GrammaticalCategory.AUX, GrammaticalCategory.VERB},
}

ELIDED_CLITICS: dict[str, Prononciation] = {
    "c'": Prononciation(ortho="c'", phon="s", syll="s", nb_syll=0),
    "j'": Prononciation(ortho="j'", phon="Z", syll="Z", nb_syll=0),
    "m'": Prononciation(ortho="m'", phon="m", syll="m", nb_syll=0),
    "qu'": Prononciation(ortho="qu'", phon="k", syll="k", nb_syll=0),
}

LEXIQUE_TO_IPA: dict[str, str] = {
    "°": "ə",
    "E": "ɛ",
    "O": "ɔ",
    "2": "ø",
    "9": "œ",
    "@": "ɑ̃",
    "§": "ɔ̃",
    "5": "ɛ̃",
    "1": "œ̃",
    "8": "ɥ",
    "R": "ʁ",
    "S": "ʃ",
    "Z": "ʒ",
    "N": "ɲ",
    "G": "ŋ",
}


def lexique_to_ipa(phon: str) -> str:
    return "".join(LEXIQUE_TO_IPA.get(ch, ch) for ch in phon)


LEXIQUE_VOWELS = frozenset("aeEiouOy29@§51°")
LEXIQUE_SEMIVOWELS = frozenset("jw8")
_FINITE_NUMBER_RE = re.compile(r":[123]([sp])$")


def _lookup_items(word: str) -> list:
    raw = get_lexique().lexique.get(word)
    if raw is None:
        return []
    return raw if isinstance(raw, list) else [raw]


def _item_freq(item) -> float:
    try:
        return float(item.freqlivres)
    except (TypeError, ValueError):
        return 0.0


def _to_prononciation(item) -> Prononciation:
    nb_syll = item.nbsyll if any(ch in LEXIQUE_VOWELS for ch in item.phon) else 0
    return Prononciation(
        ortho=item.ortho,
        phon=item.phon,
        syll=item.syll,
        nb_syll=nb_syll,
    )


def _unique_prononciations(items: list) -> list[Prononciation]:
    best_freq: dict[Prononciation, float] = {}
    for item in items:
        pron = _to_prononciation(item)
        freq = _item_freq(item)
        if pron not in best_freq or freq > best_freq[pron]:
            best_freq[pron] = freq

    return sorted(
        best_freq,
        key=lambda pron: (-best_freq[pron], pron.phon),
    )


def _narrow(items: list, predicate) -> list:
    filtered = [item for item in items if predicate(item)]
    return filtered if filtered else items


def _matches_upos(item, pos: GrammaticalCategory) -> bool:
    allowed = LEXIQUE_TO_UPOS.get(item.cgram)
    if allowed is None:
        allowed = LEXIQUE_TO_UPOS.get(item.cgram.split(":")[0])
    return allowed is not None and pos in allowed


def _infover_matches_number(infover: str, expected: str) -> bool:
    tags = [tag.strip() for tag in infover.strip().strip('"').split(";") if tag.strip()]
    if not tags:
        return True
    for tag in tags:
        match = _FINITE_NUMBER_RE.search(tag)
        if match is None or match.group(1) == expected:
            return True
    return False


def _matches_feats(item, feats: dict[str, str]) -> bool:
    number = feats.get("Number")
    if number == "Sing":
        if item.nombre not in ("s", ""):
            return False
        if not _infover_matches_number(item.infover, "s"):
            return False
    elif number == "Plur":
        if item.nombre not in ("p", ""):
            return False
        if not _infover_matches_number(item.infover, "p"):
            return False

    gender = feats.get("Gender")
    if gender == "Masc" and item.genre not in ("m", ""):
        return False
    if gender == "Fem" and item.genre not in ("f", ""):
        return False

    return True


def _drop_final_schwa(pron: Prononciation, surface: str) -> Prononciation:
    phon = pron.phon[:-1] if pron.phon.endswith("°") else pron.phon
    syll = pron.syll
    nb_syll = pron.nb_syll

    if syll.endswith("°"):
        parts = syll.split("-")
        last = parts[-1][:-1]
        if len(parts) > 1 and not any(ch in LEXIQUE_VOWELS for ch in last):
            parts = parts[:-2] + [parts[-2] + last]
            nb_syll = max(0, nb_syll - 1)
        else:
            parts[-1] = last
        syll = "-".join(parts)

    return Prononciation(
        ortho=surface,
        phon=phon,
        syll=syll,
        nb_syll=nb_syll,
        is_estimated=pron.is_estimated,
    )


def _resolve_elision(normalized_word: str, token: Token) -> list[Prononciation]:
    clitic = ELIDED_CLITICS.get(normalized_word)
    if clitic is not None:
        return [clitic]

    if token.lemma:
        lemma_word = token.lemma.lower().replace("’", "'")
        items = _lookup_items(lemma_word)
        if items:
            items = _narrow(items, lambda it: _matches_upos(it, token.pos))
            return [
                _drop_final_schwa(p, normalized_word)
                for p in _unique_prononciations(items)
            ]

    base = normalized_word[:-1]
    if base:
        est = estimate_prononciation(base, pos=token.pos)
        if est is not None:
            return [_drop_final_schwa(est, normalized_word)]

    return []


def _resolve_hyphenated_compound(
    normalized_word: str,
    token: Token,
) -> list[Prononciation]:
    parts = [part for part in normalized_word.split("-") if part]
    if not parts:
        return []

    phons: list[str] = []
    sylls: list[str] = []
    total_syll = 0
    for part in parts:
        items = _lookup_items(part)
        if items:
            pron = _unique_prononciations(items)[0]
        else:
            pron = estimate_prononciation(part, pos=token.pos)
            if pron is None:
                return []
        phons.append(pron.phon)
        sylls.append(pron.syll)
        total_syll += pron.nb_syll

    if total_syll == 0:
        return []

    return [
        Prononciation(
            ortho=normalized_word,
            phon="".join(phons),
            syll="-".join(sylls),
            nb_syll=total_syll,
            is_estimated=True,
        )
    ]


def _select_prononciations(items: list, token: Token) -> list[Prononciation]:
    candidates = _unique_prononciations(items)
    if len(candidates) == 1:
        return candidates

    items = _narrow(items, lambda it: _matches_upos(it, token.pos))
    candidates = _unique_prononciations(items)
    if len(candidates) == 1:
        return candidates

    if token.lemma:
        lemma_lower = token.lemma.lower()
        items = _narrow(items, lambda it: it.lemme.lower() == lemma_lower)
        candidates = _unique_prononciations(items)
        if len(candidates) == 1:
            return candidates

    if token.feats:
        items = _narrow(items, lambda it: _matches_feats(it, token.feats))
        candidates = _unique_prononciations(items)

    return candidates


def _resolve_hyphenated_clitic(
    normalized_word: str,
    token: Token,
) -> list[Prononciation]:
    if normalized_word.startswith("-t-"):
        base_word = normalized_word[3:]
        prefix = "t"
    else:
        base_word = normalized_word.lstrip("-")
        prefix = ""

    if not base_word:
        return []

    items = _lookup_items(base_word)
    if not items:
        return []

    selected = _select_prononciations(items, token)
    return [
        Prononciation(
            ortho=normalized_word,
            phon=f"{prefix}{pron.phon}",
            syll=f"{prefix}{pron.syll}",
            nb_syll=pron.nb_syll,
        )
        for pron in selected
    ]


def get_prononciations(token: Token) -> list[Prononciation]:
    if token.pos == GrammaticalCategory.PUNCT:
        return []

    word = token.token.lower().replace("’", "'")
    items = _lookup_items(word)

    if not items:
        if word.endswith("'"):
            return _resolve_elision(word, token)
        if word.startswith("-"):
            return _resolve_hyphenated_clitic(word, token)
        if "-" in word:
            return _resolve_hyphenated_compound(word, token)
        est = estimate_prononciation(word, pos=token.pos)
        return [est] if est is not None else []

    return _select_prononciations(items, token)


def get_best_prononciation(token: Token) -> Prononciation | None:
    prononciations = get_prononciations(token)
    return prononciations[0] if prononciations else None


def enrich_poem_phonetics(poem: Poem) -> Poem:
    for stanza in poem.stanzas:
        for verse in stanza.verses:
            for token in verse.tokens:
                token.prononciations = get_prononciations(token)
    return poem
