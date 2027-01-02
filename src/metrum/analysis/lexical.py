import math
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

import numpy as np

from metrum.analysis.figures.imagery import load_antonyms
from metrum.analysis.figures.models import FigureSpan
from metrum.analysis.figures.syntax import (
    build_poem_token_spans,
    spans_for_tokens,
)
from metrum.core.models import GrammaticalCategory, Poem, Token, Verse
from metrum.core.semantics import (
    _CONCEPT_STOP_LEMMAS,
    centered_word_vector,
    get_concept_nouns_index,
)
from metrum.paths import DEFAULT_THESAURUS_PATH

_LEXICAL_FIELD_POS: frozenset[GrammaticalCategory] = frozenset(
    {
        GrammaticalCategory.NOUN,
        GrammaticalCategory.ADJ,
        GrammaticalCategory.VERB,
        GrammaticalCategory.ADV,
    }
)
_LEXICAL_FIELD_STOP_LEMMAS: frozenset[str] = frozenset(
    {
        "être",
        "avoir",
        "faire",
        "dire",
        "aller",
        "voir",
        "pouvoir",
        "vouloir",
        "devoir",
        "venir",
        "prendre",
        "mettre",
        "donner",
        "passer",
        "laisser",
        "sortir",
        "rester",
        "devenir",
        "sembler",
        "trouver",
        "rendre",
        "savoir",
        "tout",
        "autre",
        "même",
        "plus",
        "bien",
        "très",
        "encore",
        "aussi",
        "comme",
        "alors",
        "toujours",
        "jamais",
        "rien",
        "peu",
        "beaucoup",
        "chose",
        "parfois",
    }
)


@dataclass
class LexicalField:
    label: str
    lemmas: list[str]
    words: list[str]
    cohesion: float
    verse_indexes: list[int]
    line_numbers: list[int]
    stanza_indexes: list[int]
    spans: list[FigureSpan] = field(default_factory=list)
    noun_count: int = 0
    pairwise_cohesion: float = 0.0


@dataclass
class LexicalAnalysis:
    nb_tokens: int
    nb_words: int
    nb_punctuation: int
    nb_distinct_words: int

    word_freq: dict[str, int]
    lemma_freq: dict[str, int]
    lexical_fields: list[LexicalField] = field(default_factory=list)


@lru_cache(maxsize=2)
def _load_thesaurus_neighbors(path_str: str) -> dict[str, frozenset[str]]:
    """Charge (avec cache) les voisins directs simples depuis ``thes_fr.dat``.

    Lecteur léger autonome pour éviter toute dépendance ``analysis -> rewriting``.
    """
    path = Path(path_str)
    if not path.is_file():
        return {}

    raw_bytes = path.read_bytes()
    lines_bytes = raw_bytes.splitlines()
    if not lines_bytes:
        return {}

    encoding = lines_bytes[0].decode("ascii", errors="ignore").strip() or "utf-8"
    lines = raw_bytes.decode(encoding, errors="replace").splitlines()

    neighbors: dict[str, set[str]] = {}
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
        syn_set: set[str] = set()

        for offset in range(1, sense_count + 1):
            if cursor + offset >= total_lines:
                break
            row_parts = lines[cursor + offset].split("|")
            if len(row_parts) < 2:
                continue

            first_field = row_parts[0].strip()
            raw_syns = (
                row_parts[1:]
                if first_field.startswith("(") and first_field.endswith(")")
                else row_parts
            )
            for raw in raw_syns:
                cleaned = raw.strip().lower()
                if len(cleaned) > 2 and " " not in cleaned:
                    syn_set.add(cleaned)

        if headword and syn_set:
            neighbors.setdefault(headword, set()).update(syn_set)

        cursor += sense_count + 1

    return {word: frozenset(syns) for word, syns in neighbors.items()}


@lru_cache(maxsize=1)
def _get_concept_thesaurus_sets() -> tuple[
    np.ndarray, list[tuple[str, float]], list[frozenset[str]]
]:
    c_mat, c_entries = get_concept_nouns_index()
    thes = _load_thesaurus_neighbors(str(DEFAULT_THESAURUS_PATH.resolve()))
    c_syns = [thes.get(ortho.lower(), frozenset()) for ortho, _ in c_entries]
    return c_mat, c_entries, c_syns


def _thesaurus_bonus(
    word_a: str,
    syns_a: frozenset[str],
    word_b: str,
    syns_b: frozenset[str],
) -> float:
    if word_b in syns_a or word_a in syns_b:
        return 0.25
    shared = len(syns_a & syns_b)
    if shared >= 2:
        return min(0.24, 0.08 * shared)
    return 0.0


def analyze(tokens: list[Token]) -> LexicalAnalysis:
    nb_words = 0
    nb_punctuation = 0
    nb_distinct_words = 0

    word_freq: dict[str, int] = {}
    lemma_freq: dict[str, int] = {}

    for token in tokens:
        if token.pos == GrammaticalCategory.PUNCT:
            nb_punctuation += 1
        else:
            nb_words += 1

            normalized_token = token.token.lower()
            if normalized_token in word_freq:
                word_freq[normalized_token] += 1
            else:
                word_freq[normalized_token] = 1
                nb_distinct_words += 1

            if token.lemma is not None:
                if token.lemma in lemma_freq:
                    lemma_freq[token.lemma] += 1
                else:
                    lemma_freq[token.lemma] = 1

    return LexicalAnalysis(
        nb_tokens=len(tokens),
        nb_words=nb_words,
        nb_punctuation=nb_punctuation,
        nb_distinct_words=nb_distinct_words,
        word_freq=word_freq,
        lemma_freq=lemma_freq,
    )


def extract_lexical_fields(
    poem: Poem,
    *,
    min_affinity: float = 0.41,
    min_words: int = 2,
    max_fields: int = 5,
) -> list[LexicalField]:
    """Détecte des champs lexicaux ouverts (sans liste de thèmes figée).

    Projette les lemmes du poème sur les noms communs dominants de ``Lexique383``
    en combinant embeddings Stanza centrés (anti-anisotropie), pont sémantique
    via ``data/thes_fr.dat``, exclusion des antonymes et contrôle de cohésion
    interne paire-à-paire.
    """
    if not poem.stanzas or not any(s.verses for s in poem.stanzas):
        return []

    thes = _load_thesaurus_neighbors(str(DEFAULT_THESAURUS_PATH.resolve()))
    by_lemma: dict[str, dict] = {}
    for stanza in poem.stanzas:
        for verse in stanza.verses:
            for tok in verse.tokens:
                if tok.pos not in _LEXICAL_FIELD_POS:
                    continue
                lem = (tok.lemma or tok.token).lower()
                if len(lem) <= 2 or lem in _LEXICAL_FIELD_STOP_LEMMAS:
                    continue
                entry = by_lemma.get(lem)
                if entry is None:
                    vec = centered_word_vector(lem)
                    if vec is None:
                        vec = centered_word_vector(tok.token)
                    if vec is None:
                        continue
                    entry = {
                        "lemma": lem,
                        "vec": vec,
                        "syns": thes.get(lem, frozenset()),
                        "is_noun": tok.pos == GrammaticalCategory.NOUN,
                        "pairs": [],
                        "stanzas": set(),
                        "words": [],
                    }
                    by_lemma[lem] = entry
                elif tok.pos == GrammaticalCategory.NOUN:
                    entry["is_noun"] = True
                entry["pairs"].append((verse, tok))
                entry["stanzas"].add(stanza.index)
                if tok.token.lower() not in {w.lower() for w in entry["words"]}:
                    entry["words"].append(tok.token)

    lemmas = list(by_lemma.keys())
    if len(lemmas) < min_words:
        return []

    p_vecs = np.stack([by_lemma[lem]["vec"] for lem in lemmas])
    p_pair_sim = (p_vecs @ p_vecs.T).astype(np.float32)
    n_lems = len(lemmas)
    for i in range(n_lems):
        lem_i = lemmas[i]
        syns_i = by_lemma[lem_i]["syns"]
        for j in range(i + 1, n_lems):
            lem_j = lemmas[j]
            bonus = _thesaurus_bonus(lem_i, syns_i, lem_j, by_lemma[lem_j]["syns"])
            if bonus > 0.0:
                val = min(1.0, float(p_pair_sim[i, j]) + bonus)
                p_pair_sim[i, j] = val
                p_pair_sim[j, i] = val

    c_mat, c_entries, c_syns = _get_concept_thesaurus_sets()
    existing_concepts = {ortho.lower() for ortho, _ in c_entries}
    extra_entries: list[tuple[str, float]] = []
    extra_vecs: list[np.ndarray] = []
    extra_syns: list[frozenset[str]] = []
    for lem in lemmas:
        ent = by_lemma[lem]
        if (
            ent["is_noun"]
            and lem not in existing_concepts
            and lem not in _CONCEPT_STOP_LEMMAS
        ):
            extra_entries.append((lem, 10.0))
            extra_vecs.append(ent["vec"])
            extra_syns.append(ent["syns"])

    if extra_entries:
        extra_mat = np.stack(extra_vecs)
        all_mat = (
            np.concatenate([c_mat, extra_mat], axis=0)
            if c_mat.shape[0] > 0
            else extra_mat
        )
        all_entries = [*c_entries, *extra_entries]
        all_syns = [*c_syns, *extra_syns]
    else:
        all_mat = c_mat
        all_entries = c_entries
        all_syns = c_syns

    if all_mat.shape[0] == 0:
        return []

    emb_sims = all_mat @ p_vecs.T
    antonyms = load_antonyms()
    poem_lem_set = set(lemmas)
    candidates: list[
        tuple[float, str, float, float, int, list[tuple[int, str, float, bool]]]
    ] = []

    for ci, (ortho, freq) in enumerate(all_entries):
        cname = ortho.lower()
        csyn = all_syns[ci]
        cant = antonyms.get(cname, frozenset())
        row = emb_sims[ci]

        hits: list[tuple[int, str, float, bool]] = []
        ant_conflict = False
        for j, lem in enumerate(lemmas):
            if lem in cant:
                ant_conflict = True
                continue
            es = float(row[j])
            is_noun = by_lemma[lem]["is_noun"]
            if lem == cname:
                aff = 0.72
                raw_es = 1.0
                has_thes = True
            else:
                bonus = _thesaurus_bonus(cname, csyn, lem, by_lemma[lem]["syns"])
                has_thes = bonus > 0.0
                aff = min(0.95, es + bonus)
                raw_es = es

            if (aff >= min_affinity and raw_es >= 0.28) or (
                has_thes and aff >= 0.36 and raw_es >= 0.12
            ):
                hits.append((j, lem, aff, is_noun))

        if len(hits) < min_words or not any(h[3] for h in hits):
            continue
        non_self = [h[2] for h in hits if h[1] != cname]
        if not non_self or max(non_self) < 0.43:
            continue

        idxs = [h[0] for h in hits]
        if len(idxs) >= 3:
            sub = p_pair_sim[np.ix_(idxs, idxs)]
            kept: list[tuple[int, str, float, bool]] = []
            for k, h in enumerate(hits):
                max_other = max(
                    float(sub[k, m]) for m in range(len(hits)) if m != k
                )
                if max_other >= 0.22 or h[2] >= 0.55:
                    kept.append(h)
            hits = kept
            if len(hits) < min_words or not any(h[3] for h in hits):
                continue
            idxs = [h[0] for h in hits]

        sub = p_pair_sim[np.ix_(idxs, idxs)]
        pair_count = len(idxs) * (len(idxs) - 1)
        pair_coh = float((sub.sum() - len(idxs)) / pair_count)
        if pair_coh < 0.20:
            continue

        mean_aff = sum(h[2] for h in hits) / len(hits)
        noun_count = sum(1 for h in hits if h[3])
        score = (
            sum(h[2] * (1.15 if h[3] else 0.85) for h in hits)
            + 0.11 * math.log1p(freq)
            + (0.20 if cname in poem_lem_set else 0.0)
            - (0.40 if ant_conflict else 0.0)
        )
        hits.sort(key=lambda h: -h[2])
        candidates.append((score, ortho, mean_aff, pair_coh, noun_count, hits))

    candidates.sort(key=lambda c: -c[0])
    selected: list[
        tuple[float, str, float, float, int, list[tuple[int, str, float, bool]]]
    ] = []
    for cand in candidates:
        c_set = {h[1] for h in cand[5]}
        redundant = False
        for sel in selected:
            s_set = {h[1] for h in sel[5]}
            overlap = len(c_set & s_set) / min(len(c_set), len(s_set))
            if overlap >= 0.5:
                redundant = True
                break
        if not redundant:
            selected.append(cand)
        if len(selected) >= max_fields:
            break

    token_spans = build_poem_token_spans(poem)
    fields: list[LexicalField] = []
    for _, ortho, mean_aff, pair_coh, noun_count, hits in selected:
        label = ortho[:1].upper() + ortho[1:]
        cl_lemmas = [h[1] for h in hits]
        all_pairs: list[tuple[Verse, Token]] = []
        words_display: list[str] = []
        stanza_set: set[int] = set()
        for lem in cl_lemmas:
            ent = by_lemma[lem]
            all_pairs.extend(ent["pairs"])
            stanza_set.update(ent["stanzas"])
            words_display.append(ent["words"][0])

        verse_indexes = sorted({v.index for v, _ in all_pairs})
        line_numbers = sorted(
            {v.line_number for v, _ in all_pairs if v.line_number is not None}
        )
        stanza_indexes = sorted(stanza_set)
        spans = spans_for_tokens(all_pairs, token_spans)

        fields.append(
            LexicalField(
                label=label,
                lemmas=cl_lemmas,
                words=words_display,
                cohesion=round(mean_aff, 2),
                verse_indexes=verse_indexes,
                line_numbers=line_numbers,
                stanza_indexes=stanza_indexes,
                spans=spans,
                noun_count=noun_count,
                pairwise_cohesion=round(pair_coh, 2),
            )
        )

    fields.sort(key=lambda f: (-len(f.lemmas), -f.cohesion, f.label.lower()))
    return fields
