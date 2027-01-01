from dataclasses import dataclass

from metrum.core.models import GrammaticalCategory, Token


@dataclass
class LexicalAnalysis:
    nb_tokens: int
    nb_words: int
    nb_punctuation: int
    nb_distinct_words: int

    word_freq: dict[str, int]
    lemma_freq: dict[str, int]


def analyze(tokens: list[Token]) -> LexicalAnalysis:
    nb_words = 0
    nb_punctuation = 0
    nb_distinct_words = 0

    word_freq: dict[str, int] = {}
    lemma_freq: dict[str, int] = {}

    for token in tokens:
        if token.pos == GrammaticalCategory.PUNCT:
            nb_punctuation += 1
        else:
            nb_words += 1

            normalized_token = token.token.lower()
            if normalized_token in word_freq:
                word_freq[normalized_token] += 1
            else:
                word_freq[normalized_token] = 1
                nb_distinct_words += 1

            if token.lemma is not None:
                if token.lemma in lemma_freq:
                    lemma_freq[token.lemma] += 1
                else:
                    lemma_freq[token.lemma] = 1

    return LexicalAnalysis(
        nb_tokens=len(tokens),
        nb_words=nb_words,
        nb_punctuation=nb_punctuation,
        nb_distinct_words=nb_distinct_words,
        word_freq=word_freq,
        lemma_freq=lemma_freq,
    )
