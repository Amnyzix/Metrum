"""Dictionnaire de rimes basé sur ``Lexique383``.

Permet de chercher des rimes à partir :
1. d'un **mot** (ex. ``chanson``, ou directement un token contextualisé du poème) ;
2. d'une **transcription API** (ex. ``[waʁ]``, ``/ɔ̃/``, ``uʁ``) ;
3. d'un **suffixe ou d'une syllabe orthographique** (ex. ``-oir``, ``-tion``,
   ``ière``, ``eur``).

Les résultats sont classés par défaut par richesse décroissante
(**riches → suffisantes → pauvres**), puis par nombre de phonèmes communs et
fréquence littéraire (``freqlivres``), et peuvent être filtrés par qualité,
genre (masculin/féminin), nombre de syllabes et catégorie grammaticale.
"""

from __future__ import annotations

import math
from collections import Counter, defaultdict
from dataclasses import dataclass
from functools import lru_cache

from metrum.analysis.rhymes import (
    RhymeGender,
    RhymeQuality,
    classify_rhyme_quality,
    common_suffix_length,
    extract_rhyme_sound,
    normalize_rhyme_sound,
)
from metrum.core.g2p import estimate_prononciation
from metrum.core.phonetics import (
    LEXIQUE_SEMIVOWELS,
    LEXIQUE_VOWELS,
    _item_freq,
    _to_prononciation,
    get_lexique,
    lexique_to_ipa,
)
from metrum.rewriting.models import RhymeCandidate, RhymeSearchResult

_TONIC_VOWELS = LEXIQUE_VOWELS - {"°"}
_VALID_LEXIQUE_PHONS = LEXIQUE_VOWELS | LEXIQUE_SEMIVOWELS | frozenset(
    "pbtdkgfvszSZlRmnNG"
)

_MASCULINE_ES_WORDS = frozenset({"les", "des", "mes", "tes", "ses", "ces", "es"})

# Mots-outils proclitiques impropres en fin de vers / comme suggestions de rime.
_EXCLUDED_CGRAMS: frozenset[str] = frozenset(
    {
        "ART:def",
        "ART:ind",
        "ADJ:pos",
        "ADJ:dem",
        "ADJ:ind",
        "ADJ:int",
        "PRE",
        "CON",
        "PRO:per",
        "PRO:rel",
        "PRO:dem",
        "AUX",
    }
)

_IPA_SPECIFIC_MARKERS: tuple[str, ...] = (
    "ɑ̃",
    "ɔ̃",
    "ɛ̃",
    "œ̃",
    "ʁ",
    "ʃ",
    "ʒ",
    "ɛ",
    "ɔ",
    "ø",
    "œ",
    "ɥ",
    "ɲ",
    "ŋ",
    "ə",
)

_IPA_DIGRAPH_TO_LEX: tuple[tuple[str, str], ...] = (
    ("ɑ̃", "@"),
    ("ɔ̃", "§"),
    ("ɛ̃", "5"),
    ("œ̃", "1"),
)

_IPA_CHAR_TO_LEX: dict[str, str] = {
    "ʁ": "R",
    "r": "R",
    "ʃ": "S",
    "ʒ": "Z",
    "ɲ": "N",
    "ŋ": "G",
    "ɛ": "E",
    "ɔ": "O",
    "ø": "2",
    "œ": "9",
    "ɥ": "8",
    "ə": "°",
}

_QUALITY_ORDER: dict[RhymeQuality, int] = {
    RhymeQuality.RICH: 0,
    RhymeQuality.SUFFICIENT: 1,
    RhymeQuality.POOR: 2,
}


@dataclass(frozen=True)
class _IndexEntry:
    word: str
    lemma: str
    pos: str
    phon: str
    rhyme_sound: str
    syllables: int
    gender: RhymeGender
    freq: float


def _map_pos_label(cgram: str) -> str:
    base = cgram.split(":")[0]
    if base == "NOM":
        return "nom"
    if base == "ADJ":
        return "adjectif"
    if base == "VER":
        return "verbe"
    if base == "ADV":
        return "adverbe"
    return "autre"


def _word_rhyme_gender(ortho: str, phon: str, cgram: str) -> RhymeGender:
    word = ortho.lower().lstrip("-")
    if word.endswith("ent"):
        if phon:
            return (
                RhymeGender.MASCULINE if phon.endswith("@") else RhymeGender.FEMININE
            )
        if cgram.startswith("VER"):
            return RhymeGender.FEMININE
        return RhymeGender.MASCULINE
    if word.endswith("es"):
        return (
            RhymeGender.MASCULINE
            if word in _MASCULINE_ES_WORDS
            else RhymeGender.FEMININE
        )
    if word.endswith("e"):
        return RhymeGender.FEMININE
    return RhymeGender.MASCULINE


def ipa_to_lexique(raw: str) -> str | None:
    """Convertit une chaîne API (ex. ``[waʁ]``, ``/ɔ̃/``, ``uʁ``) en code Lexique383."""
    cleaned = raw.strip()
    if (cleaned.startswith("[") and cleaned.endswith("]")) or (
        cleaned.startswith("/") and cleaned.endswith("/")
    ):
        cleaned = cleaned[1:-1]
    cleaned = cleaned.replace(" ", "").replace(".", "").replace("ˈ", "")
    if not cleaned:
        return None

    for digraph, lex_ch in _IPA_DIGRAPH_TO_LEX:
        cleaned = cleaned.replace(digraph, lex_ch)

    out_chars: list[str] = []
    for ch in cleaned:
        mapped = _IPA_CHAR_TO_LEX.get(ch, ch)
        if mapped not in _VALID_LEXIQUE_PHONS:
            return None
        out_chars.append(mapped)

    phon = "".join(out_chars)
    if not any(ch in _TONIC_VOWELS for ch in phon):
        return None
    return phon


@lru_cache(maxsize=1)
def _get_rhyme_index() -> dict[str, tuple[_IndexEntry, ...]]:
    """Construit et met en cache l'index inversé ``rhyme_key -> entrées``."""
    raw_index: dict[str, dict[tuple[str, str], _IndexEntry]] = defaultdict(dict)
    lex = get_lexique().lexique

    for ortho, raw in lex.items():
        if " " in ortho or ortho.endswith("'") or ortho.startswith("-"):
            continue
        items = raw if isinstance(raw, list) else [raw]
        for item in items:
            if not item.phon or item.cgram in _EXCLUDED_CGRAMS:
                continue
            rhyme_sound = extract_rhyme_sound(item.phon)
            if not rhyme_sound:
                continue
            key = normalize_rhyme_sound(rhyme_sound, tolerant=True)
            pos_label = _map_pos_label(item.cgram)
            pron = _to_prononciation(item)
            freq = _item_freq(item)
            gender = _word_rhyme_gender(item.ortho, item.phon, item.cgram)
            entry = _IndexEntry(
                word=item.ortho,
                lemma=item.lemme.lower(),
                pos=pos_label,
                phon=item.phon,
                rhyme_sound=rhyme_sound,
                syllables=pron.nb_syll,
                gender=gender,
                freq=freq,
            )
            dedup_key = (item.ortho.lower(), pos_label)
            existing = raw_index[key].get(dedup_key)
            if existing is None or entry.freq > existing.freq:
                raw_index[key][dedup_key] = entry

    return {
        key: tuple(sorted(entries.values(), key=lambda e: (-e.freq, e.word.lower())))
        for key, entries in raw_index.items()
    }


def _resolve_suffix_phon(suffix: str) -> str | None:
    """Infère le plus long suffixe phonétique commun aux mots terminant par `suffix`."""
    clean = suffix.strip().lstrip("-").lower()
    if not clean:
        return None

    lex = get_lexique().lexique
    matches: list[tuple[float, str]] = []
    for ortho, raw in lex.items():
        if not ortho.endswith(clean) or len(ortho) <= len(clean):
            continue
        items = raw if isinstance(raw, list) else [raw]
        best = max(
            (it for it in items if it.phon),
            key=_item_freq,
            default=None,
        )
        if best is None:
            continue
        matches.append((_item_freq(best), best.phon))

    if not matches:
        return None

    matches.sort(key=lambda pair: -pair[0])
    top = matches[:40]
    weighted = [(math.log1p(max(0.0, freq)) + 0.5, phon) for freq, phon in top]
    total_weight = sum(w for w, _ in weighted)
    if total_weight <= 0:
        return None

    # Prend d'abord la rime (depuis dernière voyelle tonique) majoritaire.
    rhyme_weights: Counter[str] = Counter()
    rhyme_examples: dict[str, str] = {}
    for weight, phon in weighted:
        sound = extract_rhyme_sound(phon)
        if not sound:
            continue
        norm = normalize_rhyme_sound(sound, tolerant=True)
        rhyme_weights[norm] += weight
        rhyme_examples.setdefault(norm, sound)

    if not rhyme_weights:
        return None

    dominant_rhyme_norm, _ = rhyme_weights.most_common(1)[0]
    dominant_rhyme = rhyme_examples[dominant_rhyme_norm]
    compatible = [
        (w, p)
        for w, p in weighted
        if (s := extract_rhyme_sound(p)) is not None
        and normalize_rhyme_sound(s, tolerant=True) == dominant_rhyme_norm
    ]
    compat_weight = sum(w for w, _ in compatible)

    # Étend vers la gauche tant que >= 60 % du poids partage la même terminaison.
    best_suffix = dominant_rhyme
    max_len = min(4, max(len(p) for _, p in compatible))
    for length in range(len(dominant_rhyme) + 1, max_len + 1):
        ext_weights: Counter[str] = Counter()
        ext_examples: dict[str, str] = {}
        for weight, phon in compatible:
            if len(phon) < length:
                continue
            tail = phon[-length:]
            norm_tail = normalize_rhyme_sound(tail, tolerant=True)
            ext_weights[norm_tail] += weight
            ext_examples.setdefault(norm_tail, tail)
        if not ext_weights:
            break
        top_norm, top_w = ext_weights.most_common(1)[0]
        if top_w / compat_weight >= 0.60:
            best_suffix = ext_examples[top_norm]
        else:
            break

    return best_suffix


def _is_explicit_ipa(raw: str) -> bool:
    stripped = raw.strip()
    if (stripped.startswith("[") and stripped.endswith("]")) or (
        stripped.startswith("/") and stripped.endswith("/")
    ):
        return True
    return any(marker in stripped for marker in _IPA_SPECIFIC_MARKERS)


def _resolve_query(
    query: str,
    *,
    phon_override: str | None = None,
    lemma_override: str | None = None,
) -> tuple[str, str | None, RhymeGender | None, str | None, str | None]:
    """Retourne ``(mode, target_phon, query_gender, excluded_word, excluded_lemma)``."""
    cleaned = query.strip()
    if not cleaned:
        return "unknown", None, None, None, None

    if phon_override:
        gender = _word_rhyme_gender(cleaned, phon_override, "")
        excl_word = cleaned.lower()
        excl_lemma = lemma_override.lower() if lemma_override else None
        return "word", phon_override, gender, excl_word, excl_lemma

    if _is_explicit_ipa(cleaned):
        phon = ipa_to_lexique(cleaned)
        if phon:
            return "ipa", phon, None, None, None
        return "unknown", None, None, None, None

    lex = get_lexique().lexique
    lowered = cleaned.lower().replace("’", "'")
    if not lowered.startswith("-") and lowered in lex:
        raw = lex[lowered]
        items = raw if isinstance(raw, list) else [raw]
        valid_items = [it for it in items if it.phon and extract_rhyme_sound(it.phon)]
        if valid_items:
            best = max(valid_items, key=_item_freq)
            gender = _word_rhyme_gender(best.ortho, best.phon, best.cgram)
            return "word", best.phon, gender, lowered, best.lemme.lower()

    suffix_phon = _resolve_suffix_phon(lowered)
    if suffix_phon:
        return "suffix", suffix_phon, None, None, None

    if not lowered.startswith("-"):
        est = estimate_prononciation(lowered)
        if est is not None and extract_rhyme_sound(est.phon):
            gender = _word_rhyme_gender(cleaned, est.phon, "")
            return "word", est.phon, gender, lowered, lowered

    fallback_ipa = ipa_to_lexique(cleaned.lstrip("-"))
    if fallback_ipa:
        return "ipa", fallback_ipa, None, None, None

    return "unknown", None, None, None, None


def find_rhymes(
    query: str,
    *,
    phon_override: str | None = None,
    lemma_override: str | None = None,
    tolerant: bool = True,
    quality: str = "all",
    gender: str = "all",
    syllables: int | None = None,
    syllables_min: int | None = None,
    pos: str = "all",
    offset: int = 0,
    limit: int = 80,
) -> RhymeSearchResult:
    """Recherche des rimes dans ``Lexique383`` par mot, API ou suffixe/syllabe."""
    mode, target_phon, query_gender, excl_word, excl_lemma = _resolve_query(
        query,
        phon_override=phon_override,
        lemma_override=lemma_override,
    )
    if mode == "unknown" or not target_phon:
        return RhymeSearchResult(
            found=False,
            query=query.strip(),
            mode="unknown",
            counts_by_quality={"riche": 0, "suffisante": 0, "pauvre": 0},
            total_matching=0,
            candidates=[],
        )

    target_rhyme_sound = extract_rhyme_sound(target_phon)
    if not target_rhyme_sound:
        return RhymeSearchResult(
            found=False,
            query=query.strip(),
            mode="unknown",
            counts_by_quality={"riche": 0, "suffisante": 0, "pauvre": 0},
            total_matching=0,
            candidates=[],
        )

    rhyme_key = normalize_rhyme_sound(target_rhyme_sound, tolerant=True)
    target_phon_norm = normalize_rhyme_sound(target_phon, tolerant=tolerant)
    target_rhyme_norm = normalize_rhyme_sound(target_rhyme_sound, tolerant=tolerant)
    require_extended_suffix = mode in ("ipa", "suffix") and (
        len(target_phon_norm) > len(target_rhyme_norm)
    )

    pool = _get_rhyme_index().get(rhyme_key, ())
    best_by_word: dict[str, RhymeCandidate] = {}

    for entry in pool:
        word_lower = entry.word.lower()
        if mode == "word":
            if excl_word and word_lower == excl_word:
                continue
            if excl_lemma and entry.lemma == excl_lemma:
                continue

        if not tolerant and entry.rhyme_sound != target_rhyme_sound:
            continue

        if require_extended_suffix:
            cand_norm = normalize_rhyme_sound(entry.phon, tolerant=tolerant)
            if not cand_norm.endswith(target_phon_norm):
                continue

        if gender != "all" and entry.gender.value != gender:
            continue
        if syllables is not None and entry.syllables != syllables:
            continue
        if syllables_min is not None and entry.syllables < syllables_min:
            continue
        if pos != "all" and entry.pos != pos:
            continue

        common = common_suffix_length([target_phon, entry.phon], tolerant=tolerant)
        cand_quality = classify_rhyme_quality(common)

        candidate = RhymeCandidate(
            word=entry.word,
            lemma=entry.lemma,
            pos=entry.pos,
            phon=entry.phon,
            ipa=lexique_to_ipa(entry.phon),
            syllables=entry.syllables,
            gender=entry.gender,
            quality=cand_quality,
            common_phonemes=common,
            freq=entry.freq,
        )
        prev = best_by_word.get(word_lower)
        if prev is None or (
            _QUALITY_ORDER[candidate.quality],
            -candidate.common_phonemes,
            -candidate.freq,
        ) < (
            _QUALITY_ORDER[prev.quality],
            -prev.common_phonemes,
            -prev.freq,
        ):
            best_by_word[word_lower] = candidate

    all_matching = list(best_by_word.values())
    counts_by_quality = {"riche": 0, "suffisante": 0, "pauvre": 0}
    for cand in all_matching:
        counts_by_quality[cand.quality.value] += 1

    filtered = (
        all_matching
        if quality == "all"
        else [cand for cand in all_matching if cand.quality.value == quality]
    )

    ranked = sorted(
        filtered,
        key=lambda cand: (
            _QUALITY_ORDER[cand.quality],
            -cand.common_phonemes,
            -cand.freq,
            cand.word.lower(),
        ),
    )

    start = max(0, offset)
    page_size = max(0, limit)
    page = ranked[start : start + page_size]

    return RhymeSearchResult(
        found=True,
        query=query.strip(),
        mode=mode,
        resolved_phon=target_phon,
        resolved_ipa=lexique_to_ipa(target_phon),
        rhyme_sound_ipa=lexique_to_ipa(target_rhyme_sound),
        query_gender=query_gender,
        counts_by_quality=counts_by_quality,
        total_matching=len(all_matching),
        filtered_total=len(ranked),
        has_more=(start + len(page)) < len(ranked),
        candidates=page,
    )
