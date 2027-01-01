from collections import defaultdict
from dataclasses import dataclass

from metrum.analysis.figures.models import FigureSpan
from metrum.core.models import GrammaticalCategory, Poem, Stanza, Token, Verse

DE_PREPOSITIONS: frozenset[str] = frozenset({"de", "d'", "d’", "du", "des"})


def verse_words(verse: Verse) -> list[Token]:
    return [tok for tok in verse.tokens if tok.pos != GrammaticalCategory.PUNCT]


def token_lemma(tok: Token) -> str:
    return (tok.lemma or tok.token).lower()


def line_numbers_of(verses: list[Verse]) -> list[int]:
    return [v.line_number for v in verses if v.line_number is not None]


def build_poem_token_spans(poem: Poem) -> dict[tuple[int, int], FigureSpan]:
    """Calcule les plages ``(line_number, start, end)`` de chaque token du poème."""
    raw_lines = poem.source_text.split("\n") if poem.source_text else []
    token_spans: dict[tuple[int, int], FigureSpan] = {}

    for stanza in poem.stanzas:
        for verse in stanza.verses:
            if verse.line_number is None:
                continue
            leading = 0
            if 1 <= verse.line_number <= len(raw_lines):
                raw_line = raw_lines[verse.line_number - 1]
                if raw_line.strip() == verse.text:
                    leading = len(raw_line) - len(raw_line.lstrip())

            cursor = 0
            lowered_text = verse.text.lower()
            for tok in verse.tokens:
                pos = verse.text.find(tok.token, cursor)
                if pos == -1:
                    pos = lowered_text.find(tok.token.lower(), cursor)
                if pos == -1:
                    continue
                start = leading + pos
                end = start + len(tok.token)
                cursor = pos + len(tok.token)
                token_spans[(verse.index, tok.index)] = FigureSpan(
                    line_number=verse.line_number,
                    start=start,
                    end=end,
                )

    return token_spans


def spans_for_tokens(
    pairs: list[tuple[Verse, Token]],
    token_spans: dict[tuple[int, int], FigureSpan],
    *,
    merge_contiguous: bool = False,
) -> list[FigureSpan]:
    """Résout et trie les ``FigureSpan`` d'une liste de couples ``(verse, token)``."""
    resolved = []
    seen: set[FigureSpan] = set()
    for verse, tok in pairs:
        span = token_spans.get((verse.index, tok.index))
        if span is not None and span not in seen:
            seen.add(span)
            resolved.append(span)

    resolved.sort(key=lambda sp: (sp.line_number, sp.start, sp.end))
    if not merge_contiguous or len(resolved) <= 1:
        return resolved

    merged: list[FigureSpan] = [resolved[0]]
    for sp in resolved[1:]:
        prev = merged[-1]
        if sp.line_number == prev.line_number and sp.start - prev.end <= 1:
            merged[-1] = FigureSpan(
                line_number=prev.line_number,
                start=prev.start,
                end=max(prev.end, sp.end),
            )
        else:
            merged.append(sp)
    return merged


def pair_excerpt(v1: Verse, t1: Token, v2: Verse, t2: Token) -> str:
    if v1.index == v2.index:
        lo, hi = sorted((t1.index, t2.index))
        span = [t.token for t in v1.tokens if lo <= t.index <= hi]
        if span and len(span) <= 8:
            return " ".join(span)
        return v1.text
    return f"{v1.text} / {v2.text}"


def pair_verses(v1: Verse, v2: Verse) -> list[Verse]:
    return [v1] if v1.index == v2.index else sorted((v1, v2), key=lambda v: v.index)


@dataclass
class StanzaDepIndex:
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
                    child.token.lower() in DE_PREPOSITIONS
                    or token_lemma(child) == "de"
                ):
                    return True
    words = verse_words(mod_verse)
    for idx, tok in enumerate(words):
        if tok is mod_tok and idx > 0:
            prev_tok = words[idx - 1]
            if prev_tok.token.lower() in DE_PREPOSITIONS:
                return True
    return False


def build_stanza_dep_index(stanza: Stanza) -> StanzaDepIndex:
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

    return StanzaDepIndex(
        adj_noun_links=adj_noun_links,
        subj_verb_links=subj_verb_links,
        nmod_de_links=nmod_de_links,
    )
