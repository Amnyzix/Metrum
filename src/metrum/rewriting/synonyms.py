"""Recherche de synonymes contextualisée pour la poésie française."""

from __future__ import annotations

import math
from pathlib import Path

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
from metrum.paths import DEFAULT_THESAURUS_PATH
from metrum.rewriting.inflection import get_lexique_lemma_index, inflect_candidate
from metrum.rewriting.models import (
    RawSynonym,
    SynonymCandidate,
    SynonymSearchResult,
    WordSynonymCandidate,
    WordSynonymSearchResult,
)
from metrum.rewriting.thesaurus import extract_raw_synonyms, load_thesaurus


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


def locate_target(verse: Verse, token_index: int) -> tuple[int, Token, bool]:
    """Trouve le token cible dans ``verse`` et indique s'il porte la rime."""
    list_pos = -1
    target_token: Token | None = None
    last_word_pos = -1

    for idx, tok in enumerate(verse.tokens):
        if tok.pos != GrammaticalCategory.PUNCT:
            last_word_pos = idx
        if tok.index == token_index:
            list_pos = idx
            target_token = tok

    if target_token is None:
        raise ValueError(
            f"Token d'index {token_index} introuvable dans le vers {verse.index}."
        )

    is_verse_end = (
        target_token.pos != GrammaticalCategory.PUNCT and list_pos == last_word_pos
    )
    return list_pos, target_token, is_verse_end


def simulate_in_verse(
    verse: Verse,
    list_pos: int,
    candidate_token: Token,
    syllable_mode: SyllableMode,
    original_rhyme_key: str | None,
    is_verse_end: bool,
    tolerant_rhymes: bool,
) -> tuple[int, int, bool | None]:
    """Remplace le token cible dans une copie du vers et recalcule la prosodie."""
    simulated_tokens = list(verse.tokens)
    simulated_tokens[list_pos] = candidate_token
    simulated_verse = Verse(
        index=verse.index,
        text=verse.text,
        tokens=simulated_tokens,
        line_number=verse.line_number,
    )
    syll_info = count_verse_syllables(simulated_verse, mode=syllable_mode)

    word_pos = sum(
        1
        for tok in simulated_tokens[:list_pos]
        if tok.pos != GrammaticalCategory.PUNCT
    )
    word_syll = (
        syll_info.token_syllables[word_pos]
        if word_pos < len(syll_info.token_syllables)
        and syll_info.token_syllables[word_pos] is not None
        else (
            candidate_token.best_prononciation.nb_syll
            if candidate_token.best_prononciation is not None
            else 0
        )
    )

    keeps_rhyme: bool | None = None
    if is_verse_end and original_rhyme_key is not None:
        cand_phon = (
            candidate_token.best_prononciation.phon
            if candidate_token.best_prononciation is not None
            else ""
        )
        cand_sound = extract_rhyme_sound(cand_phon)
        cand_key = (
            normalize_rhyme_sound(cand_sound, tolerant=tolerant_rhymes)
            if cand_sound is not None
            else None
        )
        keeps_rhyme = cand_key == original_rhyme_key

    return syll_info.nb_syll, word_syll, keeps_rhyme


def score_candidate(
    raw_syn: RawSynonym,
    freq: float,
    exact_agreement: bool,
    same_gender: bool,
    keeps_rhyme: bool | None,
) -> float:
    agreement_score = 3.0 if exact_agreement else 0.0
    gender_score = 0.8 if same_gender else 0.0
    rank_score = 2.0 / (1.0 + 0.15 * raw_syn.best_rank)
    sense_score = 0.5 * (raw_syn.sense_hits - 1)
    freq_score = 0.6 * math.log1p(max(0.0, freq))
    rhyme_score = 1.5 if keeps_rhyme is True else 0.0
    return round(
        agreement_score
        + gender_score
        + rank_score
        + sense_score
        + freq_score
        + rhyme_score,
        4,
    )


def find_synonyms(
    verse: Verse,
    token_index: int,
    *,
    target_verse_syllables: int | None = None,
    target_word_syllables: int | None = None,
    syllable_mode: SyllableMode = SyllableMode.METRIC,
    require_same_rhyme: bool = False,
    tolerant_rhymes: bool = True,
    limit: int = 20,
    thesaurus_path: Path = DEFAULT_THESAURUS_PATH,
) -> SynonymSearchResult:
    """Recherche des synonymes accordés et filtrés pour un mot d'un vers."""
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

    thesaurus = load_thesaurus(thesaurus_path)
    lemma_index = get_lexique_lemma_index()
    raw_synonyms = extract_raw_synonyms(target_token, thesaurus)

    best_by_word: dict[str, SynonymCandidate] = {}

    for raw_syn in raw_synonyms:
        inflected = inflect_candidate(raw_syn.word, target_token, lemma_index)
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
        if (
            target_word_syllables is not None
            and word_syll != target_word_syllables
        ):
            continue
        if require_same_rhyme and is_verse_end and keeps_rhyme is not True:
            continue

        score = score_candidate(
            raw_syn=raw_syn,
            freq=freq,
            exact_agreement=exact_agreement,
            same_gender=same_gender,
            keeps_rhyme=keeps_rhyme,
        )

        candidate = SynonymCandidate(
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
        existing = best_by_word.get(dedup_key)
        if existing is None or candidate.score > existing.score:
            best_by_word[dedup_key] = candidate

    ranked = sorted(
        best_by_word.values(),
        key=lambda cand: (-cand.score, -cand.freq, cand.word.lower()),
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


def find_synonyms_for_word(
    query: str,
    *,
    syllables: int | None = None,
    syllables_min: int | None = None,
    pos: str = "all",
    require_same_rhyme: bool = False,
    tolerant_rhymes: bool = True,
    limit: int = 50,
    thesaurus_path: Path = DEFAULT_THESAURUS_PATH,
) -> WordSynonymSearchResult:
    """Recherche libre de synonymes à partir d'un mot ou d'une forme fléchie."""
    cleaned = query.strip()
    lowered = cleaned.lower()
    if not lowered:
        return WordSynonymSearchResult(
            found=False,
            query=cleaned,
            total_matching=0,
            candidates=[],
        )

    thesaurus = load_thesaurus(thesaurus_path)
    lex = get_lexique().lexique

    lookup_keys: list[str] = [lowered]
    raw_lex = lex.get(lowered)
    if raw_lex is not None:
        seed_items = raw_lex if isinstance(raw_lex, list) else [raw_lex]
        for item in sorted(seed_items, key=_item_freq, reverse=True):
            lem = item.lemme.lower()
            if lem and lem not in lookup_keys:
                lookup_keys.append(lem)

    senses = []
    resolved_word: str | None = None
    for key in lookup_keys:
        found_senses = thesaurus.get(key)
        if found_senses:
            if resolved_word is None:
                resolved_word = key
            senses.extend(found_senses)

    if not senses:
        return WordSynonymSearchResult(
            found=False,
            query=cleaned,
            total_matching=0,
            candidates=[],
        )

    query_rhyme_sound: str | None = None
    rhyme_lookup_keys = [lowered]
    if resolved_word and resolved_word not in rhyme_lookup_keys:
        rhyme_lookup_keys.append(resolved_word)
    for r_key in rhyme_lookup_keys:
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

    query_rhyme_ipa = (
        lexique_to_ipa(query_rhyme_sound) if query_rhyme_sound is not None else None
    )
    query_rhyme_key = (
        normalize_rhyme_sound(query_rhyme_sound, tolerant=tolerant_rhymes)
        if query_rhyme_sound is not None
        else None
    )

    excluded = set(lookup_keys)
    raw_map: dict[str, tuple[str, int, int, set[GrammaticalCategory]]] = {}
    for sense in senses:
        seen_in_sense: set[str] = set()
        for rank, syn in enumerate(sense.synonyms):
            if not syn or " " in syn:
                continue
            key = syn.lower()
            if key in excluded or key in seen_in_sense:
                continue
            seen_in_sense.add(key)
            existing = raw_map.get(key)
            if existing is None:
                raw_map[key] = (syn, rank, 1, set(sense.categories))
            else:
                _, best_rank, hits, cats = existing
                cats.update(sense.categories)
                raw_map[key] = (syn, min(best_rank, rank), hits + 1, cats)

    best_by_word: dict[str, WordSynonymCandidate] = {}
    for key, (syn_word, best_rank, hits, sense_cats) in raw_map.items():
        entry = lex.get(key)
        if entry is None:
            continue
        items = entry if isinstance(entry, list) else [entry]

        if sense_cats:
            matching_items = [
                it for it in items if any(_matches_upos(it, cat) for cat in sense_cats)
            ]
            if matching_items:
                items = matching_items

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

            keeps_rhyme = False
            if query_rhyme_key is not None:
                cand_sound = extract_rhyme_sound(pron.phon)
                cand_key = (
                    normalize_rhyme_sound(cand_sound, tolerant=tolerant_rhymes)
                    if cand_sound is not None
                    else None
                )
                keeps_rhyme = cand_key == query_rhyme_key

            freq = _item_freq(item)
            rank_score = 2.0 / (1.0 + 0.15 * best_rank)
            sense_score = 0.5 * (hits - 1)
            freq_score = 0.6 * math.log1p(max(0.0, freq))
            rhyme_score = 1.5 if keeps_rhyme else 0.0
            score = round(rank_score + sense_score + freq_score + rhyme_score, 4)

            cand = WordSynonymCandidate(
                word=item.ortho or syn_word,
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
