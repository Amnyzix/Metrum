"""Moteur sémantique léger basé sur les embeddings pré-entraînés de Stanza.

Réutilise directement les vecteurs français déjà chargés par Stanza
(250 000 mots × 100 dimensions, 100 % local, aucune dépendance externe en plus)
et charge ses listes de mots-pivots depuis ``data/semantic_seeds_fr.json``.
"""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

import numpy as np

from metrum.core.models import GrammaticalCategory, Token
from metrum.core.tokenizer import get_stanza_pretrain
from metrum.paths import DEFAULT_SEMANTIC_SEEDS_PATH


@lru_cache(maxsize=2)
def _load_semantic_seeds_cached(path_str: str) -> dict:
    path = Path(path_str)
    if not path.is_file():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def load_semantic_seeds(path: Path = DEFAULT_SEMANTIC_SEEDS_PATH) -> dict:
    """Charge (avec cache) les seeds vectoriels depuis ``path``."""
    return _load_semantic_seeds_cached(str(path.resolve()))


def get_human_body_parts() -> frozenset[str]:
    seeds = load_semantic_seeds()
    return frozenset(seeds.get("human_body_parts", ()))


@lru_cache(maxsize=1)
def _load_embedding_space() -> tuple[np.ndarray, dict[str, int]]:
    """Charge et normalise L2 la matrice d'embeddings pré-entraînés de Stanza."""
    pretrain = get_stanza_pretrain()
    emb = pretrain.emb.detach().cpu().numpy().astype(np.float32)
    norms = np.linalg.norm(emb, axis=1, keepdims=True)
    norms[norms == 0] = 1.0
    emb_norm = emb / norms
    word_to_id: dict[str, int] = pretrain.vocab._unit2id
    return emb_norm, word_to_id


def _word_vector(word: str) -> np.ndarray | None:
    emb_norm, word_to_id = _load_embedding_space()
    idx = word_to_id.get(word.lower())
    if idx is None:
        return None
    return emb_norm[idx]


def _build_centroid(words: list[str] | tuple[str, ...]) -> np.ndarray:
    vecs = [v for w in words if (v := _word_vector(w)) is not None]
    centroid = np.mean(vecs, axis=0)
    norm = float(np.linalg.norm(centroid))
    if norm > 0:
        centroid = centroid / norm
    return centroid


@lru_cache(maxsize=1)
def _get_polar_centroids() -> dict[str, tuple[np.ndarray, np.ndarray]]:
    axes = load_semantic_seeds().get("polar_axes", {})
    return {
        name: (_build_centroid(pos_words), _build_centroid(neg_words))
        for name, (pos_words, neg_words) in axes.items()
    }


@lru_cache(maxsize=1)
def _get_animacy_centroids() -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    seeds = load_semantic_seeds()
    return (
        _build_centroid(seeds["human_seeds"]),
        _build_centroid(seeds["animal_seeds"]),
        _build_centroid(seeds["inanim_seeds"]),
    )


@lru_cache(maxsize=1)
def _get_verb_centroids() -> tuple[np.ndarray, np.ndarray]:
    seeds = load_semantic_seeds()
    return (
        _build_centroid(seeds["human_verb_seeds"]),
        _build_centroid(seeds["phys_verb_seeds"]),
    )


@lru_cache(maxsize=1)
def _get_adj_centroids() -> tuple[np.ndarray, np.ndarray]:
    seeds = load_semantic_seeds()
    return (
        _build_centroid(seeds["human_adj_seeds"]),
        _build_centroid(seeds["phys_adj_seeds"]),
    )


@lru_cache(maxsize=1)
def _get_metaphor_centroids() -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    seeds = load_semantic_seeds()
    return (
        _build_centroid(seeds["artefact_seeds"]),
        _build_centroid(seeds["nature_abs_seeds"]),
        _build_centroid(seeds["material_seeds"]),
    )


def token_vector(tok: Token) -> np.ndarray | None:
    """Retourne le vecteur L2-normalisé d'un token (surface ou lemme)."""
    candidates: list[str] = []
    if tok.pos == GrammaticalCategory.VERB:
        if tok.lemma:
            candidates.append(tok.lemma)
        candidates.append(tok.token)
    else:
        candidates.append(tok.token)
        if tok.lemma and tok.lemma.lower() != tok.token.lower():
            candidates.append(tok.lemma)

    for word in candidates:
        vec = _word_vector(word)
        if vec is not None:
            return vec
    return None


def check_polar_opposition(
    tok_a: Token,
    tok_b: Token,
    *,
    min_strength: float = 0.12,
    min_relevance: float = 0.62,
) -> tuple[str, float] | None:
    """Vérifie si deux tokens s'opposent nettement sur un même axe polaire.

    Retourne ``(nom_axe, force)`` ou ``None``.
    """
    vec_a = token_vector(tok_a)
    vec_b = token_vector(tok_b)
    if vec_a is None or vec_b is None:
        return None

    best: tuple[str, float] | None = None
    for axis_name, (pos_c, neg_c) in _get_polar_centroids().items():
        sp_a, sn_a = float(vec_a @ pos_c), float(vec_a @ neg_c)
        sp_b, sn_b = float(vec_b @ pos_c), float(vec_b @ neg_c)
        margin_a = sp_a - sn_a
        margin_b = sp_b - sn_b

        if margin_a * margin_b >= 0:
            continue

        strength = min(abs(margin_a), abs(margin_b))
        relevance = min(max(sp_a, sn_a), max(sp_b, sn_b))
        if strength >= min_strength and relevance >= min_relevance:
            if best is None or strength > best[1]:
                best = (axis_name, round(strength, 3))

    return best


def is_inanimate_noun(tok: Token) -> bool:
    """Indique si un nom relève nettement de l'inanimé (ni humain ni animal)."""
    if tok.pos != GrammaticalCategory.NOUN:
        return False
    vec = token_vector(tok)
    if vec is None:
        return False
    human_c, animal_c, inanim_c = _get_animacy_centroids()
    sim_human = float(vec @ human_c)
    sim_animal = float(vec @ animal_c)
    sim_inanim = float(vec @ inanim_c)
    return sim_inanim >= 0.50 and (sim_inanim - max(sim_human, sim_animal)) >= 0.08


def is_human_action_verb(tok: Token) -> bool:
    """Indique si un verbe évoque typiquement une action humaine/consciente."""
    if tok.pos != GrammaticalCategory.VERB:
        return False
    vec = token_vector(tok)
    if vec is None:
        return False
    human_vc, phys_vc = _get_verb_centroids()
    sim_human = float(vec @ human_vc)
    sim_phys = float(vec @ phys_vc)
    return sim_human >= 0.55 and (sim_human - sim_phys) >= 0.08


def is_human_trait_adj(tok: Token) -> bool:
    """Indique si un adjectif qualifie typiquement un état ou caractère humain."""
    if tok.pos != GrammaticalCategory.ADJ:
        return False
    vec = token_vector(tok)
    if vec is None:
        return False
    human_ac, phys_ac = _get_adj_centroids()
    sim_human = float(vec @ human_ac)
    sim_phys = float(vec @ phys_ac)
    return sim_human >= 0.65 and (sim_human - sim_phys) >= 0.16


def is_metaphoric_n_de_n(head_noun: Token, mod_noun: Token) -> bool:
    """Repère un transfert métaphorique ``N_artefact de N_nature/abstrait``."""
    if (
        head_noun.pos != GrammaticalCategory.NOUN
        or mod_noun.pos != GrammaticalCategory.NOUN
    ):
        return False
    vec_h = token_vector(head_noun)
    vec_m = token_vector(mod_noun)
    if vec_h is None or vec_m is None:
        return False
    art_c, nat_c, mat_c = _get_metaphor_centroids()
    head_art = float(vec_h @ art_c)
    head_nat = float(vec_h @ nat_c)
    mod_nat = float(vec_m @ nat_c)
    mod_mat = float(vec_m @ mat_c)
    return (
        head_art >= 0.58
        and head_art > head_nat
        and mod_nat >= 0.60
        and (mod_nat - mod_mat) >= 0.12
    )


def _cgram_to_fr_pos(cgram: str) -> str:
    base = cgram.split(":")[0]
    if base == "NOM":
        return "nom"
    if base == "ADJ":
        return "adjectif"
    if base in ("VER", "AUX"):
        return "verbe"
    if base == "ADV":
        return "adverbe"
    return "autre"


@lru_cache(maxsize=1)
def _get_lexical_vocab_index() -> tuple[
    np.ndarray, list[tuple[str, str, str, int, float]]
]:
    """Construit la matrice L2-normalisée des lemmes lexicaux de ``Lexique383``."""
    from metrum.core.phonetics import _item_freq, get_lexique

    emb_norm, word_to_id = _load_embedding_space()
    lex = get_lexique().lexique

    best_by_key: dict[
        tuple[str, str], tuple[str, str, str, int, float, int]
    ] = {}
    for ortho, entry in lex.items():
        if len(ortho) < 3 or " " in ortho:
            continue
        vec_idx = word_to_id.get(ortho.lower())
        if vec_idx is None:
            continue
        items = entry if isinstance(entry, list) else [entry]
        for it in items:
            if not it.phon or it.ortho != it.lemme:
                continue
            base = it.cgram.split(":")[0]
            if base not in ("NOM", "ADJ", "VER", "ADV"):
                continue
            freq = _item_freq(it)
            if freq < 1.5:
                continue
            pos_label = _cgram_to_fr_pos(it.cgram)
            key = (it.ortho.lower(), pos_label)
            prev = best_by_key.get(key)
            if prev is None or freq > prev[4]:
                best_by_key[key] = (
                    it.ortho,
                    pos_label,
                    it.phon,
                    int(it.nbsyll or 0),
                    freq,
                    vec_idx,
                )

    entries: list[tuple[str, str, str, int, float]] = []
    vec_ids: list[int] = []
    for word, pos_label, phon, nb_syll, freq, vec_idx in best_by_key.values():
        entries.append((word, pos_label, phon, nb_syll, freq))
        vec_ids.append(vec_idx)

    if not vec_ids:
        return np.empty((0, emb_norm.shape[1]), dtype=np.float32), []
    return emb_norm[vec_ids], entries


_CONCEPT_STOP_LEMMAS: frozenset[str] = frozenset(
    {
        "chose",
        "fait",
        "fois",
        "part",
        "cas",
        "point",
        "coup",
        "sorte",
        "genre",
        "type",
        "fond",
        "bout",
        "côté",
        "reste",
        "suite",
        "fin",
        "manière",
        "façon",
        "raison",
        "cause",
        "effet",
        "place",
        "état",
        "sujet",
        "question",
        "problème",
        "compte",
        "tour",
        "plan",
        "rapport",
        "partie",
        "groupe",
        "nombre",
        "truc",
        "machin",
        "espèce",
        "ensemble",
        "chef",
        "modèle",
        "moyen",
        "sens",
        "forme",
        "objet",
        "terme",
    }
)


@lru_cache(maxsize=1)
def _get_lexical_mean_vector() -> np.ndarray:
    """Moyenne des vecteurs L2-normalisés des lemmes lexicaux de ``Lexique383``."""
    mat, _ = _get_lexical_vocab_index()
    if mat.shape[0] == 0:
        emb_norm, _ = _load_embedding_space()
        return np.zeros((emb_norm.shape[1],), dtype=np.float32)
    return mat.mean(axis=0).astype(np.float32)


def centered_word_vector(word: str) -> np.ndarray | None:
    """Retourne le vecteur centré (anti-anisotropie) et L2-normalisé d'un mot."""
    vec = _word_vector(word)
    if vec is None:
        return None
    centered = vec - _get_lexical_mean_vector()
    norm = float(np.linalg.norm(centered))
    if norm <= 0.0:
        return None
    return (centered / norm).astype(np.float32)


@lru_cache(maxsize=1)
def get_concept_nouns_index() -> tuple[np.ndarray, list[tuple[str, float]]]:
    """Index des noms communs dominants de ``Lexique383`` (vecteurs centrés L2).

    Sert de référentiel ouvert pour nommer et ancrer les champs lexicaux sans
    liste de thèmes figée.
    """
    from metrum.core.phonetics import _item_freq, get_lexique

    emb_norm, word_to_id = _load_embedding_space()
    mean_vec = _get_lexical_mean_vector()
    lex = get_lexique().lexique

    pos_freqs: dict[str, dict[str, float]] = {}
    nom_info: dict[str, tuple[str, float, int]] = {}

    for ortho, entry in lex.items():
        if len(ortho) < 3 or " " in ortho:
            continue
        low = ortho.lower()
        vec_idx = word_to_id.get(low)
        if vec_idx is None:
            continue
        items = entry if isinstance(entry, list) else [entry]
        for it in items:
            if not it.phon or it.ortho != it.lemme:
                continue
            base = it.cgram.split(":")[0]
            freq = _item_freq(it)
            pf = pos_freqs.setdefault(low, {})
            if freq > pf.get(base, 0.0):
                pf[base] = freq
            if base == "NOM" and freq >= 20.0:
                prev = nom_info.get(low)
                if prev is None or freq > prev[1]:
                    nom_info[low] = (it.ortho, freq, vec_idx)

    entries: list[tuple[str, float]] = []
    vecs: list[np.ndarray] = []
    for low, (ortho, freq, vec_idx) in nom_info.items():
        if low in _CONCEPT_STOP_LEMMAS:
            continue
        pf = pos_freqs[low]
        nom_freq = pf.get("NOM", 0.0)
        other_max = max((f for p, f in pf.items() if p != "NOM"), default=0.0)
        if nom_freq < other_max:
            continue
        centered = emb_norm[vec_idx] - mean_vec
        norm = float(np.linalg.norm(centered))
        if norm <= 0.0:
            continue
        entries.append((ortho, freq))
        vecs.append((centered / norm).astype(np.float32))

    if not vecs:
        return np.empty((0, emb_norm.shape[1]), dtype=np.float32), []
    return np.stack(vecs), entries


def find_nearest_lexical_words(
    query: str,
    *,
    top_k: int = 150,
    min_sim: float = 0.40,
    exclude_words: set[str] | None = None,
) -> list[tuple[str, str, str, int, float, float]]:
    """Retourne les plus proches voisins lexicaux (cosinus) dans ``Lexique383``."""
    lowered = query.strip().lower()
    if not lowered:
        return []
    vec = _word_vector(lowered)
    if vec is None:
        return []

    mat, entries = _get_lexical_vocab_index()
    if mat.shape[0] == 0:
        return []

    excluded = {w.lower() for w in (exclude_words or set())}
    excluded.add(lowered)

    sims = mat @ vec
    order = np.argsort(-sims)
    results: list[tuple[str, str, str, int, float, float]] = []
    seen_words: set[tuple[str, str]] = set()
    for idx in order:
        sim = float(sims[idx])
        if sim < min_sim:
            break
        word, pos_label, phon, nb_syll, freq = entries[int(idx)]
        wl = word.lower()
        if wl in excluded or (wl, pos_label) in seen_words:
            continue
        seen_words.add((wl, pos_label))
        results.append((word, pos_label, phon, nb_syll, freq, round(sim, 4)))
        if len(results) >= top_k:
            break
    return results


def find_polar_opposite_words(
    query: str,
    *,
    pos_filter: str | None = None,
    top_k: int = 40,
    min_margin: float = 0.16,
    min_sim: float = 0.60,
) -> list[tuple[str, str, str, int, float, float]]:
    """Trouve des opposés sur l'axe polaire dominant de ``query``."""
    lowered = query.strip().lower()
    if not lowered:
        return []
    vec = _word_vector(lowered)
    if vec is None:
        return []

    best_axis: tuple[np.ndarray, np.ndarray, float] | None = None
    for pos_c, neg_c in _get_polar_centroids().values():
        sp, sn = float(vec @ pos_c), float(vec @ neg_c)
        margin = sp - sn
        if abs(margin) < min_margin or max(sp, sn) < min_sim:
            continue
        if best_axis is None or abs(margin) > best_axis[2]:
            if margin > 0:
                best_axis = (neg_c, pos_c, abs(margin))
            else:
                best_axis = (pos_c, neg_c, abs(margin))

    if best_axis is None:
        return []

    opp_c, same_c, _ = best_axis
    mat, entries = _get_lexical_vocab_index()
    if mat.shape[0] == 0:
        return []

    opp_sims = mat @ opp_c
    same_sims = mat @ same_c
    margins = opp_sims - same_sims
    scores = margins + 0.5 * opp_sims
    order = np.argsort(-scores)

    results: list[tuple[str, str, str, int, float, float]] = []
    for idx in order:
        i = int(idx)
        opp_s = float(opp_sims[i])
        marg = float(margins[i])
        if opp_s < 0.55 or marg < 0.14:
            continue
        word, pos_label, phon, nb_syll, freq = entries[i]
        if word.lower() == lowered:
            continue
        if pos_filter and pos_filter != "all" and pos_label != pos_filter:
            continue
        results.append(
            (word, pos_label, phon, nb_syll, freq, round(float(scores[i]), 4))
        )
        if len(results) >= top_k:
            break
    return results
