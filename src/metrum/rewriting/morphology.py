"""Dérivation morphologique bidirectionnelle d'antonymes français.

Complète les bases lexicales en détectant localement les oppositions par
préfixes privatifs/négatifs validées contre ``Lexique383`` à même catégorie
grammaticale, avec garde-fous contre les faux amis courants.
"""

from __future__ import annotations

from collections.abc import Callable
from functools import lru_cache

from metrum.core.phonetics import _item_freq, get_lexique

_VOWELS_AND_H = frozenset("aeiouyâàéèêëîïôùûh")

_CGRAM_TO_POS: dict[str, str] = {
    "NOM": "nom",
    "ADJ": "adjectif",
    "VER": "verbe",
    "ADV": "adverbe",
}

_MORPH_FALSE_FRIEND_PAIRS: frozenset[frozenset[str]] = frozenset(
    frozenset(pair)
    for pair in (
        ("flammable", "inflammable"),
        ("portant", "important"),
        ("terne", "interne"),
        ("différent", "indifférent"),
        ("différence", "indifférence"),
        ("pression", "impression"),
        ("meuble", "immeuble"),
        ("formation", "information"),
        ("passe", "impasse"),
        ("tendance", "intendance"),
        ("version", "inversion"),
        ("posture", "imposture"),
        ("secte", "insecte"),
        ("fusion", "infusion"),
        ("position", "imposition"),
        ("portation", "importation"),
        ("tension", "intention"),
        ("vention", "invention"),
        ("clusion", "inclusion"),
        ("cision", "incision"),
        ("fection", "infection"),
        ("fluence", "influence"),
        ("astre", "désastre"),
        ("nager", "ménager"),
        ("ange", "mésange"),
        ("moire", "mémoire"),
        ("chant", "méchant"),
        ("prendre", "méprendre"),
        ("prise", "méprise"),
        ("fier", "méfier"),
    )
)

# (prefix, condition_on_base, allowed_pos, min_base_len)
_PrefixRule = tuple[str, Callable[[str], bool], frozenset[str], int]

_PREFIX_RULES: tuple[_PrefixRule, ...] = (
    ("im", lambda b: b[0] in "bpm", frozenset({"adjectif", "adverbe", "nom"}), 4),
    ("il", lambda b: b[0] == "l", frozenset({"adjectif", "adverbe", "nom"}), 4),
    ("ir", lambda b: b[0] == "r", frozenset({"adjectif", "adverbe", "nom"}), 4),
    (
        "in",
        lambda b: b[0] not in "bpmlr",
        frozenset({"adjectif", "adverbe", "nom"}),
        4,
    ),
    (
        "dés",
        lambda b: b[0] in _VOWELS_AND_H,
        frozenset({"verbe", "nom", "adjectif"}),
        4,
    ),
    ("mal", lambda _b: True, frozenset({"adjectif", "nom", "verbe"}), 4),
    (
        "més",
        lambda b: b[0] in _VOWELS_AND_H,
        frozenset({"adjectif", "nom", "verbe"}),
        5,
    ),
    (
        "mé",
        lambda b: b[0] not in _VOWELS_AND_H,
        frozenset({"adjectif", "nom", "verbe"}),
        5,
    ),
    ("non-", lambda _b: True, frozenset({"nom", "adjectif"}), 4),
    ("anti", lambda b: b[0] != "-", frozenset({"nom", "adjectif"}), 4),
)


@lru_cache(maxsize=1)
def _get_lemma_pos_index() -> dict[str, frozenset[str]]:
    """Index ``lemme -> {pos_fr}`` issu de ``Lexique383`` (fréquence >= 0,3)."""
    lex = get_lexique().lexique
    raw: dict[str, set[str]] = {}
    for entry in lex.values():
        items = entry if isinstance(entry, list) else [entry]
        for item in items:
            if not item.phon or item.ortho != item.lemme:
                continue
            pos_fr = _CGRAM_TO_POS.get(item.cgram.split(":")[0])
            if pos_fr is None:
                continue
            if _item_freq(item) < 0.3:
                continue
            raw.setdefault(item.ortho.lower(), set()).add(pos_fr)
    return {word: frozenset(cats) for word, cats in raw.items()}


def _is_blocked_pair(a: str, b: str) -> bool:
    return frozenset((a, b)) in _MORPH_FALSE_FRIEND_PAIRS


def find_morphological_antonyms(
    word: str,
    *,
    pos_filter: str | None = None,
) -> list[tuple[str, str]]:
    """Retourne les antonymes morphologiques bidirectionnels ``[(mot, pos_fr)]``.

    Vérifie l'existence des deux termes dans ``Lexique383`` avec la même
    catégorie grammaticale et filtre les faux amis connus.
    """
    cleaned = word.strip().lower()
    if len(cleaned) < 4:
        return []

    index = _get_lemma_pos_index()
    source_cats = index.get(cleaned)
    if not source_cats:
        return []

    if pos_filter and pos_filter != "all":
        if pos_filter not in source_cats:
            return []
        active_cats = frozenset({pos_filter})
    else:
        active_cats = source_cats

    results: list[tuple[str, str]] = []
    seen: set[tuple[str, str]] = set()

    def _record(candidate: str, cat: str) -> None:
        if candidate == cleaned or _is_blocked_pair(cleaned, candidate):
            return
        key = (candidate, cat)
        if key not in seen:
            seen.add(key)
            results.append(key)

    for prefix, cond, allowed_pos, min_base_len in _PREFIX_RULES:
        compatible = active_cats & allowed_pos
        if not compatible:
            continue

        # Sens direct : base -> préfixe + base
        if len(cleaned) >= min_base_len and cond(cleaned):
            derived = prefix + cleaned
            derived_cats = index.get(derived)
            if derived_cats:
                for cat in sorted(compatible & derived_cats):
                    _record(derived, cat)

        # Sens inverse : préfixe + base -> base
        if cleaned.startswith(prefix):
            base = cleaned[len(prefix) :]
            if len(base) >= min_base_len and cond(base):
                base_cats = index.get(base)
                if base_cats:
                    for cat in sorted(compatible & base_cats):
                        _record(base, cat)

    return results
