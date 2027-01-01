from functools import lru_cache

import stanza

from metrum.core.models import GrammaticalCategory, Poem, Token, Verse


@lru_cache(maxsize=1)
def get_nlp():
    """Charge paresseusement le pipeline Stanza français (avec ``depparse``)."""
    return stanza.Pipeline(
        lang="fr",
        processors="tokenize,pos,lemma,depparse",
        verbose=False,
        download_method=stanza.DownloadMethod.REUSE_RESOURCES,
    )


def get_stanza_pretrain():
    """Retourne les embeddings pré-entraînés déjà chargés par Stanza."""
    return get_nlp().processors["pos"].pretrain


def _parse_feats(raw_feats: str | None) -> dict[str, str]:
    if not raw_feats:
        return {}
    feats = {}
    for pair in raw_feats.split("|"):
        if "=" in pair:
            key, value = pair.split("=", 1)
            feats[key] = value
    return feats


def _build_token(raw_tok, index: int, sent_id: int | None = None) -> Token:
    if len(raw_tok.words) == 1:
        word = raw_tok.words[0]
        return Token(
            token=word.text,
            index=index,
            pos=GrammaticalCategory[word.upos],
            lemma=word.lemma,
            feats=_parse_feats(word.feats),
            sent_id=sent_id,
            word_id=word.id,
            head_id=word.head,
            deprel=word.deprel,
        )

    # Multi-word contraction (e.g. "du", "au", "aux", "des"): keep surface form
    # so phonetics and syllable counts reflect the contracted French word.
    head = raw_tok.words[-1]
    return Token(
        token=raw_tok.text,
        index=index,
        pos=GrammaticalCategory[head.upos],
        lemma=raw_tok.text.lower(),
        feats=_parse_feats(head.feats),
        sent_id=sent_id,
        word_id=head.id,
        head_id=head.head,
        deprel=head.deprel,
    )


def tokenize(verse: str) -> list[Token]:
    tokens = []
    doc = get_nlp()(verse)
    i = 1

    for sent_id, sent in enumerate(doc.sentences, start=1):
        for raw_tok in sent.tokens:
            if not raw_tok.words:
                continue
            tokens.append(_build_token(raw_tok, i, sent_id=sent_id))
            i += 1
    return tokens


def tokenize_poem(poem: Poem) -> Poem:
    spans: list[tuple[int, int, Verse]] = []
    parts: list[str] = []
    cursor = 0

    for stanza_idx, stanza_obj in enumerate(poem.stanzas):
        if stanza_idx > 0:
            parts.append("\n\n")
            cursor += 2
        for verse_idx, verse in enumerate(stanza_obj.verses):
            verse.tokens = []
            if verse_idx > 0:
                parts.append("\n")
                cursor += 1
            start = cursor
            parts.append(verse.text)
            cursor += len(verse.text)
            spans.append((start, cursor, verse))

    if not spans:
        return poem

    joined_text = "".join(parts)
    doc = get_nlp()(joined_text)
    span_idx = 0

    for sent_id, sent in enumerate(doc.sentences, start=1):
        for raw_tok in sent.tokens:
            if not raw_tok.words:
                continue
            start_char = raw_tok.start_char
            if start_char is None:
                raise ValueError(
                    f"Missing start_char for Stanza token {raw_tok.text!r}"
                )
            while span_idx < len(spans) and start_char >= spans[span_idx][1]:
                span_idx += 1
            if span_idx >= len(spans):
                break
            verse = spans[span_idx][2]
            verse.tokens.append(
                _build_token(raw_tok, len(verse.tokens) + 1, sent_id=sent_id)
            )

    return poem
