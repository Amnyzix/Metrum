import re
from collections import Counter, defaultdict

from metrum.analysis.figures.models import FigureCategory, FigureSpan, StyleFigure
from metrum.analysis.figures.syntax import line_numbers_of, token_lemma, verse_words
from metrum.analysis.rhymes import normalize_rhyme_sound
from metrum.core.models import GrammaticalCategory, Stanza, Token, Verse
from metrum.core.phonetics import LEXIQUE_SEMIVOWELS, LEXIQUE_VOWELS, lexique_to_ipa

_LEXICAL_POS: frozenset[GrammaticalCategory] = frozenset(
    {
        GrammaticalCategory.NOUN,
        GrammaticalCategory.VERB,
        GrammaticalCategory.ADJ,
        GrammaticalCategory.ADV,
        GrammaticalCategory.PROPN,
    }
)
_NON_SOUND_CHARS: frozenset[str] = LEXIQUE_VOWELS | LEXIQUE_SEMIVOWELS
_VOWELS_NO_SCHWA: frozenset[str] = LEXIQUE_VOWELS - {"°"}
_VERY_FREQUENT_CONSONANTS: frozenset[str] = frozenset({"R", "l", "t", "d", "n"})
_FREQUENT_CONSONANTS: frozenset[str] = frozenset({"s", "k", "p", "m"})
_FREQUENT_VOWELS: frozenset[str] = frozenset({"a", "e", "i", "o"})

_CONSONANT_PATTERNS: dict[str, re.Pattern[str]] = {
    "s": re.compile(
        r"sc(?=[eiyéèêëîï])|ss|ç|c(?=[eiyéèêëîï])|t(?=i[aàâeéèêëioòôuùû])|s|x",
        re.IGNORECASE,
    ),
    "z": re.compile(
        r"z|(?<=[aeiouyàâäéèêëîïôöùûü])s(?=[aeiouyàâäéèêëîïôöùûü])|x",
        re.IGNORECASE,
    ),
    "S": re.compile(r"sch|ch|sh", re.IGNORECASE),
    "Z": re.compile(r"ge(?=[aouàâô])|g(?=[eiyéèêëîï])|j", re.IGNORECASE),
    "f": re.compile(r"ph|ff|f", re.IGNORECASE),
    "k": re.compile(r"qu|cc(?=[aouàâô])|ck|k|q|c(?![eiyéèêëîïh])|x", re.IGNORECASE),
    "g": re.compile(r"gu(?=[eiyéèêëîï])|gg|g(?![eiyéèêëîïn])", re.IGNORECASE),
    "N": re.compile(r"gn", re.IGNORECASE),
    "R": re.compile(r"rh|rr|r", re.IGNORECASE),
    "l": re.compile(r"ll|l", re.IGNORECASE),
    "m": re.compile(r"mm|m", re.IGNORECASE),
    "n": re.compile(r"nn|n", re.IGNORECASE),
    "p": re.compile(r"pp|p", re.IGNORECASE),
    "b": re.compile(r"bb|b", re.IGNORECASE),
    "t": re.compile(r"th|tt|t", re.IGNORECASE),
    "d": re.compile(r"dd|d", re.IGNORECASE),
    "v": re.compile(r"vv|v", re.IGNORECASE),
}

_VOWEL_PATTERNS: dict[str, re.Pattern[str]] = {
    "@": re.compile(r"[ae][nm](?![aeiouyàâäéèêëîïôöùûü])", re.IGNORECASE),
    "§": re.compile(r"o[nm](?![aeiouyàâäéèêëîïôöùûü])", re.IGNORECASE),
    "5": re.compile(
        r"(?:ain|aim|ein|eim|in|im|yn|ym)(?![aeiouyàâäéèêëîïôöùûü])",
        re.IGNORECASE,
    ),
    "5_tol": re.compile(
        r"(?:ain|aim|ein|eim|in|im|yn|ym|un|um)(?![aeiouyàâäéèêëîïôöùûü])",
        re.IGNORECASE,
    ),
    "1": re.compile(r"(?:un|um)(?![aeiouyàâäéèêëîïôöùûü])", re.IGNORECASE),
    "u": re.compile(r"où|oû|ou", re.IGNORECASE),
    "o": re.compile(r"eaux|eau|au|ô|o", re.IGNORECASE),
    "O": re.compile(r"eaux|eau|au|ô|o", re.IGNORECASE),
    "2": re.compile(r"œu|oeu|eû|eu", re.IGNORECASE),
    "9": re.compile(r"œu|oeu|eû|eu", re.IGNORECASE),
    "e": re.compile(
        r"aî|ai|eî|ei|é|è|ê|ë|er$|ez$|et$|e(?=[^aeiouyàâäéèêëîïôöùûü]{2})",
        re.IGNORECASE,
    ),
    "E": re.compile(
        r"aî|ai|eî|ei|é|è|ê|ë|er$|ez$|et$|e(?=[^aeiouyàâäéèêëîïôöùûü]{2})",
        re.IGNORECASE,
    ),
    "a": re.compile(r"à|â|a", re.IGNORECASE),
    "i": re.compile(r"î|ï|i|y", re.IGNORECASE),
    "y": re.compile(r"û|ü|u", re.IGNORECASE),
}


def _find_sound_spans(
    verse: Verse,
    tokens: list[Token],
    sound_ch: str,
    token_spans: dict[tuple[int, int], FigureSpan],
    *,
    tolerant: bool,
    is_vowel: bool,
) -> list[FigureSpan]:
    if not token_spans:
        return []
    if is_vowel:
        pat_key = "5_tol" if (sound_ch == "5" and tolerant) else sound_ch
        pattern = _VOWEL_PATTERNS.get(pat_key)
    else:
        pattern = _CONSONANT_PATTERNS.get(sound_ch)

    spans: list[FigureSpan] = []
    seen_toks: set[int] = set()
    for tok in tokens:
        if tok.index in seen_toks:
            continue
        seen_toks.add(tok.index)
        word_span = token_spans.get((verse.index, tok.index))
        if word_span is None:
            continue
        pron = tok.best_prononciation
        if pron is None or not pron.phon:
            continue
        if is_vowel:
            max_hits = sum(
                1
                for ch in pron.phon
                if ch in _VOWELS_NO_SCHWA
                and normalize_rhyme_sound(ch, tolerant=tolerant) == sound_ch
            )
        else:
            max_hits = sum(1 for ch in pron.phon if ch == sound_ch)
        if max_hits <= 0:
            continue

        matched_any = False
        if pattern is not None:
            for match_idx, match in enumerate(pattern.finditer(tok.token)):
                if match_idx >= max_hits:
                    break
                spans.append(
                    FigureSpan(
                        line_number=word_span.line_number,
                        start=word_span.start + match.start(),
                        end=word_span.start + match.end(),
                    )
                )
                matched_any = True
        if not matched_any:
            spans.append(word_span)

    spans.sort(key=lambda sp: (sp.line_number, sp.start, sp.end))
    return spans


def detect_sound_figures(
    stanza: Stanza,
    verse: Verse,
    *,
    tolerant: bool,
    token_spans: dict[tuple[int, int], FigureSpan] | None = None,
) -> list[StyleFigure]:
    """Détecte allitérations et assonances ancrées sur les mots lexicaux."""
    t_spans = token_spans or {}
    figures: list[StyleFigure] = []
    words = verse_words(verse)
    if len(words) < 3:
        return figures

    cons_counts: Counter[str] = Counter()
    cons_lemmas: dict[str, set[str]] = defaultdict(set)
    cons_lex_lemmas: dict[str, set[str]] = defaultdict(set)
    cons_words: dict[str, list[str]] = defaultdict(list)
    cons_tokens: dict[str, list[Token]] = defaultdict(list)
    total_cons = 0

    vowel_counts: Counter[str] = Counter()
    vowel_lemmas: dict[str, set[str]] = defaultdict(set)
    vowel_lex_lemmas: dict[str, set[str]] = defaultdict(set)
    vowel_words: dict[str, list[str]] = defaultdict(list)
    vowel_tokens: dict[str, list[Token]] = defaultdict(list)
    total_vowels = 0

    for tok in words:
        pron = tok.best_prononciation
        if pron is None or not pron.phon:
            continue
        lem = token_lemma(tok)
        is_lexical = tok.pos in _LEXICAL_POS
        seen_c: set[str] = set()
        seen_v: set[str] = set()
        for ch in pron.phon:
            if ch in _VOWELS_NO_SCHWA:
                key = normalize_rhyme_sound(ch, tolerant=tolerant)
                vowel_counts[key] += 1
                total_vowels += 1
                vowel_lemmas[key].add(lem)
                if is_lexical:
                    vowel_lex_lemmas[key].add(lem)
                if key not in seen_v:
                    seen_v.add(key)
                    vowel_words[key].append(tok.token)
                    vowel_tokens[key].append(tok)
            elif ch not in _NON_SOUND_CHARS:
                cons_counts[ch] += 1
                total_cons += 1
                cons_lemmas[ch].add(lem)
                if is_lexical:
                    cons_lex_lemmas[ch].add(lem)
                if ch not in seen_c:
                    seen_c.add(ch)
                    cons_words[ch].append(tok.token)
                    cons_tokens[ch].append(tok)

    line_nums = line_numbers_of([verse])

    if total_cons > 0:
        qualifying_cons = []
        for ch, count in cons_counts.items():
            density = count / total_cons
            lex_count = len(cons_lex_lemmas[ch])
            all_count = len(cons_lemmas[ch])
            if ch in _VERY_FREQUENT_CONSONANTS:
                ok = count >= 4 and lex_count >= 3 and density >= 0.28
            elif ch in _FREQUENT_CONSONANTS:
                ok = (
                    count >= 4
                    and all_count >= 3
                    and density >= 0.25
                    and (lex_count >= 3 or (lex_count >= 2 and count >= 5))
                )
            else:
                ok = (
                    count >= 3
                    and lex_count >= 2
                    and all_count >= 3
                    and density >= 0.22
                )
            if ok:
                qualifying_cons.append((count, density, ch))
        if qualifying_cons:
            count, density, ch = max(qualifying_cons)
            ipa_sym = lexique_to_ipa(ch)
            shown_words = list(dict.fromkeys(cons_words[ch]))[:6]
            figures.append(
                StyleFigure(
                    figure_type="alliteration",
                    label="Allitération",
                    category=FigureCategory.SOUND,
                    description=(
                        f"Répétition du son [{ipa_sym}] ({count} occurrences, "
                        f"{round(density * 100)} % des consonnes)."
                    ),
                    excerpt=", ".join(shown_words),
                    verse_indexes=[verse.index],
                    line_numbers=line_nums,
                    stanza_index=stanza.index,
                    spans=_find_sound_spans(
                        verse,
                        cons_tokens[ch],
                        ch,
                        t_spans,
                        tolerant=tolerant,
                        is_vowel=False,
                    ),
                )
            )

    if total_vowels > 0:
        qualifying_vowels = []
        for ch, count in vowel_counts.items():
            min_count = 4 if ch in _FREQUENT_VOWELS else 3
            density = count / total_vowels
            if (
                count >= min_count
                and len(vowel_lex_lemmas[ch]) >= 3
                and density >= 0.35
            ):
                qualifying_vowels.append((count, density, ch))
        if qualifying_vowels:
            count, density, ch = max(qualifying_vowels)
            ipa_sym = lexique_to_ipa(ch)
            shown_words = list(dict.fromkeys(vowel_words[ch]))[:6]
            figures.append(
                StyleFigure(
                    figure_type="assonance",
                    label="Assonance",
                    category=FigureCategory.SOUND,
                    description=(
                        f"Répétition du son [{ipa_sym}] ({count} occurrences, "
                        f"{round(density * 100)} % des voyelles)."
                    ),
                    excerpt=", ".join(shown_words),
                    verse_indexes=[verse.index],
                    line_numbers=line_nums,
                    stanza_index=stanza.index,
                    spans=_find_sound_spans(
                        verse,
                        vowel_tokens[ch],
                        ch,
                        t_spans,
                        tolerant=tolerant,
                        is_vowel=True,
                    ),
                )
            )

    return figures
