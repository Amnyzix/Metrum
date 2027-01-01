"""Détection automatique de figures de style dans un poème enrichi.

Ce module opère de manière explicable sur un ``Poem`` tokenisé par Stanza
(avec dépendances syntaxiques ``depparse``) et enrichi phonétiquement via
``Lexique383``. Il combine deux niveaux :

- **Règles exactes** (``confidence="certain"``) : répétition & construction
  (anaphore, épiphore, anadiplose, épanadiplose, polyptote, polysyndète,
  énumération), sonorités (allitération, assonance), comparaisons explicites,
  oxymores et antithèses par lexique d'antonymes.
- **Pistes sémantiques** (``confidence="semantic"``) : analyse vectorielle
  légère (embeddings pré-entraînés de Stanza) guidée par la syntaxe pour
  repérer les oxymores/antithèses à distance, les personnifications et les
  métaphores ``N de N`` (ex. *manteau de brume*).
"""

from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from models import (
    FigureCategory,
    FiguresAnalysis,
    GrammaticalCategory,
    Poem,
    Stanza,
    StyleFigure,
    Token,
    Verse,
)
from phonetic_engine import LEXIQUE_SEMIVOWELS, LEXIQUE_VOWELS, lexique_to_ipa
from rhyme_analyzer import normalize_rhyme_sound
from semantic_engine import (
    HUMAN_BODY_PARTS,
    check_polar_opposition,
    is_human_action_verb,
    is_human_trait_adj,
    is_inanimate_noun,
    is_metaphoric_n_de_n,
)

_LEXICAL_POS: frozenset[GrammaticalCategory] = frozenset(
    {
        GrammaticalCategory.NOUN,
        GrammaticalCategory.VERB,
        GrammaticalCategory.ADJ,
        GrammaticalCategory.ADV,
        GrammaticalCategory.PROPN,
    }
)

_POLYPTOTON_POS: frozenset[GrammaticalCategory] = frozenset(
    {
        GrammaticalCategory.NOUN,
        GrammaticalCategory.VERB,
        GrammaticalCategory.ADJ,
        GrammaticalCategory.ADV,
    }
)

_ENUM_POS: frozenset[GrammaticalCategory] = frozenset(
    {
        GrammaticalCategory.NOUN,
        GrammaticalCategory.ADJ,
        GrammaticalCategory.VERB,
    }
)

# Articles et prépositions ultra-fréquents : exigent 3 vers (ou préfixe >= 2 mots)
# pour constituer une anaphore pertinente.
_WEAK_ANAPHORA_WORDS: frozenset[str] = frozenset(
    {"le", "la", "les", "un", "une", "des", "de", "du", "l'", "l’", "d'", "d’"}
)

_COORDINATING_CONJ: frozenset[str] = frozenset({"et", "ou", "ni", "mais"})

_AUX_LEMMAS: frozenset[str] = frozenset({"être", "avoir"})

_NON_SOUND_CHARS: frozenset[str] = LEXIQUE_VOWELS | LEXIQUE_SEMIVOWELS
_VOWELS_NO_SCHWA: frozenset[str] = LEXIQUE_VOWELS - {"°"}

_VERY_FREQUENT_CONSONANTS: frozenset[str] = frozenset({"R", "l", "t", "d", "n"})
_FREQUENT_CONSONANTS: frozenset[str] = frozenset({"s", "k", "p", "m"})
_FREQUENT_VOWELS: frozenset[str] = frozenset({"a", "e", "i", "o"})

_SIMILE_NEXT_POS: frozenset[GrammaticalCategory] = frozenset(
    {
        GrammaticalCategory.DET,
        GrammaticalCategory.NOUN,
        GrammaticalCategory.PROPN,
        GrammaticalCategory.PRON,
        GrammaticalCategory.ADJ,
    }
)

DEFAULT_ANTONYMS_PATH = (
    Path(__file__).resolve().parent.parent / "data" / "antonyms_fr.dat"
)


@lru_cache(maxsize=2)
def _load_antonyms_cached(path_str: str) -> dict[str, frozenset[str]]:
    path = Path(path_str)
    if not path.is_file():
        return {}

    mapping: dict[str, set[str]] = defaultdict(set)
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "|" not in line:
            continue
        left, right = (part.strip().lower() for part in line.split("|", 1))
        if not left or not right or left == right:
            continue
        mapping[left].add(right)
        mapping[right].add(left)

    return {key: frozenset(values) for key, values in mapping.items()}


def load_antonyms(
    path: Path = DEFAULT_ANTONYMS_PATH,
) -> dict[str, frozenset[str]]:
    """Charge (avec cache) le lexique d'antonymes ``mot_a|mot_b`` depuis ``path``."""
    return _load_antonyms_cached(str(path.resolve()))


def _verse_words(verse: Verse) -> list[Token]:
    return [tok for tok in verse.tokens if tok.pos != GrammaticalCategory.PUNCT]


def _token_lemma(tok: Token) -> str:
    return (tok.lemma or tok.token).lower()


def _line_numbers_of(verses: list[Verse]) -> list[int]:
    return [v.line_number for v in verses if v.line_number is not None]


def _common_prefix_len(seq_a: list[str], seq_b: list[str]) -> int:
    limit = min(len(seq_a), len(seq_b))
    count = 0
    while count < limit and seq_a[count] == seq_b[count]:
        count += 1
    return count


def _common_suffix_len(seq_a: list[str], seq_b: list[str]) -> int:
    limit = min(len(seq_a), len(seq_b))
    count = 0
    while count < limit and seq_a[-1 - count] == seq_b[-1 - count]:
        count += 1
    return count


# ===========================================================================
# === Famille 1 : Répétition & construction                               ===
# ===========================================================================


def _detect_anaphoras(poem: Poem) -> list[StyleFigure]:
    figures: list[StyleFigure] = []
    covered_verse_indexes: set[int] = set()

    # Anaphores sur vers consécutifs à l'intérieur d'une strophe.
    for stanza in poem.stanzas:
        verses = stanza.verses
        tokenized = [[t.token.lower() for t in _verse_words(v)] for v in verses]
        i = 0
        while i < len(verses) - 1:
            if not tokenized[i]:
                i += 1
                continue

            prefix_len = _common_prefix_len(tokenized[i], tokenized[i + 1])
            if prefix_len == 0:
                i += 1
                continue

            j = i + 2
            min_prefix = prefix_len
            while j < len(verses):
                nxt = _common_prefix_len(tokenized[i], tokenized[j])
                if nxt == 0:
                    break
                if min(min_prefix, nxt) == 1 and tokenized[i][0] in (
                    _WEAK_ANAPHORA_WORDS
                ):
                    break
                min_prefix = min(min_prefix, nxt)
                j += 1

            run_len = j - i
            first_word = tokenized[i][0]
            valid = (
                run_len >= 2
                and (min_prefix >= 2 or first_word not in _WEAK_ANAPHORA_WORDS)
            ) or run_len >= 3

            if valid:
                run_verses = verses[i:j]
                display_prefix = " ".join(
                    t.token for t in _verse_words(run_verses[0])[:min_prefix]
                )
                figures.append(
                    StyleFigure(
                        figure_type="anaphora",
                        label="Anaphore",
                        category=FigureCategory.REPETITION,
                        description=(
                            f"Reprise de « {display_prefix} » en début de "
                            f"{run_len} vers consécutifs."
                        ),
                        excerpt=" / ".join(v.text for v in run_verses[:3]),
                        verse_indexes=[v.index for v in run_verses],
                        line_numbers=_line_numbers_of(run_verses),
                        stanza_index=stanza.index,
                    )
                )
                covered_verse_indexes.update(v.index for v in run_verses)
                i = j
            else:
                i += 1

    # Anaphores en début de strophes consécutives (>= 2 strophes).
    non_empty_stanzas = [s for s in poem.stanzas if s.verses]
    s_idx = 0
    while s_idx < len(non_empty_stanzas) - 1:
        first_v = non_empty_stanzas[s_idx].verses[0]
        first_toks = [t.token.lower() for t in _verse_words(first_v)]
        if not first_toks:
            s_idx += 1
            continue

        next_v = non_empty_stanzas[s_idx + 1].verses[0]
        next_toks = [t.token.lower() for t in _verse_words(next_v)]
        prefix_len = _common_prefix_len(first_toks, next_toks)
        if prefix_len == 0:
            s_idx += 1
            continue

        end = s_idx + 2
        min_prefix = prefix_len
        while end < len(non_empty_stanzas):
            cand_toks = [
                t.token.lower()
                for t in _verse_words(non_empty_stanzas[end].verses[0])
            ]
            nxt = _common_prefix_len(first_toks, cand_toks)
            if nxt == 0:
                break
            min_prefix = min(min_prefix, nxt)
            end += 1

        run_stanzas = non_empty_stanzas[s_idx:end]
        run_verses = [st.verses[0] for st in run_stanzas]
        first_word = first_toks[0]
        valid = (
            len(run_verses) >= 2
            and (min_prefix >= 2 or first_word not in _WEAK_ANAPHORA_WORDS)
        ) or len(run_verses) >= 3

        if valid and not all(v.index in covered_verse_indexes for v in run_verses):
            display_prefix = " ".join(
                t.token for t in _verse_words(run_verses[0])[:min_prefix]
            )
            figures.append(
                StyleFigure(
                    figure_type="anaphora",
                    label="Anaphore",
                    category=FigureCategory.REPETITION,
                    description=(
                        f"Reprise de « {display_prefix} » en début de "
                        f"{len(run_verses)} strophes consécutives."
                    ),
                    excerpt=" / ".join(v.text for v in run_verses[:3]),
                    verse_indexes=[v.index for v in run_verses],
                    line_numbers=_line_numbers_of(run_verses),
                )
            )
            s_idx = end
        else:
            s_idx += 1

    return figures


def _detect_epiphoras(stanza: Stanza) -> list[StyleFigure]:
    figures: list[StyleFigure] = []
    verses = stanza.verses
    tokenized = [[t.token.lower() for t in _verse_words(v)] for v in verses]
    i = 0
    while i < len(verses) - 1:
        if not tokenized[i]:
            i += 1
            continue
        suffix_len = _common_suffix_len(tokenized[i], tokenized[i + 1])
        if suffix_len == 0:
            i += 1
            continue

        j = i + 2
        min_suffix = suffix_len
        while j < len(verses):
            nxt = _common_suffix_len(tokenized[i], tokenized[j])
            if nxt == 0:
                break
            min_suffix = min(min_suffix, nxt)
            j += 1

        run_verses = verses[i:j]
        words_0 = _verse_words(run_verses[0])
        display_suffix = " ".join(t.token for t in words_0[-min_suffix:])
        figures.append(
            StyleFigure(
                figure_type="epiphora",
                label="Épiphore",
                category=FigureCategory.REPETITION,
                description=(
                    f"Reprise de « {display_suffix} » en fin de "
                    f"{len(run_verses)} vers consécutifs."
                ),
                excerpt=" / ".join(v.text for v in run_verses[:3]),
                verse_indexes=[v.index for v in run_verses],
                line_numbers=_line_numbers_of(run_verses),
                stanza_index=stanza.index,
            )
        )
        i = j

    return figures


def _detect_anadiploses(stanza: Stanza) -> list[StyleFigure]:
    figures: list[StyleFigure] = []
    verses = stanza.verses
    for i in range(len(verses) - 1):
        w1 = _verse_words(verses[i])
        w2 = _verse_words(verses[i + 1])
        if not w1 or not w2:
            continue
        last_tok = w1[-1]
        first_tok = w2[0]
        if last_tok.pos not in _LEXICAL_POS:
            continue
        same_word = last_tok.token.lower() == first_tok.token.lower()
        same_lemma = (
            first_tok.pos in _LEXICAL_POS
            and _token_lemma(last_tok) == _token_lemma(first_tok)
        )
        if same_word or same_lemma:
            pair = [verses[i], verses[i + 1]]
            figures.append(
                StyleFigure(
                    figure_type="anadiplosis",
                    label="Anadiplose",
                    category=FigureCategory.REPETITION,
                    description=(
                        f"« {last_tok.token} » en fin de vers est repris par "
                        f"« {first_tok.token} » au vers suivant."
                    ),
                    excerpt=f"…{last_tok.token} / {first_tok.token}…",
                    verse_indexes=[v.index for v in pair],
                    line_numbers=_line_numbers_of(pair),
                    stanza_index=stanza.index,
                )
            )
    return figures


def _detect_verse_constructions(stanza: Stanza, verse: Verse) -> list[StyleFigure]:
    figures: list[StyleFigure] = []
    words = _verse_words(verse)
    if not words:
        return figures

    line_nums = _line_numbers_of([verse])

    # Épanadiplose : début et fin de vers sur le même mot/lemme lexical.
    if len(words) >= 3:
        first_tok, last_tok = words[0], words[-1]
        if first_tok.pos in _LEXICAL_POS and last_tok.pos in _LEXICAL_POS:
            if (
                first_tok.token.lower() == last_tok.token.lower()
                or _token_lemma(first_tok) == _token_lemma(last_tok)
            ):
                figures.append(
                    StyleFigure(
                        figure_type="epanadiplosis",
                        label="Épanadiplose",
                        category=FigureCategory.REPETITION,
                        description=(
                            f"Le vers s'ouvre sur « {first_tok.token} » et "
                            f"se ferme sur « {last_tok.token} »."
                        ),
                        excerpt=verse.text,
                        verse_indexes=[verse.index],
                        line_numbers=line_nums,
                        stanza_index=stanza.index,
                    )
                )

    # Polyptote : >= 2 formes distinctes d'un même lemme lexical.
    by_lemma: dict[str, list[str]] = defaultdict(list)
    for tok in words:
        if tok.pos not in _POLYPTOTON_POS:
            continue
        lem = _token_lemma(tok)
        if lem in _AUX_LEMMAS or len(lem) <= 1:
            continue
        by_lemma[lem].append(tok.token)

    for lem, surfaces in by_lemma.items():
        unique_lower = list(dict.fromkeys(s.lower() for s in surfaces))
        if len(unique_lower) >= 2:
            shown = list(dict.fromkeys(surfaces))[:4]
            figures.append(
                StyleFigure(
                    figure_type="polyptoton",
                    label="Polyptote",
                    category=FigureCategory.REPETITION,
                    description=(
                        f"Déclinaison du lemme « {lem} » sous plusieurs formes."
                    ),
                    excerpt=", ".join(shown),
                    verse_indexes=[verse.index],
                    line_numbers=line_nums,
                    stanza_index=stanza.index,
                )
            )

    # Polysyndète : >= 3 occurrences d'une même conjonction de coordination.
    conj_counts = Counter(
        tok.token.lower()
        for tok in words
        if tok.token.lower() in _COORDINATING_CONJ
    )
    for conj, count in conj_counts.items():
        if count >= 3:
            figures.append(
                StyleFigure(
                    figure_type="polysyndeton",
                    label="Polysyndète",
                    category=FigureCategory.REPETITION,
                    description=(
                        f"Répétition de la conjonction « {conj} » ({count} fois)."
                    ),
                    excerpt=verse.text,
                    verse_indexes=[verse.index],
                    line_numbers=line_nums,
                    stanza_index=stanza.index,
                )
            )

    # Énumération : >= 2 virgules et >= 3 termes de même catégorie.
    comma_count = sum(1 for tok in verse.tokens if tok.token == ",")
    if comma_count >= 2:
        enum_fig = _detect_enumeration(stanza, verse)
        if enum_fig is not None:
            figures.append(enum_fig)

    return figures


def _detect_enumeration(stanza: Stanza, verse: Verse) -> StyleFigure | None:
    """Détecte une énumération d'au moins 3 termes de même catégorie."""
    segments: list[list[Token]] = [[]]
    for tok in verse.tokens:
        if tok.token in (",", ";"):
            segments.append([])
        elif tok.token.lower() in ("et", "ou", "ni") and segments[-1]:
            segments.append([])
        elif tok.pos != GrammaticalCategory.PUNCT:
            segments[-1].append(tok)

    clean_segments = [seg for seg in segments if seg]
    if len(clean_segments) < 3:
        return None

    best_run: list[tuple[GrammaticalCategory, Token]] = []
    current_run: list[tuple[GrammaticalCategory, Token]] = []

    for seg in clean_segments:
        if (
            len(seg) >= 2
            and seg[0].pos
            in (
                GrammaticalCategory.ADP,
                GrammaticalCategory.SCONJ,
                GrammaticalCategory.CCONJ,
            )
        ):
            seg = seg[1:]
        head: Token | None = None
        if len(seg) == 1 and seg[0].pos in _ENUM_POS:
            head = seg[0]
        elif (
            len(seg) == 2
            and seg[0].pos == GrammaticalCategory.DET
            and seg[1].pos == GrammaticalCategory.NOUN
        ):
            head = seg[1]
        elif (
            len(seg) >= 2
            and seg[-1].pos == GrammaticalCategory.NOUN
            and all(
                t.pos in (GrammaticalCategory.DET, GrammaticalCategory.ADJ)
                for t in seg[:-1]
            )
            and any(t.pos == GrammaticalCategory.DET for t in seg[:-1])
        ):
            head = seg[-1]
        elif (
            len(seg) >= 2
            and seg[0].pos == GrammaticalCategory.DET
            and seg[1].pos == GrammaticalCategory.NOUN
            and len(seg) <= 3
        ):
            head = seg[1]

        if head is not None:
            if not current_run or current_run[-1][0] == head.pos:
                current_run.append((head.pos, head))
            else:
                if len(current_run) > len(best_run):
                    best_run = current_run
                current_run = [(head.pos, head)]
        else:
            if len(current_run) > len(best_run):
                best_run = current_run
            current_run = []

    if len(current_run) > len(best_run):
        best_run = current_run

    if len(best_run) < 3:
        return None

    pos_name = {
        GrammaticalCategory.NOUN: "noms",
        GrammaticalCategory.ADJ: "adjectifs",
        GrammaticalCategory.VERB: "verbes",
    }.get(best_run[0][0], "termes")
    terms = [tok.token for _, tok in best_run]
    return StyleFigure(
        figure_type="enumeration",
        label="Énumération",
        category=FigureCategory.REPETITION,
        description=f"Accumulation de {len(terms)} {pos_name}.",
        excerpt=", ".join(terms),
        verse_indexes=[verse.index],
        line_numbers=_line_numbers_of([verse]),
        stanza_index=stanza.index,
    )


# ===========================================================================
# === Famille 2 : Sonorités (allitération et assonance)                   ===
# ===========================================================================


def _detect_sound_figures(
    stanza: Stanza,
    verse: Verse,
    *,
    tolerant: bool,
) -> list[StyleFigure]:
    figures: list[StyleFigure] = []
    words = _verse_words(verse)
    if len(words) < 3:
        return figures

    cons_counts: Counter[str] = Counter()
    cons_lemmas: dict[str, set[str]] = defaultdict(set)
    cons_lex_lemmas: dict[str, set[str]] = defaultdict(set)
    cons_words: dict[str, list[str]] = defaultdict(list)
    total_cons = 0

    vowel_counts: Counter[str] = Counter()
    vowel_lemmas: dict[str, set[str]] = defaultdict(set)
    vowel_lex_lemmas: dict[str, set[str]] = defaultdict(set)
    vowel_words: dict[str, list[str]] = defaultdict(list)
    total_vowels = 0

    for tok in words:
        pron = tok.best_prononciation
        if pron is None or not pron.phon:
            continue
        lem = _token_lemma(tok)
        is_lexical = tok.pos in _LEXICAL_POS
        seen_c: set[str] = set()
        seen_v: set[str] = set()
        for ch in pron.phon:
            if ch in _VOWELS_NO_SCHWA:
                key = normalize_rhyme_sound(ch, tolerant=tolerant)
                vowel_counts[key] += 1
                total_vowels += 1
                vowel_lemmas[key].add(lem)
                if is_lexical:
                    vowel_lex_lemmas[key].add(lem)
                if key not in seen_v:
                    seen_v.add(key)
                    vowel_words[key].append(tok.token)
            elif ch not in _NON_SOUND_CHARS:
                cons_counts[ch] += 1
                total_cons += 1
                cons_lemmas[ch].add(lem)
                if is_lexical:
                    cons_lex_lemmas[ch].add(lem)
                if ch not in seen_c:
                    seen_c.add(ch)
                    cons_words[ch].append(tok.token)

    line_nums = _line_numbers_of([verse])

    # Allitération : seuils gradués et ancrés sur les mots lexicaux.
    if total_cons > 0:
        qualifying_cons = []
        for ch, count in cons_counts.items():
            density = count / total_cons
            lex_count = len(cons_lex_lemmas[ch])
            all_count = len(cons_lemmas[ch])
            if ch in _VERY_FREQUENT_CONSONANTS:
                ok = count >= 4 and lex_count >= 3 and density >= 0.28
            elif ch in _FREQUENT_CONSONANTS:
                ok = (
                    count >= 4
                    and all_count >= 3
                    and density >= 0.25
                    and (lex_count >= 3 or (lex_count >= 2 and count >= 5))
                )
            else:
                ok = (
                    count >= 3
                    and lex_count >= 2
                    and all_count >= 3
                    and density >= 0.22
                )
            if ok:
                qualifying_cons.append((count, density, ch))
        if qualifying_cons:
            count, density, ch = max(qualifying_cons)
            ipa_sym = lexique_to_ipa(ch)
            shown_words = list(dict.fromkeys(cons_words[ch]))[:6]
            figures.append(
                StyleFigure(
                    figure_type="alliteration",
                    label="Allitération",
                    category=FigureCategory.SOUND,
                    description=(
                        f"Répétition du son [{ipa_sym}] ({count} occurrences, "
                        f"{round(density * 100)} % des consonnes)."
                    ),
                    excerpt=", ".join(shown_words),
                    verse_indexes=[verse.index],
                    line_numbers=line_nums,
                    stanza_index=stanza.index,
                )
            )

    # Assonance : exige au moins 3 lemmes lexicaux distincts et densité >= 35 %.
    if total_vowels > 0:
        qualifying_vowels = []
        for ch, count in vowel_counts.items():
            min_count = 4 if ch in _FREQUENT_VOWELS else 3
            density = count / total_vowels
            if (
                count >= min_count
                and len(vowel_lex_lemmas[ch]) >= 3
                and density >= 0.35
            ):
                qualifying_vowels.append((count, density, ch))
        if qualifying_vowels:
            count, density, ch = max(qualifying_vowels)
            ipa_sym = lexique_to_ipa(ch)
            shown_words = list(dict.fromkeys(vowel_words[ch]))[:6]
            figures.append(
                StyleFigure(
                    figure_type="assonance",
                    label="Assonance",
                    category=FigureCategory.SOUND,
                    description=(
                        f"Répétition du son [{ipa_sym}] ({count} occurrences, "
                        f"{round(density * 100)} % des voyelles)."
                    ),
                    excerpt=", ".join(shown_words),
                    verse_indexes=[verse.index],
                    line_numbers=line_nums,
                    stanza_index=stanza.index,
                )
            )

    return figures


# ===========================================================================
# === Famille 3 : Images & oppositions (comparaison, oxymore, antithèse)  ===
# ===========================================================================


def _detect_simile(stanza: Stanza, verse: Verse) -> StyleFigure | None:
    words = _verse_words(verse)
    if len(words) < 2:
        return None

    cues: list[str] = []
    for i, tok in enumerate(words):
        w = tok.token.lower()
        nxt = words[i + 1] if i + 1 < len(words) else None
        nxt_w = nxt.token.lower() if nxt is not None else ""

        if w == "comme" and nxt is not None and nxt.pos in _SIMILE_NEXT_POS:
            cues.append(f"comme {nxt.token}")
        elif w in ("tel", "telle", "tels", "telles") and nxt is not None:
            if nxt_w in ("que", "qu'", "qu’"):
                cues.append(f"{tok.token} {nxt.token}")
            elif nxt.pos in (GrammaticalCategory.DET, GrammaticalCategory.NOUN):
                cues.append(f"{tok.token} {nxt.token}")
        elif w in ("pareil", "pareille", "pareils", "pareilles") and nxt_w in (
            "à",
            "au",
            "aux",
        ):
            cues.append(f"{tok.token} {nxt.token}")
        elif w in (
            "semblable",
            "semblables",
        ) and nxt_w in ("à", "au", "aux"):
            cues.append(f"{tok.token} {nxt.token}")
        elif w in ("ainsi", "autant") and nxt_w in ("que", "qu'", "qu’"):
            cues.append(f"{tok.token} {nxt.token}")
        elif tok.pos == GrammaticalCategory.VERB and _token_lemma(tok) == "ressembler":
            cues.append(tok.token)

    if not cues:
        return None

    unique_cues = list(dict.fromkeys(cues))
    return StyleFigure(
        figure_type="simile",
        label="Comparaison",
        category=FigureCategory.IMAGERY,
        description=f"Outil comparatif repéré ({', '.join(unique_cues[:3])}).",
        excerpt=verse.text,
        verse_indexes=[verse.index],
        line_numbers=_line_numbers_of([verse]),
        stanza_index=stanza.index,
    )


def _antonym_keys(tok: Token) -> set[str]:
    if tok.pos not in _LEXICAL_POS:
        return set()
    return {_token_lemma(tok)}


def _find_antonym_pair(
    tok_a: Token,
    tok_b: Token,
    antonyms: dict[str, frozenset[str]],
) -> tuple[str, str] | None:
    keys_a = _antonym_keys(tok_a)
    keys_b = _antonym_keys(tok_b)
    if not keys_a or not keys_b:
        return None
    for ka in keys_a:
        opposites = antonyms.get(ka)
        if not opposites:
            continue
        for kb in keys_b:
            if kb in opposites:
                return (tok_a.token, tok_b.token)
    return None


_DE_PREPOSITIONS: frozenset[str] = frozenset({"de", "d'", "d’", "du", "des"})


@dataclass
class _StanzaDepIndex:
    adj_noun_links: list[tuple[Verse, Token, Verse, Token]]
    subj_verb_links: list[tuple[Verse, Token, Verse, Token]]
    nmod_de_links: list[tuple[Verse, Token, Verse, Token]]


def _is_de_link(
    mod_verse: Verse,
    mod_tok: Token,
    children_by_head: dict[tuple[int, int], list[tuple[Verse, Token]]],
) -> bool:
    if mod_tok.sent_id is not None and mod_tok.word_id is not None:
        for _, child in children_by_head.get((mod_tok.sent_id, mod_tok.word_id), ()):
            if child.deprel == "case":
                if (
                    child.token.lower() in _DE_PREPOSITIONS
                    or _token_lemma(child) == "de"
                ):
                    return True
    words = _verse_words(mod_verse)
    for idx, tok in enumerate(words):
        if tok is mod_tok and idx > 0:
            prev_tok = words[idx - 1]
            if prev_tok.token.lower() in _DE_PREPOSITIONS:
                return True
    return False


def _build_stanza_dep_index(stanza: Stanza) -> _StanzaDepIndex:
    by_id: dict[tuple[int, int], tuple[Verse, Token]] = {}
    children_by_head: dict[tuple[int, int], list[tuple[Verse, Token]]] = defaultdict(
        list
    )

    for verse in stanza.verses:
        for tok in verse.tokens:
            if tok.sent_id is None or tok.word_id is None:
                continue
            by_id[(tok.sent_id, tok.word_id)] = (verse, tok)
            if tok.head_id is not None and tok.head_id > 0:
                children_by_head[(tok.sent_id, tok.head_id)].append((verse, tok))

    adj_noun_links: list[tuple[Verse, Token, Verse, Token]] = []
    subj_verb_links: list[tuple[Verse, Token, Verse, Token]] = []
    nmod_de_links: list[tuple[Verse, Token, Verse, Token]] = []
    seen_adj_noun: set[tuple[int, int, int, int]] = set()

    def add_adj_noun(
        adj_v: Verse, adj_t: Token, noun_v: Verse, noun_t: Token
    ) -> None:
        key = (adj_v.index, adj_t.index, noun_v.index, noun_t.index)
        if key not in seen_adj_noun:
            seen_adj_noun.add(key)
            adj_noun_links.append((adj_v, adj_t, noun_v, noun_t))

    for (sent_id, word_id), (verse, tok) in by_id.items():
        if tok.head_id is None or tok.head_id <= 0:
            continue
        head_entry = by_id.get((sent_id, tok.head_id))
        if head_entry is None:
            continue
        head_verse, head_tok = head_entry

        # Adjectif épithète (amod) et adjectifs coordonnés (conj d'un amod).
        if (
            tok.pos == GrammaticalCategory.ADJ
            and tok.deprel == "amod"
            and head_tok.pos == GrammaticalCategory.NOUN
        ):
            queue: list[tuple[Verse, Token]] = [(verse, tok)]
            visited: set[tuple[int, int]] = {(sent_id, word_id)}
            while queue:
                cur_v, cur_t = queue.pop(0)
                add_adj_noun(cur_v, cur_t, head_verse, head_tok)
                if cur_t.sent_id is None or cur_t.word_id is None:
                    continue
                for child_v, child_t in children_by_head.get(
                    (cur_t.sent_id, cur_t.word_id), ()
                ):
                    if (
                        child_t.pos == GrammaticalCategory.ADJ
                        and child_t.deprel == "conj"
                        and child_t.sent_id is not None
                        and child_t.word_id is not None
                    ):
                        cid = (child_t.sent_id, child_t.word_id)
                        if cid not in visited:
                            visited.add(cid)
                            queue.append((child_v, child_t))

        # Sujet -> verbe ou sujet -> adjectif attribut.
        if (
            tok.pos == GrammaticalCategory.NOUN
            and tok.deprel in ("nsubj", "nsubj:pass")
        ):
            if head_tok.pos == GrammaticalCategory.VERB:
                subj_verb_links.append((verse, tok, head_verse, head_tok))
            elif head_tok.pos == GrammaticalCategory.ADJ:
                add_adj_noun(head_verse, head_tok, verse, tok)

        # Complément du nom "N de N".
        if (
            tok.pos == GrammaticalCategory.NOUN
            and tok.deprel == "nmod"
            and head_tok.pos == GrammaticalCategory.NOUN
            and _is_de_link(verse, tok, children_by_head)
        ):
            nmod_de_links.append((head_verse, head_tok, verse, tok))

    return _StanzaDepIndex(
        adj_noun_links=adj_noun_links,
        subj_verb_links=subj_verb_links,
        nmod_de_links=nmod_de_links,
    )


def _pair_excerpt(v1: Verse, t1: Token, v2: Verse, t2: Token) -> str:
    if v1.index == v2.index:
        lo, hi = sorted((t1.index, t2.index))
        span = [t.token for t in v1.tokens if lo <= t.index <= hi]
        if span and len(span) <= 8:
            return " ".join(span)
        return v1.text
    return f"{v1.text} / {v2.text}"


def _pair_verses(v1: Verse, v2: Verse) -> list[Verse]:
    return [v1] if v1.index == v2.index else sorted((v1, v2), key=lambda v: v.index)


def _detect_oppositions(
    stanza: Stanza,
    dep_index: _StanzaDepIndex,
    *,
    use_semantics: bool,
    antonyms: dict[str, frozenset[str]],
) -> list[StyleFigure]:
    figures: list[StyleFigure] = []
    seen_intra_pairs: dict[int, set[frozenset[str]]] = defaultdict(set)
    seen_cross_pairs: set[tuple[frozenset[int], frozenset[str]]] = set()

    def _record_pair(
        v_a: Verse,
        t_a: Token,
        v_b: Verse,
        t_b: Token,
        *,
        figure_type: str,
        label: str,
        description: str,
        confidence: str,
    ) -> None:
        canonical = frozenset((_token_lemma(t_a), _token_lemma(t_b)))
        pair_vs = _pair_verses(v_a, v_b)
        v_idxs = [v.index for v in pair_vs]
        if len(pair_vs) == 1:
            if canonical in seen_intra_pairs[pair_vs[0].index]:
                return
            seen_intra_pairs[pair_vs[0].index].add(canonical)
        else:
            cross_key = (frozenset(v_idxs), canonical)
            if cross_key in seen_cross_pairs:
                return
            seen_cross_pairs.add(cross_key)

        figures.append(
            StyleFigure(
                figure_type=figure_type,
                label=label,
                category=FigureCategory.IMAGERY,
                description=description,
                excerpt=_pair_excerpt(v_a, t_a, v_b, t_b),
                verse_indexes=v_idxs,
                line_numbers=_line_numbers_of(pair_vs),
                stanza_index=stanza.index,
                confidence=confidence,
            )
        )

    # 1. Liens syntaxiques directs : oxymores exacts ou vectoriels (même à distance).
    linked_pairs: list[tuple[Verse, Token, Verse, Token]] = [
        *dep_index.adj_noun_links,
        *dep_index.nmod_de_links,
    ]
    for v_a, t_a, v_b, t_b in linked_pairs:
        exact = _find_antonym_pair(t_a, t_b, antonyms)
        if exact is not None:
            _record_pair(
                v_a,
                t_a,
                v_b,
                t_b,
                figure_type="oxymoron",
                label="Oxymore",
                description=(
                    f"Alliance de termes opposés : "
                    f"« {exact[0]} » et « {exact[1]} »."
                ),
                confidence="certain",
            )
        elif use_semantics:
            sem_opp = check_polar_opposition(t_a, t_b)
            if sem_opp is not None:
                axis_name, _ = sem_opp
                _record_pair(
                    v_a,
                    t_a,
                    v_b,
                    t_b,
                    figure_type="oxymoron",
                    label="Oxymore",
                    description=(
                        f"Contraste sémantique ({axis_name}) : "
                        f"« {t_a.token} » et « {t_b.token} »."
                    ),
                    confidence="semantic",
                )

    # 2. Oxymores adjacents et antithèses intra-vers (lexique + vecteurs stricts).
    for verse in stanza.verses:
        words = _verse_words(verse)
        for i in range(len(words)):
            for j in range(i + 1, len(words)):
                t_a, t_b = words[i], words[j]
                exact = _find_antonym_pair(t_a, t_b, antonyms)
                if exact is not None:
                    if j - i <= 2:
                        _record_pair(
                            verse,
                            t_a,
                            verse,
                            t_b,
                            figure_type="oxymoron",
                            label="Oxymore",
                            description=(
                                f"Alliance de termes opposés : "
                                f"« {exact[0]} » et « {exact[1]} »."
                            ),
                            confidence="certain",
                        )
                    else:
                        _record_pair(
                            verse,
                            t_a,
                            verse,
                            t_b,
                            figure_type="antithesis",
                            label="Antithèse",
                            description=(
                                f"Opposition entre « {exact[0]} » et « {exact[1]} »."
                            ),
                            confidence="certain",
                        )
                elif (
                    use_semantics
                    and t_a.pos in _LEXICAL_POS
                    and t_b.pos in _LEXICAL_POS
                ):
                    sem_opp = check_polar_opposition(
                        t_a, t_b, min_strength=0.16, min_relevance=0.68
                    )
                    if sem_opp is not None:
                        axis_name, _ = sem_opp
                        _record_pair(
                            verse,
                            t_a,
                            verse,
                            t_b,
                            figure_type="antithesis",
                            label="Antithèse",
                            description=(
                                f"Contraste sémantique ({axis_name}) entre "
                                f"« {t_a.token} » et « {t_b.token} »."
                            ),
                            confidence="semantic",
                        )

    # 3. Antithèses entre deux vers consécutifs (lexique exact).
    for idx in range(len(stanza.verses) - 1):
        v1 = stanza.verses[idx]
        v2 = stanza.verses[idx + 1]
        w1 = _verse_words(v1)
        w2 = _verse_words(v2)

        for t1 in w1:
            for t2 in w2:
                pair = _find_antonym_pair(t1, t2, antonyms)
                if pair is None:
                    continue
                canonical = frozenset((_token_lemma(t1), _token_lemma(t2)))
                if (
                    canonical in seen_intra_pairs[v1.index]
                    or canonical in seen_intra_pairs[v2.index]
                ):
                    continue
                _record_pair(
                    v1,
                    t1,
                    v2,
                    t2,
                    figure_type="antithesis",
                    label="Antithèse",
                    description=(
                        f"Opposition entre « {pair[0]} » et « {pair[1]} » "
                        "sur deux vers consécutifs."
                    ),
                    confidence="certain",
                )

    return figures


def _detect_personifications(
    stanza: Stanza,
    dep_index: _StanzaDepIndex,
) -> list[StyleFigure]:
    """Repère les personnifications via syntaxe ``depparse`` et vecteurs."""
    figures: list[StyleFigure] = []
    seen: set[tuple[int, int, int, int]] = set()

    def _add(
        v_a: Verse, t_a: Token, v_b: Verse, t_b: Token, description: str
    ) -> None:
        key = (v_a.index, t_a.index, v_b.index, t_b.index)
        if key in seen:
            return
        seen.add(key)
        pair_vs = _pair_verses(v_a, v_b)
        figures.append(
            StyleFigure(
                figure_type="personification",
                label="Personnification",
                category=FigureCategory.IMAGERY,
                description=description,
                excerpt=_pair_excerpt(v_a, t_a, v_b, t_b),
                verse_indexes=[v.index for v in pair_vs],
                line_numbers=_line_numbers_of(pair_vs),
                stanza_index=stanza.index,
                confidence="semantic",
            )
        )

    # 1. Sujet inanimé + verbe d'action humaine.
    for subj_v, subj_t, verb_v, verb_t in dep_index.subj_verb_links:
        if is_inanimate_noun(subj_t) and is_human_action_verb(verb_t):
            _add(
                subj_v,
                subj_t,
                verb_v,
                verb_t,
                f"Action humaine (« {verb_t.token} ») attribuée à un sujet "
                f"inanimé (« {subj_t.token} »).",
            )

    # 2. Nom inanimé + adjectif de trait humain.
    for adj_v, adj_t, noun_v, noun_t in dep_index.adj_noun_links:
        if is_inanimate_noun(noun_t) and is_human_trait_adj(adj_t):
            _add(
                noun_v,
                noun_t,
                adj_v,
                adj_t,
                f"Trait humain (« {adj_t.token} ») attribué à un nom "
                f"inanimé (« {noun_t.token} »).",
            )

    # 3. Partie du corps rattachée à un nom inanimé ("les épaules de la nuit").
    for head_v, head_t, mod_v, mod_t in dep_index.nmod_de_links:
        if (
            _token_lemma(head_t) in HUMAN_BODY_PARTS
            and is_inanimate_noun(mod_t)
        ):
            _add(
                head_v,
                head_t,
                mod_v,
                mod_t,
                f"Attribut corporel (« {head_t.token} ») prêté à un élément "
                f"inanimé (« {mod_t.token} »).",
            )

    return figures


def _detect_metaphors(
    stanza: Stanza,
    dep_index: _StanzaDepIndex,
) -> list[StyleFigure]:
    """Repère les métaphores ``N_artefact de N_nature/abstrait``."""
    figures: list[StyleFigure] = []
    for head_v, head_t, mod_v, mod_t in dep_index.nmod_de_links:
        if is_metaphoric_n_de_n(head_t, mod_t):
            pair_vs = _pair_verses(head_v, mod_v)
            figures.append(
                StyleFigure(
                    figure_type="metaphor",
                    label="Métaphore",
                    category=FigureCategory.IMAGERY,
                    description=(
                        f"Rapprochement imagé entre « {head_t.token} » et "
                        f"« {mod_t.token} » (structure « N de N »)."
                    ),
                    excerpt=_pair_excerpt(head_v, head_t, mod_v, mod_t),
                    verse_indexes=[v.index for v in pair_vs],
                    line_numbers=_line_numbers_of(pair_vs),
                    stanza_index=stanza.index,
                    confidence="semantic",
                )
            )
    return figures


# ===========================================================================
# === API publique                                                        ===
# ===========================================================================


def analyze_figures(
    poem: Poem,
    *,
    tolerant: bool = True,
    use_semantics: bool = True,
) -> FiguresAnalysis:
    """Repère les figures de style d'un poème déjà tokenisé et phonétisé."""
    if not poem.stanzas or not any(s.verses for s in poem.stanzas):
        return FiguresAnalysis(
            figures=[],
            counts_by_category={
                FigureCategory.SOUND.value: 0,
                FigureCategory.REPETITION.value: 0,
                FigureCategory.IMAGERY.value: 0,
            },
        )

    antonyms = load_antonyms()
    figures: list[StyleFigure] = []
    figures.extend(_detect_anaphoras(poem))

    for stanza in poem.stanzas:
        dep_index = _build_stanza_dep_index(stanza)
        figures.extend(_detect_epiphoras(stanza))
        figures.extend(_detect_anadiploses(stanza))
        figures.extend(
            _detect_oppositions(
                stanza, dep_index, use_semantics=use_semantics, antonyms=antonyms
            )
        )
        if use_semantics:
            figures.extend(_detect_personifications(stanza, dep_index))
            figures.extend(_detect_metaphors(stanza, dep_index))

        for verse in stanza.verses:
            figures.extend(_detect_verse_constructions(stanza, verse))
            figures.extend(_detect_sound_figures(stanza, verse, tolerant=tolerant))
            simile = _detect_simile(stanza, verse)
            if simile is not None:
                figures.append(simile)

    figures.sort(
        key=lambda fig: (
            min(fig.verse_indexes) if fig.verse_indexes else 0,
            fig.figure_type,
        )
    )

    counts = {
        FigureCategory.SOUND.value: 0,
        FigureCategory.REPETITION.value: 0,
        FigureCategory.IMAGERY.value: 0,
    }
    for fig in figures:
        counts[fig.category.value] = counts.get(fig.category.value, 0) + 1

    return FiguresAnalysis(figures=figures, counts_by_category=counts)
