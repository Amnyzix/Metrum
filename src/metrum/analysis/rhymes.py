from collections import Counter
from dataclasses import dataclass
from enum import Enum

from metrum.core.models import GrammaticalCategory, Poem, Prononciation, Token
from metrum.core.phonetics import LEXIQUE_VOWELS


class RhymeGender(Enum):
    MASCULINE = "masculine"
    FEMININE = "feminine"


class RhymeQuality(Enum):
    POOR = "pauvre"
    SUFFICIENT = "suffisante"
    RICH = "riche"


class StanzaRhymePattern(Enum):
    COUPLET = "suivies"
    ALTERNATING = "croisées"
    ENCLOSED = "embrassées"
    MONORHYME = "monorimes"
    OTHER = "libre"


@dataclass
class VerseRhyme:
    verse_index: int
    word: str | None
    phon: str | None
    rhyme_sound: str | None
    gender: RhymeGender | None
    label: str


@dataclass
class RhymeGroup:
    label: str
    sound: str
    verse_indexes: list[int]
    words: list[str]
    quality: RhymeQuality
    genders: set[RhymeGender]
    has_identical_words: bool = False


@dataclass
class RhymeAnalysis:
    verse_rhymes: list[VerseRhyme]
    groups: list[RhymeGroup]
    scheme: str
    stanza_schemes: list[str]
    stanza_patterns: list[StanzaRhymePattern]


_TONIC_VOWELS = LEXIQUE_VOWELS - {"°"}
_TOLERANT_VOWEL_MAP: dict[str, str] = {
    "E": "e",
    "O": "o",
    "9": "2",
    "1": "5",
}
_MASCULINE_ES_WORDS = frozenset({"les", "des", "mes", "tes", "ses", "ces", "es"})


def extract_rhyme_sound(phon: str) -> str | None:
    if not phon:
        return None
    for idx in range(len(phon) - 1, -1, -1):
        if phon[idx] in _TONIC_VOWELS:
            return phon[idx:]
    for idx in range(len(phon) - 1, -1, -1):
        if phon[idx] in LEXIQUE_VOWELS:
            return phon[idx:]
    return None


def normalize_rhyme_sound(sound: str, tolerant: bool = True) -> str:
    if not tolerant:
        return sound
    return "".join(_TOLERANT_VOWEL_MAP.get(ch, ch) for ch in sound)


def detect_rhyme_gender(
    token: Token,
    pron: Prononciation | None,
) -> RhymeGender:
    word = token.token.lower().lstrip("-")
    if word.endswith("ent"):
        if pron is not None and pron.phon:
            return (
                RhymeGender.MASCULINE
                if pron.phon.endswith("@")
                else RhymeGender.FEMININE
            )
        if (
            token.pos == GrammaticalCategory.VERB
            and token.feats.get("Person") == "3"
            and token.feats.get("Number") == "Plur"
        ):
            return RhymeGender.FEMININE
        return RhymeGender.MASCULINE

    if word.endswith("es"):
        return (
            RhymeGender.MASCULINE
            if word in _MASCULINE_ES_WORDS
            else RhymeGender.FEMININE
        )

    if word.endswith("e"):
        return RhymeGender.FEMININE

    return RhymeGender.MASCULINE


def common_suffix_length(phons: list[str], tolerant: bool = True) -> int:
    if not phons:
        return 0
    normalized = [normalize_rhyme_sound(p, tolerant=tolerant) for p in phons]
    shortest = min(len(p) for p in normalized)
    count = 0
    for offset in range(1, shortest + 1):
        ch = normalized[0][-offset]
        if all(p[-offset] == ch for p in normalized[1:]):
            count += 1
        else:
            break
    return count


def classify_rhyme_quality(common_phonemes: int) -> RhymeQuality:
    if common_phonemes <= 1:
        return RhymeQuality.POOR
    if common_phonemes == 2:
        return RhymeQuality.SUFFICIENT
    return RhymeQuality.RICH


def _index_to_label(index: int) -> str:
    chars: list[str] = []
    n = index
    while True:
        chars.append(chr(ord("A") + (n % 26)))
        n = n // 26 - 1
        if n < 0:
            break
    return "".join(reversed(chars))


def _relabel_local(stanza_scheme: str) -> str:
    mapping: dict[str, str] = {}
    out: list[str] = []
    next_idx = 0
    for ch in stanza_scheme:
        if ch in ("-", "?"):
            out.append(ch)
            continue
        if ch not in mapping:
            mapping[ch] = _index_to_label(next_idx)
            next_idx += 1
        out.append(mapping[ch])
    return "".join(out)


def detect_stanza_pattern(stanza_scheme: str) -> StanzaRhymePattern:
    if "-" in stanza_scheme or "?" in stanza_scheme or len(stanza_scheme) < 2:
        return StanzaRhymePattern.OTHER

    local = _relabel_local(stanza_scheme)
    distinct = set(local)

    if len(distinct) == 1:
        if len(local) == 2:
            return StanzaRhymePattern.COUPLET
        return StanzaRhymePattern.MONORHYME

    if local == "ABBA":
        return StanzaRhymePattern.ENCLOSED

    if len(local) >= 4 and len(local) % 2 == 0:
        if local == "AB" * (len(local) // 2):
            return StanzaRhymePattern.ALTERNATING
        pairs = [local[i : i + 2] for i in range(0, len(local), 2)]
        if all(pair[0] == pair[1] for pair in pairs) and any(
            pairs[i] != pairs[i + 1] for i in range(len(pairs) - 1)
        ):
            return StanzaRhymePattern.COUPLET

    return StanzaRhymePattern.OTHER


def analyze_rhymes(poem: Poem, tolerant: bool = True) -> RhymeAnalysis:
    entries: list[
        tuple[int, str | None, str | None, str | None, RhymeGender | None, str | None]
    ] = []
    stanza_sizes: list[int] = []

    for stanza in poem.stanzas:
        stanza_sizes.append(len(stanza.verses))
        for verse in stanza.verses:
            words = [
                tok for tok in verse.tokens if tok.pos != GrammaticalCategory.PUNCT
            ]
            if not words:
                entries.append((verse.index, None, None, None, None, None))
                continue

            last_tok = words[-1]
            pron = last_tok.best_prononciation
            phon = pron.phon if pron is not None else None
            sound = extract_rhyme_sound(phon) if phon is not None else None
            gender = detect_rhyme_gender(last_tok, pron)
            key = (
                normalize_rhyme_sound(sound, tolerant=tolerant)
                if sound is not None
                else None
            )
            entries.append((verse.index, last_tok.token, phon, sound, gender, key))

    key_counts = Counter(key for *_, key in entries if key is not None)
    key_to_label: dict[str, str] = {}
    group_entries: dict[
        str, list[tuple[int, str, str, str, RhymeGender | None]]
    ] = {}
    verse_rhymes: list[VerseRhyme] = []

    for verse_index, word, phon, sound, gender, key in entries:
        if key is None:
            label = "?"
        elif key_counts[key] < 2:
            label = "-"
        else:
            if key not in key_to_label:
                key_to_label[key] = _index_to_label(len(key_to_label))
            label = key_to_label[key]
            assert word is not None and phon is not None and sound is not None
            group_entries.setdefault(label, []).append(
                (verse_index, word, phon, sound, gender)
            )

        verse_rhymes.append(
            VerseRhyme(
                verse_index=verse_index,
                word=word,
                phon=phon,
                rhyme_sound=sound,
                gender=gender,
                label=label,
            )
        )

    groups: list[RhymeGroup] = []
    for label, g_items in group_entries.items():
        sound_counts: Counter[str] = Counter(item[3] for item in g_items)
        display_sound = max(
            sound_counts,
            key=lambda s: (
                sound_counts[s],
                -next(i for i, it in enumerate(g_items) if it[3] == s),
            ),
        )
        phons = [item[2] for item in g_items]
        words = [item[1] for item in g_items]
        verse_indexes = [item[0] for item in g_items]
        genders = {item[4] for item in g_items if item[4] is not None}
        quality = classify_rhyme_quality(
            common_suffix_length(phons, tolerant=tolerant)
        )
        has_identical = len({w.lower() for w in words}) < len(words)
        groups.append(
            RhymeGroup(
                label=label,
                sound=display_sound,
                verse_indexes=verse_indexes,
                words=words,
                quality=quality,
                genders=genders,
                has_identical_words=has_identical,
            )
        )

    stanza_schemes: list[str] = []
    offset = 0
    for size in stanza_sizes:
        stanza_labels = [vr.label for vr in verse_rhymes[offset : offset + size]]
        stanza_schemes.append("".join(stanza_labels))
        offset += size

    scheme = " ".join(stanza_schemes)
    stanza_patterns = [detect_stanza_pattern(s) for s in stanza_schemes]

    return RhymeAnalysis(
        verse_rhymes=verse_rhymes,
        groups=groups,
        scheme=scheme,
        stanza_schemes=stanza_schemes,
        stanza_patterns=stanza_patterns,
    )
