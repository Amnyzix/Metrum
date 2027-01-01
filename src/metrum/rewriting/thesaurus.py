from functools import lru_cache
from pathlib import Path

from metrum.core.models import GrammaticalCategory, Token
from metrum.paths import DEFAULT_THESAURUS_PATH
from metrum.rewriting.models import RawSynonym, ThesaurusSense

_THES_POS_TO_UPOS: dict[str, set[GrammaticalCategory]] = {
    "nom": {GrammaticalCategory.NOUN},
    "verbe": {GrammaticalCategory.VERB, GrammaticalCategory.AUX},
    "adjectif": {GrammaticalCategory.ADJ},
    "adj": {GrammaticalCategory.ADJ},
    "adverbe": {GrammaticalCategory.ADV},
    "adv": {GrammaticalCategory.ADV},
    "interjection": {GrammaticalCategory.INTJ},
    "pronom": {GrammaticalCategory.PRON},
    "conjonction": {GrammaticalCategory.CCONJ, GrammaticalCategory.SCONJ},
    "preposition": {GrammaticalCategory.ADP},
    "préposition": {GrammaticalCategory.ADP},
    "determinant": {GrammaticalCategory.DET},
    "déterminant": {GrammaticalCategory.DET},
}


def parse_pos_header(raw_pos: str) -> frozenset[GrammaticalCategory]:
    """Convertit un en-tête de catégorie MyThes en ensemble UPOS."""
    cleaned = raw_pos.strip()
    if not (cleaned.startswith("(") and cleaned.endswith(")")):
        return frozenset()

    inner = cleaned[1:-1].strip().lower()
    if not inner or inner == "?":
        return frozenset()

    categories: set[GrammaticalCategory] = set()
    for part in inner.split():
        categories.update(_THES_POS_TO_UPOS.get(part, ()))
    return frozenset(categories)


@lru_cache(maxsize=2)
def _load_thesaurus_cached(path_str: str) -> dict[str, list[ThesaurusSense]]:
    path = Path(path_str)
    raw_bytes = path.read_bytes()
    lines_bytes = raw_bytes.splitlines()
    if not lines_bytes:
        return {}

    encoding = lines_bytes[0].decode("ascii", errors="ignore").strip() or "utf-8"
    lines = raw_bytes.decode(encoding, errors="replace").splitlines()

    index: dict[str, list[ThesaurusSense]] = {}
    cursor = 1
    total_lines = len(lines)

    while cursor < total_lines:
        header = lines[cursor]
        parts = header.split("|")
        if len(parts) != 2 or not parts[1].isdigit():
            cursor += 1
            continue

        headword = parts[0].strip().lower()
        sense_count = int(parts[1])
        senses: list[ThesaurusSense] = []

        for offset in range(1, sense_count + 1):
            if cursor + offset >= total_lines:
                break
            row_parts = lines[cursor + offset].split("|")
            if len(row_parts) < 2:
                continue

            first_field = row_parts[0].strip()
            if first_field.startswith("(") and first_field.endswith(")"):
                categories = parse_pos_header(first_field)
                raw_syns = row_parts[1:]
            else:
                categories = frozenset()
                raw_syns = row_parts

            synonyms = tuple(s.strip() for s in raw_syns if s.strip())
            if synonyms:
                senses.append(ThesaurusSense(categories=categories, synonyms=synonyms))

        if headword and senses:
            index.setdefault(headword, []).extend(senses)

        cursor += sense_count + 1

    return index


def load_thesaurus(
    path: Path = DEFAULT_THESAURUS_PATH,
) -> dict[str, list[ThesaurusSense]]:
    """Charge (avec cache) le thésaurus MyThes depuis ``path``."""
    return _load_thesaurus_cached(str(path.resolve()))


def extract_raw_synonyms(
    token: Token,
    thesaurus: dict[str, list[ThesaurusSense]],
) -> list[RawSynonym]:
    """Extrait les synonymes bruts compatibles avec la catégorie du token."""
    lookup_keys: list[str] = []
    surface_lower = token.token.lower()
    if surface_lower:
        lookup_keys.append(surface_lower)
    if token.lemma:
        lemma_lower = token.lemma.lower()
        if lemma_lower not in lookup_keys:
            lookup_keys.append(lemma_lower)

    all_senses: list[ThesaurusSense] = []
    for key in lookup_keys:
        all_senses.extend(thesaurus.get(key, ()))

    if not all_senses:
        return []

    matching_senses = [
        sense
        for sense in all_senses
        if not sense.categories or token.pos in sense.categories
    ]
    selected_senses = matching_senses if matching_senses else all_senses

    excluded = set(lookup_keys)
    collected: dict[str, RawSynonym] = {}

    for sense in selected_senses:
        seen_in_sense: set[str] = set()
        for rank, syn in enumerate(sense.synonyms):
            if " " in syn or not syn:
                continue
            key = syn.lower()
            if key in excluded or key in seen_in_sense:
                continue
            seen_in_sense.add(key)

            existing = collected.get(key)
            if existing is None:
                collected[key] = RawSynonym(word=syn, best_rank=rank, sense_hits=1)
            else:
                existing.best_rank = min(existing.best_rank, rank)
                existing.sense_hits += 1

    return list(collected.values())
