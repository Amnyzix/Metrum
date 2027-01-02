"""Outils de réécriture par antonymes (hybride) et par champ lexical (vecteurs)."""

from __future__ import annotations

import math
from collections import defaultdict
from functools import lru_cache
from pathlib import Path

from metrum.analysis.figures.imagery import load_antonyms
from metrum.analysis.rhymes import extract_rhyme_sound, normalize_rhyme_sound
from metrum.core.models import GrammaticalCategory, SyllableMode, Token, Verse
from metrum.core.phonetics import (
    _item_freq,
    _matches_upos,
    _to_prononciation,
    get_lexique,
    lexique_to_ipa,
)
from metrum.core.prosody import count_verse_syllables
from metrum.core.semantics import (
    centered_word_vector,
    find_nearest_lexical_words,
    find_polar_opposite_words,
)
from metrum.paths import (
    DEFAULT_ANTONYMS_PATH,
    DEFAULT_THESAURUS_PATH,
    DEFAULT_WIKTIONARY_ANTONYMS_PATH,
)
from metrum.rewriting.inflection import get_lexique_lemma_index, inflect_candidate
from metrum.rewriting.models import (
    RawSynonym,
    SynonymCandidate,
    SynonymSearchResult,
    WordSynonymCandidate,
    WordSynonymSearchResult,
)
from metrum.rewriting.morphology import find_morphological_antonyms
from metrum.rewriting.synonyms import (
    _cgram_to_fr_pos,
    locate_target,
    score_candidate,
    simulate_in_verse,
)
from metrum.rewriting.thesaurus import load_thesaurus

_FR_POS_TO_UPOS: dict[str, GrammaticalCategory] = {
    "nom": GrammaticalCategory.NOUN,
    "adjectif": GrammaticalCategory.ADJ,
    "verbe": GrammaticalCategory.VERB,
    "adverbe": GrammaticalCategory.ADV,
}


@lru_cache(maxsize=2)
def _load_wiktionary_antonyms_cached(
    path_str: str,
) -> dict[str, list[tuple[str, str | None]]]:
    path = Path(path_str)
    if not path.is_file():
        return {}

    mapping: dict[str, dict[tuple[str, str | None], None]] = defaultdict(dict)
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "|" not in line:
            continue
        parts = [p.strip().lower() for p in line.split("|")]
        if len(parts) < 2:
            continue
        left, right = parts[0], parts[1]
        if not left or not right or left == right:
            continue
        pos_label = parts[2] if len(parts) >= 3 and parts[2] else None
        mapping[left][(right, pos_label)] = None
        mapping[right][(left, pos_label)] = None

    return {key: list(values.keys()) for key, values in mapping.items()}


def load_wiktionary_antonyms(
    path: Path = DEFAULT_WIKTIONARY_ANTONYMS_PATH,
) -> dict[str, list[tuple[str, str | None]]]:
    """Charge (avec cache) les antonymes typés ``mot_a|mot_b|pos``."""
    return _load_wiktionary_antonyms_cached(str(path.resolve()))


def _query_upos_categories(
    lookup_keys: list[str], pos_filter: str | None
) -> set[GrammaticalCategory]:
    if pos_filter and pos_filter != "all":
        cat = _FR_POS_TO_UPOS.get(pos_filter)
        return {cat} if cat is not None else set()

    lex = get_lexique().lexique
    cats: set[GrammaticalCategory] = set()
    for key in lookup_keys:
        raw = lex.get(key)
        if raw is None:
            continue
        items = raw if isinstance(raw, list) else [raw]
        for item in items:
            pos_label = _cgram_to_fr_pos(item.cgram)
            cat = _FR_POS_TO_UPOS.get(pos_label)
            if cat is not None:
                cats.add(cat)
    return cats


def _lookup_keys_for_query(lowered: str) -> tuple[list[str], str]:
    lex = get_lexique().lexique
    lookup_keys: list[str] = [lowered]
    raw_lex = lex.get(lowered)
    if raw_lex is not None:
        seed_items = raw_lex if isinstance(raw_lex, list) else [raw_lex]
        for item in sorted(seed_items, key=_item_freq, reverse=True):
            lem = item.lemme.lower()
            if lem and lem not in lookup_keys:
                lookup_keys.append(lem)
    resolved = lookup_keys[1] if len(lookup_keys) > 1 else lowered
    return lookup_keys, resolved


def _resolve_query_rhyme(
    lookup_keys: list[str],
    tolerant_rhymes: bool,
) -> tuple[str | None, str | None]:
    lex = get_lexique().lexique
    query_rhyme_sound: str | None = None
    for r_key in lookup_keys:
        r_entry = lex.get(r_key)
        if r_entry is None:
            continue
        r_items = r_entry if isinstance(r_entry, list) else [r_entry]
        for r_item in sorted(r_items, key=_item_freq, reverse=True):
            if not r_item.phon:
                continue
            cand_sound = extract_rhyme_sound(r_item.phon)
            if cand_sound is not None:
                query_rhyme_sound = cand_sound
                break
        if query_rhyme_sound is not None:
            break

    if query_rhyme_sound is None:
        return None, None
    return (
        lexique_to_ipa(query_rhyme_sound),
        normalize_rhyme_sound(query_rhyme_sound, tolerant=tolerant_rhymes),
    )


def _direct_synonyms_set(lookup_keys: list[str], thesaurus: dict) -> set[str]:
    direct: set[str] = set()
    for key in lookup_keys:
        for sense in thesaurus.get(key, ()):
            for syn in sense.synonyms:
                if syn and " " not in syn:
                    direct.add(syn.lower())
    return direct


def _collect_antonym_seeds(
    lookup_keys: list[str],
    thesaurus: dict,
    antonyms: dict[str, frozenset[str]],
    *,
    wikt_antonyms: dict[str, list[tuple[str, str | None]]] | None = None,
    pos_filter: str | None = None,
) -> tuple[dict[str, tuple[str, float, int, set[GrammaticalCategory]]], set[str]]:
    """Collecte les antonymes en 4 paliers (directs, morpho, thésaurus, polaires)."""
    excluded = set(lookup_keys)
    direct_syns = _direct_synonyms_set(lookup_keys, thesaurus)
    excluded.update(direct_syns)

    query_cats = _query_upos_categories(lookup_keys, pos_filter)
    wikt_map = wikt_antonyms if wikt_antonyms is not None else {}
    seed_map: dict[str, tuple[str, float, int, set[GrammaticalCategory]]] = {}

    query_vec = None
    for key in lookup_keys:
        vec = centered_word_vector(key)
        if vec is not None:
            query_vec = vec
            break

    vec_cache: dict[str, object] = {}

    def _get_vec(word: str):
        wl = word.lower()
        if wl not in vec_cache:
            vec_cache[wl] = centered_word_vector(wl)
        return vec_cache[wl]

    def _cos_with_vec(vec_a, word_b: str) -> float | None:
        if vec_a is None:
            return None
        vec_b = _get_vec(word_b)
        if vec_b is None:
            return None
        return float(vec_a @ vec_b)

    def _add_seed(
        word: str,
        bonus: float,
        rank: int,
        cats: set[GrammaticalCategory] | None = None,
    ) -> None:
        key = word.lower()
        if not key or " " in key or key in excluded:
            return
        cat_set = set(cats) if cats else set()
        prev = seed_map.get(key)
        if prev is None:
            seed_map[key] = (word, bonus, rank, cat_set)
        else:
            prev_word, prev_bonus, prev_rank, prev_cats = prev
            prev_cats.update(cat_set)
            seed_map[key] = (
                prev_word,
                max(prev_bonus, bonus),
                min(prev_rank, rank),
                prev_cats,
            )

    def _cats_compatible(sense_cats: frozenset[GrammaticalCategory]) -> bool:
        if not query_cats or not sense_cats:
            return True
        return bool(sense_cats & query_cats)

    # Palier 1 : antonymes directs (antonyms_fr.dat + antonyms_wikt_fr.dat)
    direct_ants: list[str] = []
    for key in lookup_keys:
        for ant in sorted(antonyms.get(key, ())):
            if ant not in direct_ants:
                direct_ants.append(ant)
            _add_seed(ant, 5.0, 0)

        for ant, pos_label in wikt_map.get(key, ()):
            if pos_filter and pos_filter != "all" and pos_label is not None:
                if pos_label != pos_filter:
                    continue
            cats: set[GrammaticalCategory] = set()
            if pos_label is not None and pos_label in _FR_POS_TO_UPOS:
                cats.add(_FR_POS_TO_UPOS[pos_label])
            if ant not in direct_ants:
                direct_ants.append(ant)
            _add_seed(ant, 5.0, 0, cats)

    # Palier 1b : dérivation morphologique locale (préfixes privatifs/négatifs)
    for key in lookup_keys:
        for ant, pos_label in find_morphological_antonyms(key, pos_filter=pos_filter):
            cats = set()
            if pos_label in _FR_POS_TO_UPOS:
                cats.add(_FR_POS_TO_UPOS[pos_label])
            if ant not in direct_ants:
                direct_ants.append(ant)
            _add_seed(ant, 4.4, 0, cats)

    # Palier 2a : synonymes des antonymes directs/morpho (POS + anti-dérive)
    if query_vec is not None:
        for ant in direct_ants:
            ant_vec = _get_vec(ant)
            if ant_vec is None:
                continue
            for sense in thesaurus.get(ant, ()):
                if not _cats_compatible(sense.categories):
                    continue
                for rank, syn in enumerate(sense.synonyms[:8]):
                    sl = syn.lower()
                    if " " in sl or sl in excluded:
                        continue
                    sim_q = _cos_with_vec(query_vec, sl)
                    sim_a = _cos_with_vec(ant_vec, sl)
                    if sim_q is None or sim_a is None:
                        continue
                    if sim_q < 0.28 or sim_a < 0.25:
                        continue
                    bonus = 2.2 + 0.8 * max(0.0, sim_q)
                    _add_seed(syn, bonus, rank, set(sense.categories))

    # Palier 2b : si aucun antonyme direct/morpho, antonymes des synonymes proches
    if not direct_ants and query_vec is not None:
        ranked_syns: dict[str, float] = {}
        for key in lookup_keys:
            for sense in thesaurus.get(key, ()):
                if not _cats_compatible(sense.categories):
                    continue
                for syn in sense.synonyms:
                    sl = syn.lower()
                    if not sl or " " in sl or sl in lookup_keys:
                        continue
                    sim_q_syn = _cos_with_vec(query_vec, sl)
                    if sim_q_syn is None or sim_q_syn < 0.35:
                        continue
                    prev_sim = ranked_syns.get(sl)
                    if prev_sim is None or sim_q_syn > prev_sim:
                        ranked_syns[sl] = sim_q_syn

        top_syns = sorted(ranked_syns, key=lambda s: -ranked_syns[s])[:8]

        def _try_add_2b(
            syn_word: str,
            syn_vec,
            ant_word: str,
            base_bonus: float,
            cats: set[GrammaticalCategory] | None = None,
        ) -> None:
            al = ant_word.lower()
            if not al or " " in al or al in excluded:
                return
            sim_q_ant = _cos_with_vec(query_vec, al)
            sim_s_ant = _cos_with_vec(syn_vec, al)
            if sim_q_ant is None or sim_s_ant is None:
                return
            if sim_q_ant < 0.18 or sim_s_ant < 0.15:
                return
            bonus = base_bonus + 0.8 * max(0.0, sim_q_ant)
            _add_seed(ant_word, bonus, 1, cats)

        for syn in top_syns:
            syn_vec = _get_vec(syn)
            if syn_vec is None:
                continue
            for ant in sorted(antonyms.get(syn, ())):
                _try_add_2b(syn, syn_vec, ant, 2.0)
            for ant, pos_label in wikt_map.get(syn, ()):
                if pos_filter and pos_filter != "all" and pos_label is not None:
                    if pos_label != pos_filter:
                        continue
                cats = set()
                if pos_label is not None and pos_label in _FR_POS_TO_UPOS:
                    cats.add(_FR_POS_TO_UPOS[pos_label])
                _try_add_2b(syn, syn_vec, ant, 2.0, cats)
            for ant, pos_label in find_morphological_antonyms(
                syn, pos_filter=pos_filter
            ):
                cats = set()
                if pos_label in _FR_POS_TO_UPOS:
                    cats.add(_FR_POS_TO_UPOS[pos_label])
                _try_add_2b(syn, syn_vec, ant, 1.9, cats)

    # Palier 3 : axes polaires uniquement en filet de secours (si rien trouvé)
    if not seed_map:
        for key in lookup_keys:
            polar_hits = find_polar_opposite_words(
                key, pos_filter=pos_filter, top_k=40
            )
            for rank, (w, _, _, _, _, _) in enumerate(polar_hits):
                _add_seed(w, 1.2, rank)
            if polar_hits:
                break

    return seed_map, excluded


def _check_keeps_rhyme(
    phon: str, query_rhyme_key: str | None, tolerant_rhymes: bool
) -> bool:
    if query_rhyme_key is None:
        return False
    cand_sound = extract_rhyme_sound(phon)
    if cand_sound is None:
        return False
    return (
        normalize_rhyme_sound(cand_sound, tolerant=tolerant_rhymes) == query_rhyme_key
    )


def _contextual_from_seeds(
    verse: Verse,
    token_index: int,
    seed_items: list[tuple[str, int, float]],
    *,
    target_verse_syllables: int | None,
    syllable_mode: SyllableMode,
    require_same_rhyme: bool,
    tolerant_rhymes: bool,
    limit: int,
) -> SynonymSearchResult:
    list_pos, target_token, is_verse_end = locate_target(verse, token_index)
    original_syll_info = count_verse_syllables(verse, mode=syllable_mode)

    if target_token.pos == GrammaticalCategory.PUNCT:
        return SynonymSearchResult(
            verse_index=verse.index,
            token_index=target_token.index,
            original_word=target_token.token,
            original_lemma=target_token.lemma,
            pos=target_token.pos,
            original_verse_syllables=original_syll_info.nb_syll,
            target_verse_syllables=target_verse_syllables,
            syllable_mode=syllable_mode,
            is_verse_end=False,
            candidates=[],
        )

    original_rhyme_key: str | None = None
    if is_verse_end and target_token.best_prononciation is not None:
        orig_sound = extract_rhyme_sound(target_token.best_prononciation.phon)
        if orig_sound is not None:
            original_rhyme_key = normalize_rhyme_sound(
                orig_sound, tolerant=tolerant_rhymes
            )

    lemma_index = get_lexique_lemma_index()
    best_by_word: dict[str, SynonymCandidate] = {}

    for seed_word, rank, bonus in seed_items:
        inflected = inflect_candidate(seed_word, target_token, lemma_index)
        if inflected is None:
            continue
        word, lemma, pron, freq, exact_agreement, same_gender = inflected
        if word.lower() == target_token.token.lower():
            continue

        cand_token = Token(
            token=word,
            index=target_token.index,
            pos=target_token.pos,
            lemma=lemma,
            feats=dict(target_token.feats),
            prononciations=[pron],
        )
        verse_syll, word_syll, keeps_rhyme = simulate_in_verse(
            verse=verse,
            list_pos=list_pos,
            candidate_token=cand_token,
            syllable_mode=syllable_mode,
            original_rhyme_key=original_rhyme_key,
            is_verse_end=is_verse_end,
            tolerant_rhymes=tolerant_rhymes,
        )
        if (
            target_verse_syllables is not None
            and verse_syll != target_verse_syllables
        ):
            continue
        if require_same_rhyme and is_verse_end and keeps_rhyme is not True:
            continue

        raw_syn = RawSynonym(word=seed_word, best_rank=rank)
        score = round(
            score_candidate(
                raw_syn=raw_syn,
                freq=freq,
                exact_agreement=exact_agreement,
                same_gender=same_gender,
                keeps_rhyme=keeps_rhyme,
            )
            + bonus,
            4,
        )
        cand = SynonymCandidate(
            word=word,
            lemma=lemma,
            pos=target_token.pos,
            phon=pron.phon,
            ipa=lexique_to_ipa(pron.phon),
            word_syllables=word_syll,
            verse_syllables=verse_syll,
            delta_syllables=verse_syll - original_syll_info.nb_syll,
            keeps_rhyme=keeps_rhyme,
            exact_agreement=exact_agreement,
            freq=freq,
            score=score,
        )
        dedup_key = word.lower()
        prev = best_by_word.get(dedup_key)
        if prev is None or cand.score > prev.score:
            best_by_word[dedup_key] = cand

    ranked = sorted(
        best_by_word.values(),
        key=lambda c: (-c.score, -c.freq, c.word.lower()),
    )[:limit]

    return SynonymSearchResult(
        verse_index=verse.index,
        token_index=target_token.index,
        original_word=target_token.token,
        original_lemma=target_token.lemma,
        pos=target_token.pos,
        original_verse_syllables=original_syll_info.nb_syll,
        target_verse_syllables=target_verse_syllables,
        syllable_mode=syllable_mode,
        is_verse_end=is_verse_end,
        candidates=ranked,
    )


def find_antonyms_for_word(
    query: str,
    *,
    syllables: int | None = None,
    syllables_min: int | None = None,
    pos: str = "all",
    require_same_rhyme: bool = False,
    tolerant_rhymes: bool = True,
    limit: int = 50,
    thesaurus_path: Path = DEFAULT_THESAURUS_PATH,
    antonyms_path: Path = DEFAULT_ANTONYMS_PATH,
    wikt_antonyms_path: Path = DEFAULT_WIKTIONARY_ANTONYMS_PATH,
) -> WordSynonymSearchResult:
    """Recherche hybride d'antonymes (directs, morpho, thésaurus, polaires)."""
    cleaned = query.strip()
    lowered = cleaned.lower()
    if not lowered:
        return WordSynonymSearchResult(
            found=False, query=cleaned, total_matching=0, candidates=[]
        )

    lookup_keys, resolved_word = _lookup_keys_for_query(lowered)
    thesaurus = load_thesaurus(thesaurus_path)
    antonyms = load_antonyms(antonyms_path)
    wikt_antonyms = load_wiktionary_antonyms(wikt_antonyms_path)
    lex = get_lexique().lexique

    pos_filter = pos if pos != "all" else None
    seed_map, _ = _collect_antonym_seeds(
        lookup_keys,
        thesaurus,
        antonyms,
        wikt_antonyms=wikt_antonyms,
        pos_filter=pos_filter,
    )
    if not seed_map:
        return WordSynonymSearchResult(
            found=False, query=cleaned, resolved_word=resolved_word, candidates=[]
        )

    query_rhyme_ipa, query_rhyme_key = _resolve_query_rhyme(
        lookup_keys, tolerant_rhymes
    )

    best_by_word: dict[str, WordSynonymCandidate] = {}
    for key, (seed_word, bonus, rank, sense_cats) in seed_map.items():
        entry = lex.get(key)
        if entry is None:
            continue
        items = entry if isinstance(entry, list) else [entry]
        if sense_cats:
            matched = [
                it for it in items if any(_matches_upos(it, cat) for cat in sense_cats)
            ]
            if matched:
                items = matched

        for item in items:
            if not item.phon:
                continue
            pos_label = _cgram_to_fr_pos(item.cgram)
            if pos != "all" and pos_label != pos:
                continue
            pron = _to_prononciation(item)
            if syllables is not None and pron.nb_syll != syllables:
                continue
            if syllables_min is not None and pron.nb_syll < syllables_min:
                continue

            keeps_rhyme = _check_keeps_rhyme(
                pron.phon, query_rhyme_key, tolerant_rhymes
            )
            freq = _item_freq(item)
            rank_score = 1.5 / (1.0 + 0.15 * rank)
            freq_score = 0.5 * math.log1p(max(0.0, freq))
            rhyme_score = 1.5 if keeps_rhyme else 0.0
            score = round(bonus + rank_score + freq_score + rhyme_score, 4)

            cand = WordSynonymCandidate(
                word=item.ortho or seed_word,
                lemma=item.lemme.lower(),
                pos=pos_label,
                ipa=lexique_to_ipa(pron.phon),
                syllables=pron.nb_syll,
                freq=freq,
                score=score,
                keeps_rhyme=keeps_rhyme,
            )
            dedup_key = cand.word.lower()
            prev = best_by_word.get(dedup_key)
            if prev is None or (cand.score, cand.freq) > (prev.score, prev.freq):
                best_by_word[dedup_key] = cand

    has_same_rhyme = any(c.keeps_rhyme for c in best_by_word.values())
    ranked = sorted(
        best_by_word.values(),
        key=lambda c: (-c.score, -c.freq, c.word.lower()),
    )
    if require_same_rhyme:
        ranked = [c for c in ranked if c.keeps_rhyme]

    return WordSynonymSearchResult(
        found=True,
        query=cleaned,
        resolved_word=resolved_word,
        query_rhyme_ipa=query_rhyme_ipa,
        has_same_rhyme=has_same_rhyme,
        total_matching=len(ranked),
        candidates=ranked[: max(0, limit)],
    )


def find_antonyms(
    verse: Verse,
    token_index: int,
    *,
    target_verse_syllables: int | None = None,
    syllable_mode: SyllableMode = SyllableMode.METRIC,
    require_same_rhyme: bool = False,
    tolerant_rhymes: bool = True,
    limit: int = 30,
    thesaurus_path: Path = DEFAULT_THESAURUS_PATH,
    antonyms_path: Path = DEFAULT_ANTONYMS_PATH,
    wikt_antonyms_path: Path = DEFAULT_WIKTIONARY_ANTONYMS_PATH,
) -> SynonymSearchResult:
    """Recherche contextuelle d'antonymes accordés et simulés dans le vers."""
    _, target_token, _ = locate_target(verse, token_index)
    lookup_keys = [target_token.token.lower()]
    if target_token.lemma:
        lem = target_token.lemma.lower()
        if lem not in lookup_keys:
            lookup_keys.insert(0, lem)

    thesaurus = load_thesaurus(thesaurus_path)
    antonyms = load_antonyms(antonyms_path)
    wikt_antonyms = load_wiktionary_antonyms(wikt_antonyms_path)
    pos_map = {
        GrammaticalCategory.NOUN: "nom",
        GrammaticalCategory.ADJ: "adjectif",
        GrammaticalCategory.VERB: "verbe",
        GrammaticalCategory.ADV: "adverbe",
    }
    seed_map, _ = _collect_antonym_seeds(
        lookup_keys,
        thesaurus,
        antonyms,
        wikt_antonyms=wikt_antonyms,
        pos_filter=pos_map.get(target_token.pos),
    )
    seed_items = [
        (word, rank, bonus) for word, bonus, rank, _ in seed_map.values()
    ]
    return _contextual_from_seeds(
        verse,
        token_index,
        seed_items,
        target_verse_syllables=target_verse_syllables,
        syllable_mode=syllable_mode,
        require_same_rhyme=require_same_rhyme,
        tolerant_rhymes=tolerant_rhymes,
        limit=limit,
    )


def find_lexical_field_for_word(
    query: str,
    *,
    syllables: int | None = None,
    syllables_min: int | None = None,
    pos: str = "all",
    require_same_rhyme: bool = False,
    tolerant_rhymes: bool = True,
    limit: int = 50,
    antonyms_path: Path = DEFAULT_ANTONYMS_PATH,
) -> WordSynonymSearchResult:
    """Recherche des mots appartenant au champ lexical de ``query`` (Stanza)."""
    cleaned = query.strip()
    lowered = cleaned.lower()
    if not lowered:
        return WordSynonymSearchResult(
            found=False, query=cleaned, total_matching=0, candidates=[]
        )

    lookup_keys, resolved_word = _lookup_keys_for_query(lowered)
    antonyms = load_antonyms(antonyms_path)
    excluded = set(lookup_keys)
    for key in lookup_keys:
        excluded.update(antonyms.get(key, ()))

    neighbors = []
    chosen_term = resolved_word
    for key in lookup_keys:
        hits = find_nearest_lexical_words(
            key, top_k=180, min_sim=0.38, exclude_words=excluded
        )
        if hits:
            neighbors = hits
            chosen_term = key
            break

    if not neighbors:
        return WordSynonymSearchResult(
            found=False, query=cleaned, resolved_word=resolved_word, candidates=[]
        )

    query_rhyme_ipa, query_rhyme_key = _resolve_query_rhyme(
        lookup_keys, tolerant_rhymes
    )

    best_by_word: dict[str, WordSynonymCandidate] = {}
    for word, pos_label, phon, nb_syll, freq, sim in neighbors:
        if pos != "all" and pos_label != pos:
            continue
        if syllables is not None and nb_syll != syllables:
            continue
        if syllables_min is not None and nb_syll < syllables_min:
            continue

        keeps_rhyme = _check_keeps_rhyme(phon, query_rhyme_key, tolerant_rhymes)
        score = round(sim + (0.25 if keeps_rhyme else 0.0), 4)

        cand = WordSynonymCandidate(
            word=word,
            lemma=word.lower(),
            pos=pos_label,
            ipa=lexique_to_ipa(phon),
            syllables=nb_syll,
            freq=freq,
            score=score,
            keeps_rhyme=keeps_rhyme,
        )
        dedup_key = cand.word.lower()
        prev = best_by_word.get(dedup_key)
        if prev is None or (cand.score, cand.freq) > (prev.score, prev.freq):
            best_by_word[dedup_key] = cand

    has_same_rhyme = any(c.keeps_rhyme for c in best_by_word.values())
    ranked = sorted(
        best_by_word.values(),
        key=lambda c: (-c.score, -c.freq, c.word.lower()),
    )
    if require_same_rhyme:
        ranked = [c for c in ranked if c.keeps_rhyme]

    return WordSynonymSearchResult(
        found=True,
        query=cleaned,
        resolved_word=chosen_term,
        query_rhyme_ipa=query_rhyme_ipa,
        has_same_rhyme=has_same_rhyme,
        total_matching=len(ranked),
        candidates=ranked[: max(0, limit)],
    )


def find_lexical_field(
    verse: Verse,
    token_index: int,
    *,
    target_verse_syllables: int | None = None,
    syllable_mode: SyllableMode = SyllableMode.METRIC,
    require_same_rhyme: bool = False,
    tolerant_rhymes: bool = True,
    limit: int = 30,
    antonyms_path: Path = DEFAULT_ANTONYMS_PATH,
) -> SynonymSearchResult:
    """Recherche contextuelle de mots du champ lexical accordés dans le vers."""
    _, target_token, _ = locate_target(verse, token_index)
    lookup_keys = [target_token.token.lower()]
    if target_token.lemma:
        lem = target_token.lemma.lower()
        if lem not in lookup_keys:
            lookup_keys.insert(0, lem)

    antonyms = load_antonyms(antonyms_path)
    excluded = set(lookup_keys)
    for key in lookup_keys:
        excluded.update(antonyms.get(key, ()))

    neighbors = []
    for key in lookup_keys:
        hits = find_nearest_lexical_words(
            key, top_k=150, min_sim=0.38, exclude_words=excluded
        )
        if hits:
            neighbors = hits
            break

    seed_items = [
        (word, rank, round(sim * 3.0, 4))
        for rank, (word, _, _, _, _, sim) in enumerate(neighbors)
    ]
    return _contextual_from_seeds(
        verse,
        token_index,
        seed_items,
        target_verse_syllables=target_verse_syllables,
        syllable_mode=syllable_mode,
        require_same_rhyme=require_same_rhyme,
        tolerant_rhymes=tolerant_rhymes,
        limit=limit,
    )
