from models import TokenType
from tokenizer import tokenize


def valid_tokens_text(tokens, wanted_tokens):
    return [token.token for token in tokens] == wanted_tokens


def valid_tokens_indexation(tokens, nb_wanted_indexes):
    if len(tokens) != nb_wanted_indexes:
        return False

    return tokens[0].index == 1 and all(
        token.index == i + 1 for i, token in enumerate(tokens)
    )


def test_tokenize_words():
    verse = "Toi qui oubliais le monde autour"
    tokens = tokenize(verse)
    assert all(token.token_type == TokenType.WORD for token in tokens)
    assert valid_tokens_text(
        tokens, ["Toi", "qui", "oubliais", "le", "monde", "autour"]
    )
    assert valid_tokens_indexation(tokens, 6)


def test_tokenize_punctuation():
    verse = ", ? . : ; ... !"
    tokens = tokenize(verse)
    assert all(token.token_type == TokenType.PUNCTUATION for token in tokens)
    assert valid_tokens_text(tokens, [",", "?", ".", ":", ";", "...", "!"])
    assert valid_tokens_indexation(tokens, 7)


def test_tokenize_hyphen():
    verse = "arc-en-ciel"
    tokens = tokenize(verse)
    assert valid_tokens_text(tokens, ["arc-en-ciel"])
    assert valid_tokens_indexation(tokens, 1)


def test_tokenize_empty_verse():
    verse = ""
    tokens = tokenize(verse)
    assert len(tokens) == 0


def test_token_indexes():
    verse = "Lorsqu'elle rentrait dans la pièce."
    tokens = tokenize(verse)
    assert valid_tokens_text(
        tokens, ["Lorsqu'", "elle", "rentrait", "dans", "la", "pièce", "."]
    )
    assert valid_tokens_indexation(tokens, 7)


def test_multiple_spaces():
    verse = "Me manquent  ces moments"
    tokens = tokenize(verse)
    assert all(token.token.strip() != "" for token in tokens)
    assert valid_tokens_text(tokens, ["Me", "manquent", "ces", "moments"])
    assert valid_tokens_indexation(tokens, 4)
