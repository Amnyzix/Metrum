import stanza

from models import GrammaticalCategory, Token

nlp = stanza.Pipeline(lang="fr", processors="tokenize,pos,lemma", verbose=False)


def tokenize(verse: str) -> list[Token]:
    tokens = []
    doc = nlp(verse)
    i = 1

    for sent in doc.sentences:
        for token in sent.words:
            pos = token.upos
            tokens.append(
                Token(
                    token=token.text,
                    index=i,
                    pos=GrammaticalCategory[pos],
                    lemma=token.lemma,
                )
            )
            i += 1
    return tokens
