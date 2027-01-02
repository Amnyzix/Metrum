"""Outils de réécriture par antonymes (hybride) et par champ lexical (vecteurs)."""

from __future__ import annotations

import math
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
    find_nearest_lexical_words,
    find_polar_opposite_words,
)
from metrum.paths import DEFAULT_ANTONYMS_PATH, DEFAULT_THESAURUS_PATH
from metrum.rewriting.inflection import get_lexique_lemma_index, inflect_candidate
from metrum.rewriting.models import (
    RawSynonym,
    SynonymCandidate,
    SynonymSearchResult,
    WordSynonymCandidate,
    WordSynonymSearchResult,
)
from metrum.rewriting.synonyms import (
    _cgram_to_fr_pos,
    locate_target,
    score_candidate,
    simulate_in_verse,
)
from metrum.rewriting.thesaurus import load_thesaurus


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
    pos_filter: str | None = None,
) -> tuple[dict[str, tuple[str, float, int, set[GrammaticalCategory]]], set[str]]:
    """Collecte les antonymes en 3 paliers (directs, expansion thésaurus, polaires)."""
    excluded = set(lookup_keys)
    direct_syns = _direct_synonyms_set(lookup_keys, thesaurus)
    excluded.update(direct_syns)

    seed_map: dict[str, tuple[str, float, int, set[GrammaticalCategory]]] = {}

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

    # Palier 1 : antonymes directs dans antonyms_fr.dat
    direct_ants: list[str] = []
    for key in lookup_keys:
        for ant in sorted(antonyms.get(key, ())):
            if ant not in direct_ants:
                direct_ants.append(ant)
            _add_seed(ant, 4.0, 0)

    # Palier 2a : synonymes des antonymes directs
    for ant in direct_ants:
        for sense in thesaurus.get(ant, ()):
            for rank, syn in enumerate(sense.synonyms[:15]):
                _add_seed(syn, 2.2, rank, set(sense.categories))

    # Palier 2b : si aucun antonyme direct, antonymes des top synonymes
    if not direct_ants:
        top_syns: list[str] = []
        for key in lookup_keys:
            for sense in thesaurus.get(key, ()):
                for syn in sense.synonyms[:10]:
                    sl = syn.lower()
                    if " " not in sl and sl not in top_syns:
                        top_syns.append(sl)
        for syn in top_syns[:15]:
            for ant in sorted(antonyms.get(syn, ())):
                _add_seed(ant, 2.0, 1)

    # Palier 3 : opposés sur l'axe polaire dominant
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
) -> WordSynonymSearchResult:
    """Recherche hybride d'antonymes (directs, thésaurus et axes polaires)."""
    cleaned = query.strip()
    lowered = cleaned.lower()
    if not lowered:
        return WordSynonymSearchResult(
            found=False, query=cleaned, total_matching=0, candidates=[]
        )

    lookup_keys, resolved_word = _lookup_keys_for_query(lowered)
    thesaurus = load_thesaurus(thesaurus_path)
    antonyms = load_antonyms(antonyms_path)
    lex = get_lexique().lexique

    pos_filter = pos if pos != "all" else None
    seed_map, _ = _collect_antonym_seeds(
        lookup_keys, thesaurus, antonyms, pos_filter=pos_filter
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
