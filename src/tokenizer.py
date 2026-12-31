import spacy

from models import GrammaticalCategory, Token

nlp = spacy.load("fr_core_news_sm")


def tokenize(verse: str) -> list[Token]:
    tokens = []
    doc = nlp(verse)
    i = 1
    for token in doc:
        if token.text.strip() != "":
            pos = token.pos_
            tokens.append(
                Token(
                    token=token.text,
                    index=i,
                    pos=GrammaticalCategory[pos],
                    lemma=token.lemma_,
                )
            )
            i += 1
    return tokens


print(tokenize("Lorsqu'elles chantaient doucement."))
