from collections import defaultdict
from functools import lru_cache
from pathlib import Path

from metrum.analysis.figures.models import FigureCategory, FigureSpan, StyleFigure
from metrum.analysis.figures.syntax import (
    StanzaDepIndex,
    line_numbers_of,
    pair_excerpt,
    pair_verses,
    spans_for_tokens,
    token_lemma,
    verse_words,
)
from metrum.core.models import GrammaticalCategory, Poem, Stanza, Token, Verse
from metrum.core.semantics import (
    check_polar_opposition,
    get_human_body_parts,
    is_human_action_verb,
    is_human_trait_adj,
    is_inanimate_noun,
    is_metaphoric_n_de_n,
)
from metrum.paths import DEFAULT_ANTONYMS_PATH

_LEXICAL_POS: frozenset[GrammaticalCategory] = frozenset(
    {
        GrammaticalCategory.NOUN,
        GrammaticalCategory.VERB,
        GrammaticalCategory.ADJ,
        GrammaticalCategory.ADV,
        GrammaticalCategory.PROPN,
    }
)
_SIMILE_NEXT_POS: frozenset[GrammaticalCategory] = frozenset(
    {
        GrammaticalCategory.DET,
        GrammaticalCategory.NOUN,
        GrammaticalCategory.PROPN,
        GrammaticalCategory.PRON,
        GrammaticalCategory.ADJ,
    }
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


def detect_simile(
    stanza: Stanza,
    verse: Verse,
    *,
    token_spans: dict[tuple[int, int], FigureSpan] | None = None,
) -> StyleFigure | None:
    t_spans = token_spans or {}
    words = verse_words(verse)
    if len(words) < 2:
        return None

    cues: list[str] = []
    cue_pairs: list[tuple[Verse, Token]] = []
    for i, tok in enumerate(words):
        w = tok.token.lower()
        nxt = words[i + 1] if i + 1 < len(words) else None
        nxt_w = nxt.token.lower() if nxt is not None else ""

        if w == "comme" and nxt is not None and nxt.pos in _SIMILE_NEXT_POS:
            cues.append(f"comme {nxt.token}")
            cue_pairs.extend([(verse, tok), (verse, nxt)])
        elif w in ("tel", "telle", "tels", "telles") and nxt is not None:
            if nxt_w in ("que", "qu'", "qu’") or nxt.pos in (
                GrammaticalCategory.DET,
                GrammaticalCategory.NOUN,
            ):
                cues.append(f"{tok.token} {nxt.token}")
                cue_pairs.extend([(verse, tok), (verse, nxt)])
        elif w in ("pareil", "pareille", "pareils", "pareilles") and nxt_w in (
            "à",
            "au",
            "aux",
        ):
            cues.append(f"{tok.token} {nxt.token}")
            cue_pairs.extend([(verse, tok), (verse, nxt)])
        elif w in ("semblable", "semblables") and nxt_w in ("à", "au", "aux"):
            cues.append(f"{tok.token} {nxt.token}")
            cue_pairs.extend([(verse, tok), (verse, nxt)])
        elif w in ("ainsi", "autant") and nxt_w in ("que", "qu'", "qu’"):
            cues.append(f"{tok.token} {nxt.token}")
            cue_pairs.extend([(verse, tok), (verse, nxt)])
        elif tok.pos == GrammaticalCategory.VERB and token_lemma(tok) == "ressembler":
            cues.append(tok.token)
            cue_pairs.append((verse, tok))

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
        line_numbers=line_numbers_of([verse]),
        stanza_index=stanza.index,
        spans=spans_for_tokens(cue_pairs, t_spans, merge_contiguous=True),
    )


def _find_antonym_pair(
    tok_a: Token,
    tok_b: Token,
    antonyms: dict[str, frozenset[str]],
) -> tuple[str, str] | None:
    if tok_a.pos not in _LEXICAL_POS or tok_b.pos not in _LEXICAL_POS:
        return None
    lem_a = token_lemma(tok_a)
    lem_b = token_lemma(tok_b)
    if lem_b in antonyms.get(lem_a, ()):
        return (tok_a.token, tok_b.token)
    return None


def detect_oppositions(
    stanza: Stanza,
    dep_index: StanzaDepIndex,
    *,
    use_semantics: bool,
    antonyms: dict[str, frozenset[str]],
    token_spans: dict[tuple[int, int], FigureSpan] | None = None,
) -> list[StyleFigure]:
    t_spans = token_spans or {}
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
        canonical = frozenset((token_lemma(t_a), token_lemma(t_b)))
        pair_vs = pair_verses(v_a, v_b)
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
                excerpt=pair_excerpt(v_a, t_a, v_b, t_b),
                verse_indexes=v_idxs,
                line_numbers=line_numbers_of(pair_vs),
                stanza_index=stanza.index,
                confidence=confidence,
                spans=spans_for_tokens([(v_a, t_a), (v_b, t_b)], t_spans),
            )
        )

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

    for verse in stanza.verses:
        words = verse_words(verse)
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

    for idx in range(len(stanza.verses) - 1):
        v1 = stanza.verses[idx]
        v2 = stanza.verses[idx + 1]
        w1 = verse_words(v1)
        w2 = verse_words(v2)
        for t1 in w1:
            for t2 in w2:
                pair = _find_antonym_pair(t1, t2, antonyms)
                if pair is None:
                    continue
                canonical = frozenset((token_lemma(t1), token_lemma(t2)))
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


def detect_personifications(
    stanza: Stanza,
    dep_index: StanzaDepIndex,
    *,
    token_spans: dict[tuple[int, int], FigureSpan] | None = None,
) -> list[StyleFigure]:
    """Repère les personnifications via syntaxe ``depparse`` et vecteurs."""
    t_spans = token_spans or {}
    figures: list[StyleFigure] = []
    seen: set[tuple[int, int, int, int]] = set()
    body_parts = get_human_body_parts()

    def _add(
        v_a: Verse, t_a: Token, v_b: Verse, t_b: Token, description: str
    ) -> None:
        key = (v_a.index, t_a.index, v_b.index, t_b.index)
        if key in seen:
            return
        seen.add(key)
        pair_vs = pair_verses(v_a, v_b)
        figures.append(
            StyleFigure(
                figure_type="personification",
                label="Personnification",
                category=FigureCategory.IMAGERY,
                description=description,
                excerpt=pair_excerpt(v_a, t_a, v_b, t_b),
                verse_indexes=[v.index for v in pair_vs],
                line_numbers=line_numbers_of(pair_vs),
                stanza_index=stanza.index,
                confidence="semantic",
                spans=spans_for_tokens([(v_a, t_a), (v_b, t_b)], t_spans),
            )
        )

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

    for head_v, head_t, mod_v, mod_t in dep_index.nmod_de_links:
        if token_lemma(head_t) in body_parts and is_inanimate_noun(mod_t):
            _add(
                head_v,
                head_t,
                mod_v,
                mod_t,
                f"Attribut corporel (« {head_t.token} ») prêté à un élément "
                f"inanimé (« {mod_t.token} »).",
            )

    return figures


def detect_metaphors(
    stanza: Stanza,
    dep_index: StanzaDepIndex,
    *,
    token_spans: dict[tuple[int, int], FigureSpan] | None = None,
) -> list[StyleFigure]:
    """Repère les métaphores ``N_artefact de N_nature/abstrait``."""
    t_spans = token_spans or {}
    figures: list[StyleFigure] = []
    for head_v, head_t, mod_v, mod_t in dep_index.nmod_de_links:
        if is_metaphoric_n_de_n(head_t, mod_t):
            pair_vs = pair_verses(head_v, mod_v)
            figures.append(
                StyleFigure(
                    figure_type="metaphor",
                    label="Métaphore",
                    category=FigureCategory.IMAGERY,
                    description=(
                        f"Rapprochement imagé entre « {head_t.token} » et "
                        f"« {mod_t.token} » (structure « N de N »)."
                    ),
                    excerpt=pair_excerpt(head_v, head_t, mod_v, mod_t),
                    verse_indexes=[v.index for v in pair_vs],
                    line_numbers=line_numbers_of(pair_vs),
                    stanza_index=stanza.index,
                    confidence="semantic",
                    spans=spans_for_tokens([(head_v, head_t), (mod_v, mod_t)], t_spans),
                )
            )
    return figures


def detect_lexical_field_figures(
    poem: Poem,
    lexical_fields: list | None = None,
) -> list[StyleFigure]:
    """Transcrit les champs lexicaux saillants (isotopies) en pistes de figure."""
    if lexical_fields is None:
        from metrum.analysis.lexical import extract_lexical_fields

        lexical_fields = extract_lexical_fields(poem)

    figures: list[StyleFigure] = []
    for field in lexical_fields:
        if (
            len(field.lemmas) < 3
            or field.noun_count < 2
            or field.cohesion < 0.48
            or field.pairwise_cohesion < 0.24
        ):
            continue

        nb_terms = len(field.lemmas)
        nb_stanzas = len(field.stanza_indexes)
        if nb_stanzas == 1:
            desc = (
                f"Champ lexical autour de « {field.label} » dans la strophe "
                f"{field.stanza_indexes[0]} ({nb_terms} termes)."
            )
            stanza_idx: int | None = field.stanza_indexes[0]
        else:
            desc = (
                f"Champ lexical filé autour de « {field.label} » sur "
                f"{nb_stanzas} strophes ({nb_terms} termes)."
            )
            stanza_idx = None

        figures.append(
            StyleFigure(
                figure_type="lexical_field",
                label="Champ lexical",
                category=FigureCategory.IMAGERY,
                description=desc,
                excerpt=", ".join(field.words[:6]),
                verse_indexes=list(field.verse_indexes),
                line_numbers=list(field.line_numbers),
                stanza_index=stanza_idx,
                confidence="semantic",
                spans=list(field.spans),
            )
        )

    return figures
