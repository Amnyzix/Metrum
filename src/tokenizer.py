from spacy.lang.fr import French

from models import Token, TokenType

nlp = French()


def tokenize(verse):
    tokens = []
    doc = nlp(verse)
    i = 1
    for token in doc:
        if token.text.strip() != "":
            if token.is_punct:
                tokens.append(
                    Token(token=token.text, token_type=TokenType.PUNCTUATION, index=i)
                )
            else:
                tokens.append(
                    Token(token=token.text, token_type=TokenType.WORD, index=i)
                )
            i += 1
    return tokens
