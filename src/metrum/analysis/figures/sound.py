from collections import Counter, defaultdict

from metrum.analysis.figures.models import FigureCategory, StyleFigure
from metrum.analysis.figures.syntax import line_numbers_of, token_lemma, verse_words
from metrum.analysis.rhymes import normalize_rhyme_sound
from metrum.core.models import GrammaticalCategory, Stanza, Verse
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


def detect_sound_figures(
    stanza: Stanza,
    verse: Verse,
    *,
    tolerant: bool,
) -> list[StyleFigure]:
    """Détecte allitérations et assonances ancrées sur les mots lexicaux."""
    figures: list[StyleFigure] = []
    words = verse_words(verse)
    if len(words) < 3:
        return figures

    cons_counts: Counter[str] = Counter()
    cons_lemmas: dict[str, set[str]] = defaultdict(set)
    cons_lex_lemmas: dict[str, set[str]] = defaultdict(set)
    cons_words: dict[str, list[str]] = defaultdict(list)
    total_cons = 0

    vowel_counts: Counter[str] = Counter()
    vowel_lemmas: dict[str, set[str]] = defaultdict(set)
    vowel_lex_lemmas: dict[str, set[str]] = defaultdict(set)
    vowel_words: dict[str, list[str]] = defaultdict(list)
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
            elif ch not in _NON_SOUND_CHARS:
                cons_counts[ch] += 1
                total_cons += 1
                cons_lemmas[ch].add(lem)
                if is_lexical:
                    cons_lex_lemmas[ch].add(lem)
                if ch not in seen_c:
                    seen_c.add(ch)
                    cons_words[ch].append(tok.token)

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
                )
            )

    return figures
