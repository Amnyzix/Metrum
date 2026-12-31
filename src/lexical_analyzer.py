from parser import PoemParser

from models import GrammaticalCategory, LexicalAnalysis, Token
from tokenizer import tokenize


def analyze(tokens: list[Token]) -> LexicalAnalysis:
    nb_words = 0
    nb_punctuation = 0
    nb_distinct_words = 0

    word_freq = {}
    lemma_freq = {}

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


poem = PoemParser.parse(
    "Je chante. Le chant résonne. Il ferme la porte. La porte est fermée. Le voile voile le visage."
)
tokens = tokenize(poem.stanzas[0].verses[0].text)
print(tokens)
print("\n")

print(analyze(tokens))
# fr_core_news_md
