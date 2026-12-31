import argparse
from parser import PoemParser
from pathlib import Path

from lexical_analyzer import analyze
from models import (
    GrammaticalCategory,
    Poem,
    PoemAnalysis,
    RhymeGender,
    SyllableMode,
    Token,
)
from phonetic_engine import enrich_poem_phonetics, lexique_to_ipa
from prosody import count_verse_syllables
from rhyme_analyzer import analyze_rhymes
from tokenizer import tokenize_poem

DEFAULT_POEM_PATH = "../tests/poem_test.txt"


def get_poem_text(file_path: str | Path) -> str:
    candidate = Path(file_path)
    if candidate.is_file():
        return candidate.read_text(encoding="utf-8")

    base_dir = Path(__file__).resolve().parent
    resolved = base_dir / candidate
    return resolved.read_text(encoding="utf-8")


def build_poem(file_path: str | Path) -> Poem:
    return PoemParser.parse(get_poem_text(file_path))


def analyze_poem_text(source_text: str) -> PoemAnalysis:
    poem = PoemParser.parse(source_text)
    tokenize_poem(poem)
    enrich_poem_phonetics(poem)
    all_tokens = [
        token
        for stanza in poem.stanzas
        for verse in stanza.verses
        for token in verse.tokens
    ]
    lexical = analyze(all_tokens)
    rhymes = analyze_rhymes(poem)
    return PoemAnalysis(poem=poem, lexical=lexical, rhymes=rhymes)


def analyze_poem_file(file_path: str | Path) -> PoemAnalysis:
    return analyze_poem_text(get_poem_text(file_path))


def _format_token_phon(token: Token) -> str:
    if not token.prononciations:
        return f"[{token.token}?]"
    if len(token.prononciations) == 1:
        return lexique_to_ipa(token.prononciations[0].phon)
    return "/".join(lexique_to_ipa(pron.phon) for pron in token.prononciations)


def _format_top_freq(freq: dict[str, int], top_n: int) -> str:
    if not freq:
        return "aucun"
    items = sorted(freq.items(), key=lambda pair: (-pair[1], pair[0]))[:top_n]
    return ", ".join(f"{word} ({count})" for word, count in items)


def _format_rhyme_genders(genders: set[RhymeGender]) -> str:
    if genders == {RhymeGender.FEMININE}:
        return "féminine"
    if genders == {RhymeGender.MASCULINE}:
        return "masculine"
    return "mixte (F/M)"


def format_analysis(
    analysis: PoemAnalysis,
    top_n: int = 10,
    syllable_mode: SyllableMode = SyllableMode.METRIC,
) -> str:
    lines = ["=== Analyse du poème ==="]
    poem = analysis.poem
    all_verses = [verse for stanza in poem.stanzas for verse in stanza.verses]
    rhyme_by_verse = (
        {vr.verse_index: vr for vr in analysis.rhymes.verse_rhymes}
        if analysis.rhymes is not None
        else {}
    )

    if not all_verses:
        lines.append("Poème vide.")
    else:
        idx_width = len(str(max(verse.index for verse in all_verses)))
        text_width = max(len(verse.text) for verse in all_verses)
        phon_prefix = " " * (2 + idx_width + 3)

        for stanza in poem.stanzas:
            lines.append("")
            lines.append(f"[Strophe {stanza.index}]")
            for verse in stanza.verses:
                syll_info = count_verse_syllables(verse, mode=syllable_mode)
                if syll_info.nb_unknown:
                    syll_label = (
                        f"{syll_info.nb_syll}+ syll., "
                        f"{syll_info.nb_unknown} inconnu(s)"
                    )
                else:
                    syll_label = f"{syll_info.nb_syll} syll."
                rhyme_suffix = ""
                if verse.index in rhyme_by_verse:
                    rhyme_suffix = f"  [{rhyme_by_verse[verse.index].label}]"
                lines.append(
                    f"  {verse.index:>{idx_width}} | "
                    f"{verse.text:<{text_width}}  ({syll_label}){rhyme_suffix}"
                )
                phon_tokens = [
                    _format_token_phon(token)
                    for token in verse.tokens
                    if token.pos != GrammaticalCategory.PUNCT
                ]
                lines.append(f"{phon_prefix}{' '.join(phon_tokens)}")

    if analysis.rhymes is not None:
        rhymes = analysis.rhymes
        lines.extend(
            [
                "",
                "=== Analyse des rimes ===",
                f"Schéma         : {rhymes.scheme or 'aucun'}",
            ]
        )
        for idx, (stanza_scheme, pattern) in enumerate(
            zip(rhymes.stanza_schemes, rhymes.stanza_patterns), start=1
        ):
            lines.append(
                f"Strophe {idx:<6} : {stanza_scheme or 'vide'} ({pattern.value})"
            )
        for group in rhymes.groups:
            indexes = ", ".join(str(i) for i in group.verse_indexes)
            words = ", ".join(group.words)
            gender_label = _format_rhyme_genders(group.genders)
            identical = ", identique" if group.has_identical_words else ""
            lines.append(
                f"  {group.label} [{lexique_to_ipa(group.sound)}] : "
                f"vers {indexes} ({words}) — "
                f"{group.quality.value}, {gender_label}{identical}"
            )

    lex = analysis.lexical
    lines.extend(
        [
            "",
            "=== Analyse lexicale ===",
            f"Tokens         : {lex.nb_tokens}",
            f"Mots           : {lex.nb_words}",
            f"Mots distincts : {lex.nb_distinct_words}",
            f"Ponctuation    : {lex.nb_punctuation}",
            f"Top mots       : {_format_top_freq(lex.word_freq, top_n)}",
            f"Top lemmes     : {_format_top_freq(lex.lemma_freq, top_n)}",
        ]
    )
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> None:
    arg_parser = argparse.ArgumentParser(
        description="Analyse structurelle, phonétique et lexicale d'un poème."
    )
    arg_parser.add_argument(
        "file_path",
        nargs="?",
        default=DEFAULT_POEM_PATH,
        help="Chemin vers le fichier texte du poème.",
    )
    arg_parser.add_argument(
        "--syllables",
        choices=("metric", "oral"),
        default="metric",
        help="Mode de comptage des syllabes (défaut : metric).",
    )
    args = arg_parser.parse_args(argv)
    mode = SyllableMode(args.syllables)
    print(format_analysis(analyze_poem_file(args.file_path), syllable_mode=mode))


if __name__ == "__main__":
    main()
