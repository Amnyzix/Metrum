from collections import Counter, defaultdict

from metrum.analysis.figures.models import FigureCategory, FigureSpan, StyleFigure
from metrum.analysis.figures.syntax import (
    line_numbers_of,
    spans_for_tokens,
    token_lemma,
    verse_words,
)
from metrum.core.models import GrammaticalCategory, Poem, Stanza, Token, Verse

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
_WEAK_ANAPHORA_WORDS: frozenset[str] = frozenset(
    {"le", "la", "les", "un", "une", "des", "de", "du", "l'", "l’", "d'", "d’"}
)
_COORDINATING_CONJ: frozenset[str] = frozenset({"et", "ou", "ni", "mais"})
_AUX_LEMMAS: frozenset[str] = frozenset({"être", "avoir"})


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


def detect_anaphoras(
    poem: Poem,
    *,
    token_spans: dict[tuple[int, int], FigureSpan] | None = None,
) -> list[StyleFigure]:
    t_spans = token_spans or {}
    figures: list[StyleFigure] = []
    covered_verse_indexes: set[int] = set()

    for stanza in poem.stanzas:
        verses = stanza.verses
        tokenized = [[t.token.lower() for t in verse_words(v)] for v in verses]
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
                    t.token for t in verse_words(run_verses[0])[:min_prefix]
                )
                prefix_pairs = [
                    (v, tok)
                    for v in run_verses
                    for tok in verse_words(v)[:min_prefix]
                ]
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
                        line_numbers=line_numbers_of(run_verses),
                        stanza_index=stanza.index,
                        spans=spans_for_tokens(
                            prefix_pairs, t_spans, merge_contiguous=True
                        ),
                    )
                )
                covered_verse_indexes.update(v.index for v in run_verses)
                i = j
            else:
                i += 1

    non_empty_stanzas = [s for s in poem.stanzas if s.verses]
    s_idx = 0
    while s_idx < len(non_empty_stanzas) - 1:
        first_v = non_empty_stanzas[s_idx].verses[0]
        first_toks = [t.token.lower() for t in verse_words(first_v)]
        if not first_toks:
            s_idx += 1
            continue

        next_v = non_empty_stanzas[s_idx + 1].verses[0]
        next_toks = [t.token.lower() for t in verse_words(next_v)]
        prefix_len = _common_prefix_len(first_toks, next_toks)
        if prefix_len == 0:
            s_idx += 1
            continue

        end = s_idx + 2
        min_prefix = prefix_len
        while end < len(non_empty_stanzas):
            cand_toks = [
                t.token.lower()
                for t in verse_words(non_empty_stanzas[end].verses[0])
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
                t.token for t in verse_words(run_verses[0])[:min_prefix]
            )
            prefix_pairs = [
                (v, tok)
                for v in run_verses
                for tok in verse_words(v)[:min_prefix]
            ]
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
                    line_numbers=line_numbers_of(run_verses),
                    spans=spans_for_tokens(
                        prefix_pairs, t_spans, merge_contiguous=True
                    ),
                )
            )
            s_idx = end
        else:
            s_idx += 1

    return figures


def detect_epiphoras(
    stanza: Stanza,
    *,
    token_spans: dict[tuple[int, int], FigureSpan] | None = None,
) -> list[StyleFigure]:
    t_spans = token_spans or {}
    figures: list[StyleFigure] = []
    verses = stanza.verses
    tokenized = [[t.token.lower() for t in verse_words(v)] for v in verses]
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
        words_0 = verse_words(run_verses[0])
        display_suffix = " ".join(t.token for t in words_0[-min_suffix:])
        suffix_pairs = [
            (v, tok)
            for v in run_verses
            for tok in verse_words(v)[-min_suffix:]
        ]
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
                line_numbers=line_numbers_of(run_verses),
                stanza_index=stanza.index,
                spans=spans_for_tokens(suffix_pairs, t_spans, merge_contiguous=True),
            )
        )
        i = j

    return figures


def detect_anadiploses(
    stanza: Stanza,
    *,
    token_spans: dict[tuple[int, int], FigureSpan] | None = None,
) -> list[StyleFigure]:
    t_spans = token_spans or {}
    figures: list[StyleFigure] = []
    verses = stanza.verses
    for i in range(len(verses) - 1):
        w1 = verse_words(verses[i])
        w2 = verse_words(verses[i + 1])
        if not w1 or not w2:
            continue
        last_tok = w1[-1]
        first_tok = w2[0]
        if last_tok.pos not in _LEXICAL_POS:
            continue
        same_word = last_tok.token.lower() == first_tok.token.lower()
        same_lemma = (
            first_tok.pos in _LEXICAL_POS
            and token_lemma(last_tok) == token_lemma(first_tok)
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
                    line_numbers=line_numbers_of(pair),
                    stanza_index=stanza.index,
                    spans=spans_for_tokens(
                        [(verses[i], last_tok), (verses[i + 1], first_tok)],
                        t_spans,
                    ),
                )
            )
    return figures


def _detect_enumeration(
    stanza: Stanza,
    verse: Verse,
    t_spans: dict[tuple[int, int], FigureSpan],
) -> StyleFigure | None:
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
        line_numbers=line_numbers_of([verse]),
        stanza_index=stanza.index,
        spans=spans_for_tokens([(verse, tok) for _, tok in best_run], t_spans),
    )


def detect_verse_constructions(
    stanza: Stanza,
    verse: Verse,
    *,
    token_spans: dict[tuple[int, int], FigureSpan] | None = None,
) -> list[StyleFigure]:
    t_spans = token_spans or {}
    figures: list[StyleFigure] = []
    words = verse_words(verse)
    if not words:
        return figures

    line_nums = line_numbers_of([verse])

    if len(words) >= 3:
        first_tok, last_tok = words[0], words[-1]
        if first_tok.pos in _LEXICAL_POS and last_tok.pos in _LEXICAL_POS:
            if (
                first_tok.token.lower() == last_tok.token.lower()
                or token_lemma(first_tok) == token_lemma(last_tok)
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
                        spans=spans_for_tokens(
                            [(verse, first_tok), (verse, last_tok)], t_spans
                        ),
                    )
                )

    by_lemma: dict[str, list[str]] = defaultdict(list)
    by_lemma_tokens: dict[str, list[Token]] = defaultdict(list)
    for tok in words:
        if tok.pos not in _POLYPTOTON_POS:
            continue
        lem = token_lemma(tok)
        if lem in _AUX_LEMMAS or len(lem) <= 1:
            continue
        by_lemma[lem].append(tok.token)
        by_lemma_tokens[lem].append(tok)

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
                    spans=spans_for_tokens(
                        [(verse, t) for t in by_lemma_tokens[lem]], t_spans
                    ),
                )
            )

    conj_counts = Counter(
        tok.token.lower()
        for tok in words
        if tok.token.lower() in _COORDINATING_CONJ
    )
    for conj, count in conj_counts.items():
        if count >= 3:
            conj_pairs = [
                (verse, tok) for tok in words if tok.token.lower() == conj
            ]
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
                    spans=spans_for_tokens(conj_pairs, t_spans),
                )
            )

    comma_count = sum(1 for tok in verse.tokens if tok.token == ",")
    if comma_count >= 2:
        enum_fig = _detect_enumeration(stanza, verse, t_spans)
        if enum_fig is not None:
            figures.append(enum_fig)

    return figures
