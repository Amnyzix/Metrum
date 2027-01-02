"""Analyse sensible V1 : émotions, musicalité, souffle/enjambements et voix.

100 % local : réutilise les embeddings Stanza centrés, les phonèmes
``Lexique383``, les dépendances ``depparse`` et traits morphologiques Stanza,
ainsi que les analyses de rimes et de figures déjà calculées.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from functools import lru_cache

import numpy as np

from metrum.analysis.figures.models import FiguresAnalysis, FigureSpan
from metrum.analysis.figures.syntax import build_poem_token_spans, spans_for_tokens
from metrum.analysis.rhymes import RhymeAnalysis, RhymeQuality
from metrum.core.models import (
    GrammaticalCategory,
    Poem,
    Token,
    Verse,
    VerseSyllables,
)
from metrum.core.phonetics import LEXIQUE_VOWELS
from metrum.core.semantics import centered_word_vector, load_semantic_seeds

_LEXICAL_POS: frozenset[GrammaticalCategory] = frozenset(
    {
        GrammaticalCategory.NOUN,
        GrammaticalCategory.ADJ,
        GrammaticalCategory.VERB,
        GrammaticalCategory.ADV,
    }
)
_EMOTION_POS: frozenset[GrammaticalCategory] = _LEXICAL_POS | {
    GrammaticalCategory.INTJ
}
_NEG_TOKENS: frozenset[str] = frozenset(
    {"ne", "n'", "n’", "pas", "plus", "jamais", "rien", "aucun", "sans", "guère"}
)
_PAUSE_PUNCT: frozenset[str] = frozenset({".", "!", "?", ";", ":", "…", ","})
_CONTINUATION_WORDS: frozenset[str] = frozenset(
    {
        "qui",
        "que",
        "qu'",
        "qu’",
        "dont",
        "où",
        "dans",
        "de",
        "d'",
        "d’",
        "des",
        "du",
        "à",
        "au",
        "aux",
        "sur",
        "sous",
        "pour",
        "par",
        "sans",
        "avec",
        "vers",
        "chez",
        "et",
        "ou",
        "mais",
    }
)

_FLUID_CONSONANTS: frozenset[str] = frozenset("lmnNvzZ")
_HARD_CONSONANTS: frozenset[str] = frozenset("ptkbdg")
_BRIGHT_VOWELS: frozenset[str] = frozenset("iyeE29")
_DARK_VOWELS: frozenset[str] = frozenset("uoO@§")
_NASAL_VOWELS: frozenset[str] = frozenset("@§51")

_FIRST_PERSON: frozenset[str] = frozenset(
    {
        "je",
        "j'",
        "j’",
        "moi",
        "me",
        "m'",
        "m’",
        "mon",
        "ma",
        "mes",
        "nous",
        "notre",
        "nos",
    }
)
_FIRST_PLURAL: frozenset[str] = frozenset({"nous", "notre", "nos"})
_SECOND_PERSON: frozenset[str] = frozenset(
    {"tu", "toi", "te", "t'", "t’", "ton", "ta", "tes", "vous", "votre", "vos"}
)
_THIRD_PERSON: frozenset[str] = frozenset(
    {"il", "ils", "elle", "elles", "lui", "leur", "leurs", "on"}
)

_EMOTION_META: dict[str, tuple[str, str, float]] = {
    "melancolie": ("Mélancolie", "#3B5B7C", -0.75),
    "nostalgie": ("Nostalgie", "#687382", -0.35),
    "tendresse": ("Tendresse", "#B06A72", 0.65),
    "passion": ("Passion", "#A43747", 0.50),
    "joie": ("Joie", "#B5812A", 0.95),
    "espoir": ("Espoir", "#4F8360", 0.75),
    "serenite": ("Sérénité", "#3A6F72", 0.45),
    "merveille": ("Émerveillement", "#5B528A", 0.65),
    "angoisse": ("Angoisse", "#5E4658", -0.90),
    "revolte": ("Révolte", "#A8422E", -0.80),
}

_FALLBACK_EMOTION_SEEDS: dict[str, list[str]] = {
    "melancolie": [
        "mélancolie",
        "mélancolique",
        "tristesse",
        "triste",
        "chagrin",
        "larme",
        "pleurer",
        "solitude",
        "solitaire",
        "peine",
        "deuil",
        "soupir",
        "soupirer",
        "souffrance",
        "souffrir",
        "douleur",
        "désespoir",
        "ennui",
        "lassitude",
        "las",
        "affliction",
        "détresse",
        "malheur",
        "sanglot",
        "sangloter",
        "hélas",
        "navré",
        "accablé",
        "morose",
    ],
    "nostalgie": [
        "nostalgie",
        "nostalgique",
        "souvenir",
        "autrefois",
        "jadis",
        "naguère",
        "regret",
        "regretter",
        "enfance",
        "absence",
        "oubli",
        "oublier",
        "mémoire",
        "vestige",
        "révolu",
        "évanoui",
        "passé",
        "disparu",
        "antan",
    ],
    "tendresse": [
        "tendresse",
        "tendre",
        "affection",
        "affectueux",
        "caresse",
        "caresser",
        "douceur",
        "doux",
        "chérir",
        "clémence",
        "clément",
        "réconfort",
        "réconforter",
        "bonté",
        "bercer",
        "blottir",
        "consoler",
        "consolation",
        "bienveillance",
        "amitié",
        "amour",
        "aimer",
        "dévouement",
        "câlin",
    ],
    "passion": [
        "passion",
        "passionné",
        "ardeur",
        "ardent",
        "désir",
        "désirer",
        "ivresse",
        "ivre",
        "fièvre",
        "fiévreux",
        "étreinte",
        "étreindre",
        "baiser",
        "amant",
        "amoureux",
        "fougue",
        "fougueux",
        "vertige",
        "volupté",
        "enivrer",
        "frémir",
        "exaltation",
        "sensuel",
        "enflammer",
        "embrasement",
        "brûlant",
    ],
    "joie": [
        "joie",
        "joyeux",
        "bonheur",
        "heureux",
        "rire",
        "sourire",
        "allégresse",
        "fête",
        "gai",
        "gaieté",
        "radieux",
        "ravi",
        "ravissement",
        "danser",
        "chanter",
        "jubilation",
        "liesse",
        "enjoué",
        "épanoui",
        "plaisir",
        "réjouir",
    ],
    "espoir": [
        "espoir",
        "espérer",
        "espérance",
        "promesse",
        "avenir",
        "renaître",
        "renaissance",
        "confiance",
        "confiant",
        "courage",
        "courageux",
        "élan",
        "envol",
        "éclaircie",
        "délivrance",
        "salut",
        "foi",
        "persévérance",
        "optimisme",
        "lendemain",
        "audace",
        "résilience",
    ],
    "serenite": [
        "sérénité",
        "serein",
        "calme",
        "paix",
        "paisible",
        "quiétude",
        "repos",
        "reposer",
        "apaiser",
        "apaisement",
        "tranquille",
        "tranquillité",
        "harmonie",
        "harmonieux",
        "doucement",
        "placide",
        "sagesse",
        "sage",
        "recueillement",
        "sommeil",
        "endormi",
    ],
    "merveille": [
        "émerveillement",
        "émerveiller",
        "merveille",
        "merveilleux",
        "sublime",
        "mystère",
        "mystérieux",
        "sacré",
        "grâce",
        "gracieux",
        "beauté",
        "miracle",
        "miraculeux",
        "prodige",
        "prodigieux",
        "enchantement",
        "enchanter",
        "splendeur",
        "splendide",
        "extase",
        "fascination",
        "infini",
        "féerie",
        "contempler",
        "contemplation",
        "rêve",
        "rêver",
    ],
    "angoisse": [
        "angoisse",
        "angoisser",
        "peur",
        "effroi",
        "terreur",
        "terrible",
        "terrifier",
        "crainte",
        "craindre",
        "hantise",
        "hanter",
        "frisson",
        "frissonner",
        "trembler",
        "gouffre",
        "abîme",
        "néant",
        "épouvante",
        "panique",
        "menace",
        "menacer",
        "fantôme",
        "spectre",
        "cauchemar",
        "agonie",
        "trépas",
        "mort",
        "mourir",
        "funèbre",
        "tombe",
        "tombeau",
    ],
    "revolte": [
        "révolte",
        "révolter",
        "colère",
        "colérique",
        "rage",
        "fureur",
        "furieux",
        "haine",
        "haïr",
        "indignation",
        "indigner",
        "amertume",
        "amer",
        "rancœur",
        "rancune",
        "mépris",
        "mépriser",
        "dégoût",
        "sarcasme",
        "brutal",
        "cruel",
        "cruauté",
        "féroce",
        "violent",
        "violence",
        "cri",
        "crier",
        "hurler",
        "briser",
        "frapper",
        "bataille",
        "combat",
        "vengeance",
        "maudire",
    ],
}


@dataclass
class EmotionScore:
    key: str
    label: str
    color: str
    share: float
    score: float
    words: list[str] = field(default_factory=list)
    line_numbers: list[int] = field(default_factory=list)
    spans: list[FigureSpan] = field(default_factory=list)


@dataclass
class ValencePoint:
    label: str
    index: int
    valence: float
    line_numbers: list[int] = field(default_factory=list)


@dataclass
class StanzaEmotion:
    stanza_index: int
    line_numbers: list[int]
    emotions: list[str]
    words: list[str]
    color: str | None = None
    spans: list[FigureSpan] = field(default_factory=list)


@dataclass
class SoundHighlight:
    kind: str
    label: str
    verse_index: int
    line_number: int | None
    excerpt: str


@dataclass
class SoundSenseAlignment:
    status: str
    title: str
    detail: str


@dataclass
class MusicalityProfile:
    fluidity_balance: float
    vowel_darkness: float
    nasal_density: float
    echo_density: float
    fluid_label: str
    vowel_label: str
    echo_label: str
    nasal_label: str = "Modéré"
    highlights: list[SoundHighlight] = field(default_factory=list)


@dataclass
class Enjambment:
    from_verse: int
    to_verse: int
    from_line: int | None
    to_line: int | None
    excerpt: str
    spans: list[FigureSpan] = field(default_factory=list)


@dataclass
class BreathProfile:
    enjambments: list[Enjambment] = field(default_factory=list)
    enjambment_ratio: float = 0.0
    punctuation_rate: float = 0.0
    exclamation_count: int = 0
    question_count: int = 0
    ellipsis_count: int = 0
    pace_label: str = "Posé"
    syllable_profile: list[dict[str, int | None]] = field(default_factory=list)


@dataclass
class VoiceProfile:
    stance_label: str
    first_person: int
    second_person: int
    third_person: int
    dominant_tenses: list[str] = field(default_factory=list)
    style_label: str = "Équilibré"
    verb_ratio: float = 0.0
    adj_ratio: float = 0.0


@dataclass
class AtmosphereAnalysis:
    summary: str
    dominant_emotion: str | None
    emotions: list[EmotionScore] = field(default_factory=list)
    valence_arc: list[ValencePoint] = field(default_factory=list)
    stanza_progression: list[StanzaEmotion] = field(default_factory=list)
    sound_sense: SoundSenseAlignment = field(
        default_factory=lambda: SoundSenseAlignment("neutral", "Son & sens", "")
    )
    musicality: MusicalityProfile = field(
        default_factory=lambda: MusicalityProfile(
            0.5, 0.5, 0.0, 0.0, "Équilibré", "Nuancé", "Sobre"
        )
    )
    breath: BreathProfile = field(default_factory=BreathProfile)
    voice: VoiceProfile = field(
        default_factory=lambda: VoiceProfile("Impersonnel", 0, 0, 0)
    )


def _clamp(value: float, low: float = 0.0, high: float = 1.0) -> float:
    return max(low, min(high, value))


@lru_cache(maxsize=1)
def _get_emotion_resources() -> tuple[dict[str, np.ndarray], dict[str, frozenset[str]]]:
    raw_seeds = load_semantic_seeds().get("emotion_seeds") or _FALLBACK_EMOTION_SEEDS
    centroids: dict[str, np.ndarray] = {}
    seed_sets: dict[str, frozenset[str]] = {}
    for key in _EMOTION_META:
        words = [w.lower() for w in raw_seeds.get(key, ())]
        seed_sets[key] = frozenset(words)
        vecs = [v for w in words if (v := centered_word_vector(w)) is not None]
        if not vecs:
            continue
        centroid = np.mean(vecs, axis=0)
        norm = float(np.linalg.norm(centroid))
        if norm > 0.0:
            centroids[key] = (centroid / norm).astype(np.float32)
    return centroids, seed_sets


def _build_negated_tokens(poem: Poem) -> set[tuple[int, int]]:
    """Repère les tokens sous portée d'une négation (``ne… pas``, ``sans``, ``ni``)."""
    negated: set[tuple[int, int]] = set()
    for stanza in poem.stanzas:
        sent_neg_heads: set[tuple[int, int]] = set()
        for verse in stanza.verses:
            for tok in verse.tokens:
                if tok.sent_id is None or tok.head_id is None:
                    continue
                low = tok.token.lower()
                lem = (tok.lemma or "").lower()
                if low in _NEG_TOKENS or lem in _NEG_TOKENS:
                    sent_neg_heads.add((tok.sent_id, tok.head_id))

        for verse in stanza.verses:
            non_punct = [
                tok for tok in verse.tokens if tok.pos != GrammaticalCategory.PUNCT
            ]
            for i, tok in enumerate(non_punct):
                if (
                    tok.sent_id is not None
                    and tok.word_id is not None
                    and (tok.sent_id, tok.word_id) in sent_neg_heads
                ):
                    negated.add((verse.index, tok.index))
                    continue
                if (
                    tok.sent_id is not None
                    and tok.head_id is not None
                    and tok.deprel == "xcomp"
                    and (tok.sent_id, tok.head_id) in sent_neg_heads
                ):
                    negated.add((verse.index, tok.index))
                    continue
                if i > 0 and non_punct[i - 1].token.lower() in ("sans", "ni"):
                    negated.add((verse.index, tok.index))
    return negated


def _analyze_emotions(
    poem: Poem,
    token_spans: dict[tuple[int, int], FigureSpan],
) -> tuple[
    list[EmotionScore],
    list[ValencePoint],
    list[StanzaEmotion],
    str | None,
    str | None,
]:
    centroids, seed_sets = _get_emotion_resources()
    negated = _build_negated_tokens(poem)

    raw_scores: dict[str, float] = {k: 0.0 for k in _EMOTION_META}
    emo_pairs: dict[str, list[tuple[Verse, Token]]] = {k: [] for k in _EMOTION_META}
    emo_words: dict[str, list[str]] = {k: [] for k in _EMOTION_META}
    emo_word_seen: dict[str, set[str]] = {k: set() for k in _EMOTION_META}

    all_verses = [v for s in poem.stanzas for v in s.verses]
    use_stanzas = len(poem.stanzas) >= 2
    verse_valences: dict[int, list[float]] = {v.index: [] for v in all_verses}
    stanza_valences: dict[int, list[float]] = {s.index: [] for s in poem.stanzas}
    stanza_scores: dict[int, dict[str, float]] = {
        s.index: {k: 0.0 for k in _EMOTION_META} for s in poem.stanzas
    }
    stanza_words: dict[int, list[str]] = {s.index: [] for s in poem.stanzas}
    stanza_word_seen: dict[int, set[str]] = {s.index: set() for s in poem.stanzas}
    stanza_pairs: dict[int, list[tuple[Verse, Token]]] = {
        s.index: [] for s in poem.stanzas
    }

    for stanza in poem.stanzas:
        for verse in stanza.verses:
            for tok in verse.tokens:
                if tok.pos not in _EMOTION_POS:
                    continue
                low = tok.token.lower()
                lem = (tok.lemma or tok.token).lower()
                is_neg = (verse.index, tok.index) in negated

                matched_key: str | None = None
                weight = 0.0

                for key in _EMOTION_META:
                    sset = seed_sets.get(key, frozenset())
                    if lem in sset or low in sset:
                        matched_key = key
                        weight = 0.85
                        break

                if matched_key is None and centroids:
                    vec = centered_word_vector(lem)
                    if vec is None:
                        vec = centered_word_vector(low)
                    if vec is not None:
                        sims = sorted(
                            ((k, float(vec @ c)) for k, c in centroids.items()),
                            key=lambda pair: -pair[1],
                        )
                        best_k, best_s = sims[0]
                        second_s = sims[1][1] if len(sims) > 1 else 0.0
                        if best_s >= 0.40 and (
                            best_s - second_s >= 0.05 or best_s >= 0.48
                        ):
                            matched_key = best_k
                            weight = best_s

                if matched_key is None:
                    continue

                base_val = _EMOTION_META[matched_key][2]
                if is_neg:
                    adj_val = -0.5 * base_val
                    verse_valences[verse.index].append(adj_val)
                    stanza_valences[stanza.index].append(adj_val)
                    continue

                raw_scores[matched_key] += weight
                emo_pairs[matched_key].append((verse, tok))
                if low not in emo_word_seen[matched_key]:
                    emo_word_seen[matched_key].add(low)
                    emo_words[matched_key].append(tok.token)

                stanza_scores[stanza.index][matched_key] += weight
                stanza_pairs[stanza.index].append((verse, tok))
                if low not in stanza_word_seen[stanza.index]:
                    stanza_word_seen[stanza.index].add(low)
                    stanza_words[stanza.index].append(tok.token)

                verse_valences[verse.index].append(base_val)
                stanza_valences[stanza.index].append(base_val)

    total_score = sum(raw_scores.values())
    emotions: list[EmotionScore] = []
    if total_score > 0.0:
        for key, score in sorted(raw_scores.items(), key=lambda pair: -pair[1]):
            if score <= 0.0:
                continue
            label, color, _ = _EMOTION_META[key]
            pairs = emo_pairs[key]
            line_numbers = sorted(
                {v.line_number for v, _ in pairs if v.line_number is not None}
            )
            emotions.append(
                EmotionScore(
                    key=key,
                    label=label,
                    color=color,
                    share=round((score / total_score) * 100.0, 1),
                    score=round(score, 2),
                    words=emo_words[key][:6],
                    line_numbers=line_numbers,
                    spans=spans_for_tokens(pairs, token_spans),
                )
            )
        emotions = emotions[:5]

    valence_arc: list[ValencePoint] = []
    if use_stanzas:
        for stanza in poem.stanzas:
            vals = stanza_valences[stanza.index]
            mean_val = (
                round(_clamp(sum(vals) / len(vals), -1.0, 1.0), 2) if vals else 0.0
            )
            lines = [
                v.line_number for v in stanza.verses if v.line_number is not None
            ]
            valence_arc.append(
                ValencePoint(
                    label=f"S{stanza.index}",
                    index=stanza.index,
                    valence=mean_val,
                    line_numbers=lines,
                )
            )
    elif len(all_verses) >= 2:
        for verse in all_verses:
            vals = verse_valences[verse.index]
            mean_val = (
                round(_clamp(sum(vals) / len(vals), -1.0, 1.0), 2) if vals else 0.0
            )
            lines = [verse.line_number] if verse.line_number is not None else []
            valence_arc.append(
                ValencePoint(
                    label=f"V{verse.index}",
                    index=verse.index,
                    valence=mean_val,
                    line_numbers=lines,
                )
            )

    stanza_progression: list[StanzaEmotion] = []
    if use_stanzas:
        for stanza in poem.stanzas:
            s_scores = stanza_scores[stanza.index]
            ranked = [
                (k, sc)
                for k, sc in sorted(s_scores.items(), key=lambda pair: -pair[1])
                if sc > 0.0
            ]
            lines = [
                v.line_number for v in stanza.verses if v.line_number is not None
            ]
            if ranked:
                top_keys = [ranked[0][0]]
                if len(ranked) >= 2 and ranked[1][1] >= ranked[0][1] * 0.45:
                    top_keys.append(ranked[1][0])
                emo_labels = [_EMOTION_META[k][0] for k in top_keys]
                color = _EMOTION_META[top_keys[0]][1]
                words = stanza_words[stanza.index][:4]
                spans = spans_for_tokens(stanza_pairs[stanza.index], token_spans)
            else:
                emo_labels = ["Neutre"]
                color = None
                words = []
                spans = []
            stanza_progression.append(
                StanzaEmotion(
                    stanza_index=stanza.index,
                    line_numbers=lines,
                    emotions=emo_labels,
                    words=words,
                    color=color,
                    spans=spans,
                )
            )

    dominant_emotion = emotions[0].label if emotions else None
    dominant_key = emotions[0].key if emotions else None
    return emotions, valence_arc, stanza_progression, dominant_emotion, dominant_key


def _analyze_musicality(
    poem: Poem,
    rhymes: RhymeAnalysis,
    figures: FiguresAnalysis,
) -> MusicalityProfile:
    fluid = hard = bright = dark = nasal = total_vowels = 0
    all_verses = [v for s in poem.stanzas for v in s.verses]

    for verse in all_verses:
        for tok in verse.tokens:
            best = tok.best_prononciation
            if best is None or not best.phon:
                continue
            for ch in best.phon:
                if ch in _FLUID_CONSONANTS:
                    fluid += 1
                elif ch in _HARD_CONSONANTS:
                    hard += 1
                if ch in LEXIQUE_VOWELS:
                    total_vowels += 1
                    if ch in _BRIGHT_VOWELS:
                        bright += 1
                    elif ch in _DARK_VOWELS:
                        dark += 1
                    if ch in _NASAL_VOWELS:
                        nasal += 1

    if fluid + hard > 0:
        hard_ratio = hard / (fluid + hard)
        fluidity_balance = round(_clamp(0.5 + (hard_ratio - 0.48) * 1.8), 2)
    else:
        fluidity_balance = 0.5

    if bright + dark > 0:
        dark_ratio = dark / (bright + dark)
        vowel_darkness = round(_clamp(0.5 + (dark_ratio - 0.38) * 2.0), 2)
    else:
        vowel_darkness = 0.5

    nasal_density = round(nasal / total_vowels, 3) if total_vowels > 0 else 0.0
    if nasal_density < 0.11:
        nasal_label = "Peu nasal"
    elif nasal_density >= 0.22:
        nasal_label = "Très résonant"
    else:
        nasal_label = "Modéré"

    highlights: list[SoundHighlight] = []
    if len(all_verses) >= 2:
        perc_best: tuple[float, Verse] | None = None
        fluid_best: tuple[float, Verse] | None = None
        nasal_best: tuple[float, Verse] | None = None
        for verse in all_verses:
            v_fl = v_hd = v_ns = v_tv = 0
            for tok in verse.tokens:
                best = tok.best_prononciation
                if best is None or not best.phon:
                    continue
                for ch in best.phon:
                    if ch in _FLUID_CONSONANTS:
                        v_fl += 1
                    elif ch in _HARD_CONSONANTS:
                        v_hd += 1
                    if ch in LEXIQUE_VOWELS:
                        v_tv += 1
                        if ch in _NASAL_VOWELS:
                            v_ns += 1
            if v_fl + v_hd >= 4:
                h_r = v_hd / (v_fl + v_hd)
                f_r = v_fl / (v_fl + v_hd)
                if h_r >= 0.58 and (perc_best is None or h_r > perc_best[0]):
                    perc_best = (h_r, verse)
                if f_r >= 0.65 and (fluid_best is None or f_r > fluid_best[0]):
                    fluid_best = (f_r, verse)
            if v_tv >= 5:
                n_r = v_ns / v_tv
                if n_r >= 0.28 and (nasal_best is None or n_r > nasal_best[0]):
                    nasal_best = (n_r, verse)

        if perc_best is not None:
            v = perc_best[1]
            highlights.append(
                SoundHighlight(
                    kind="percussive",
                    label="Plus sec",
                    verse_index=v.index,
                    line_number=v.line_number,
                    excerpt=v.text,
                )
            )
        if fluid_best is not None and (
            perc_best is None or fluid_best[1].index != perc_best[1].index
        ):
            v = fluid_best[1]
            highlights.append(
                SoundHighlight(
                    kind="fluid",
                    label="Plus fluide",
                    verse_index=v.index,
                    line_number=v.line_number,
                    excerpt=v.text,
                )
            )
        if nasal_best is not None:
            v = nasal_best[1]
            highlights.append(
                SoundHighlight(
                    kind="nasal",
                    label="Plus nasal",
                    verse_index=v.index,
                    line_number=v.line_number,
                    excerpt=v.text,
                )
            )

    echo_lines: set[int] = set()
    for group in rhymes.groups:
        if group.quality in (RhymeQuality.RICH, RhymeQuality.SUFFICIENT):
            echo_lines.update(group.verse_indexes)
    for fig in figures.figures:
        if fig.figure_type in ("alliteration", "assonance"):
            echo_lines.update(fig.verse_indexes)

    echo_density = (
        round(len(echo_lines) / len(all_verses), 2) if all_verses else 0.0
    )

    if fluidity_balance < 0.40:
        fluid_label = "Fluide"
    elif fluidity_balance > 0.60:
        fluid_label = "Percussif"
    else:
        fluid_label = "Équilibré"

    if vowel_darkness < 0.40:
        vowel_label = "Clair"
    elif vowel_darkness > 0.60:
        vowel_label = "Grave"
    else:
        vowel_label = "Nuancé"

    if echo_density >= 0.60:
        echo_label = "Très sonore"
    elif echo_density >= 0.30:
        echo_label = "Sonore"
    else:
        echo_label = "Sobre"

    return MusicalityProfile(
        fluidity_balance=fluidity_balance,
        vowel_darkness=vowel_darkness,
        nasal_density=nasal_density,
        echo_density=echo_density,
        fluid_label=fluid_label,
        vowel_label=vowel_label,
        echo_label=echo_label,
        nasal_label=nasal_label,
        highlights=highlights,
    )


def _analyze_breath(
    poem: Poem,
    verse_syllables: list[VerseSyllables],
    token_spans: dict[tuple[int, int], FigureSpan],
) -> BreathProfile:
    all_verses = [v for s in poem.stanzas for v in s.verses]
    enjambments: list[Enjambment] = []
    exclamations = questions = ellipses = total_punct = 0
    transitions = 0

    for stanza in poem.stanzas:
        for i, v1 in enumerate(stanza.verses):
            for tok in v1.tokens:
                if tok.pos == GrammaticalCategory.PUNCT:
                    total_punct += 1
                    if tok.token == "!":
                        exclamations += 1
                    elif tok.token == "?":
                        questions += 1
                    elif tok.token in ("…", "..."):
                        ellipses += 1

            if i >= len(stanza.verses) - 1:
                continue
            transitions += 1
            v2 = stanza.verses[i + 1]
            last_tok = v1.tokens[-1] if v1.tokens else None
            end_punct = (
                last_tok.token
                if last_tok is not None and last_tok.pos == GrammaticalCategory.PUNCT
                else ""
            )
            if end_punct in _PAUSE_PUNCT:
                continue

            w1_list = [t for t in v1.tokens if t.pos != GrammaticalCategory.PUNCT]
            w2_list = [t for t in v2.tokens if t.pos != GrammaticalCategory.PUNCT]
            if not w1_list or not w2_list:
                continue
            w1_last = w1_list[-1]
            w2_first = w2_list[0]

            same_sent = (
                w1_last.sent_id is not None
                and w2_first.sent_id is not None
                and w1_last.sent_id == w2_first.sent_id
            )
            is_cont = w2_first.token.lower() in _CONTINUATION_WORDS or w2_first.pos in (
                GrammaticalCategory.VERB,
                GrammaticalCategory.AUX,
            )
            if same_sent or is_cont:
                enjambments.append(
                    Enjambment(
                        from_verse=v1.index,
                        to_verse=v2.index,
                        from_line=v1.line_number,
                        to_line=v2.line_number,
                        excerpt=f"… {w1_last.token} / {w2_first.token} …",
                        spans=spans_for_tokens(
                            [(v1, w1_last), (v2, w2_first)], token_spans
                        ),
                    )
                )

    enj_ratio = round(len(enjambments) / transitions, 2) if transitions > 0 else 0.0
    punct_rate = round(total_punct / len(all_verses), 2) if all_verses else 0.0
    expressive_count = exclamations + questions + ellipses

    if enj_ratio >= 0.35:
        pace_label = "Suspendu / fluide"
    elif expressive_count >= max(2, len(all_verses) * 0.4):
        pace_label = "Heurté / expressif"
    else:
        pace_label = "Posé"

    syllable_profile = [
        {
            "verse_index": v.index,
            "line_number": v.line_number,
            "nb_syll": s.nb_syll,
        }
        for v, s in zip(all_verses, verse_syllables)
    ]

    return BreathProfile(
        enjambments=enjambments,
        enjambment_ratio=enj_ratio,
        punctuation_rate=punct_rate,
        exclamation_count=exclamations,
        question_count=questions,
        ellipsis_count=ellipses,
        pace_label=pace_label,
        syllable_profile=syllable_profile,
    )


def _classify_verb_tense(tok: Token) -> str | None:
    feats = tok.feats
    mood = feats.get("Mood", "")
    tense = feats.get("Tense", "")
    if mood == "Imp":
        return "impératif"
    if mood == "Cnd":
        return "conditionnel"
    if mood == "Sub":
        return "subjonctif"
    if tense == "Pres":
        return "présent"
    if tense == "Imp":
        return "imparfait"
    if tense == "Past":
        return "passé simple"
    if tense == "Fut":
        return "futur"
    return None


def _analyze_voice(poem: Poem) -> VoiceProfile:
    first = first_pl = second = third = 0
    verb_count = adj_count = lex_count = 0
    tense_counts: Counter[str] = Counter()

    for stanza in poem.stanzas:
        for verse in stanza.verses:
            for tok in verse.tokens:
                if tok.pos == GrammaticalCategory.PUNCT:
                    continue
                low = tok.token.lower()
                person = tok.feats.get("Person", "")

                if low in _FIRST_PERSON:
                    first += 1
                    if low in _FIRST_PLURAL:
                        first_pl += 1
                elif low in _SECOND_PERSON:
                    second += 1
                elif low in _THIRD_PERSON and tok.pos == GrammaticalCategory.PRON:
                    third += 1
                elif tok.pos in (GrammaticalCategory.VERB, GrammaticalCategory.AUX):
                    if person == "1":
                        first += 1
                        if tok.feats.get("Number") == "Plur":
                            first_pl += 1
                    elif person == "2":
                        second += 1
                    elif person == "3":
                        third += 1

                if tok.pos in (GrammaticalCategory.VERB, GrammaticalCategory.AUX):
                    tense = _classify_verb_tense(tok)
                    if tense is not None:
                        tense_counts[tense] += 1

                if tok.pos in _LEXICAL_POS:
                    lex_count += 1
                    if tok.pos == GrammaticalCategory.VERB:
                        verb_count += 1
                    elif tok.pos == GrammaticalCategory.ADJ:
                        adj_count += 1

    if first > 0 and second > 0:
        stance_label = "Intime (je → tu)"
    elif first > 0 and first >= third:
        stance_label = "Collectif (nous)" if first_pl > first / 2 else "Lyrique (je)"
    elif second > 0 and second >= third:
        stance_label = "Adresse (tu / vous)"
    elif third > 0:
        stance_label = "Tableau / récit (il / elle)"
    else:
        stance_label = "Impersonnel"

    dominant_tenses = [tense for tense, _ in tense_counts.most_common(2)]
    verb_ratio = round(verb_count / lex_count, 2) if lex_count > 0 else 0.0
    adj_ratio = round(adj_count / lex_count, 2) if lex_count > 0 else 0.0

    if verb_ratio - adj_ratio >= 0.14:
        style_label = "Dynamique / en mouvement"
    elif adj_ratio - verb_ratio >= 0.10:
        style_label = "Imagé / descriptif"
    else:
        style_label = "Équilibré"

    return VoiceProfile(
        stance_label=stance_label,
        first_person=first,
        second_person=second,
        third_person=third,
        dominant_tenses=dominant_tenses,
        style_label=style_label,
        verb_ratio=verb_ratio,
        adj_ratio=adj_ratio,
    )


def _de_label(key: str) -> str:
    label = _EMOTION_META[key][0].lower()
    if label and label[0] in "aàâeéèêëiîïoôuùûy":
        return f"d'{label}"
    return f"de {label}"


def _build_summary(
    dominant_emotion: str | None,
    emotions: list[EmotionScore],
    musicality: MusicalityProfile,
    breath: BreathProfile,
    voice: VoiceProfile,
) -> str:
    parts: list[str] = []
    if dominant_emotion is not None and emotions:
        if len(emotions) >= 2 and emotions[1].share >= 20.0:
            tone = (
                f"Registre {_de_label(emotions[0].key)} et "
                f"{_de_label(emotions[1].key)}"
            )
        else:
            tone = f"Registre {_de_label(emotions[0].key)}"
    else:
        tone = "Tonalité retenue"

    stance = voice.stance_label.lower()
    if stance != "impersonnel":
        parts.append(f"{tone}, voix {stance}.")
    else:
        parts.append(f"{tone}.")

    sound_desc = (
        f"Sonorités {musicality.fluid_label.lower()}s"
        if musicality.fluid_label != "Équilibré"
        else "Sonorités équilibrées"
    )
    vowel_desc = (
        f"timbre {musicality.vowel_label.lower()}"
        if musicality.vowel_label != "Nuancé"
        else "timbre nuancé"
    )
    enj_n = len(breath.enjambments)
    if enj_n == 0:
        pace_desc = f"rythme {breath.pace_label.lower()}"
    elif enj_n == 1:
        pace_desc = f"rythme {breath.pace_label.lower()} (1 enjambement)"
    else:
        pace_desc = f"rythme {breath.pace_label.lower()} ({enj_n} enjambements)"

    parts.append(f"{sound_desc}, {vowel_desc} et {pace_desc}.")
    return " ".join(parts)


def _fluid_adj_fp(fluid_label: str) -> str:
    if fluid_label == "Fluide":
        return "fluides"
    if fluid_label == "Percussif":
        return "percussives"
    return "équilibrées"


def _analyze_sound_sense(
    dominant_key: str | None,
    musicality: MusicalityProfile,
    breath: BreathProfile,
) -> SoundSenseAlignment:
    """Explique l'accord ou le contraste entre texture sonore et émotion."""
    fluid = musicality.fluid_label
    fluid_fp = _fluid_adj_fp(fluid)
    vowel = musicality.vowel_label

    if dominant_key is None:
        return SoundSenseAlignment(
            status="neutral",
            title="Effet sonore dominant",
            detail=(
                f"Sonorités {fluid_fp} et timbre {vowel.lower()} : "
                "aucun pôle n'est « meilleur » dans l'absolu, tout dépend "
                "du rythme et du climat recherchés."
            ),
        )

    de_lbl = _de_label(dominant_key)

    if dominant_key in ("tendresse", "serenite"):
        if fluid == "Percussif":
            return SoundSenseAlignment(
                status="contrast",
                title="Contraste son / sens",
                detail=(
                    f"Registre {de_lbl} mais consonnes percussives : "
                    "la lecture paraît plus sèche que douce. À garder pour "
                    "un effet de retenue ou de tension, sinon adoucir "
                    "le vers signalé ci-dessous."
                ),
            )
        if fluid == "Fluide":
            return SoundSenseAlignment(
                status="aligned",
                title="Accord son / sens",
                detail=(
                    f"Consonnes fluides en accord naturel avec le registre "
                    f"{de_lbl} (diction souple, coulante et apaisante)."
                ),
            )

    if dominant_key in ("melancolie", "nostalgie"):
        if vowel == "Grave" or fluid == "Fluide" or musicality.nasal_density >= 0.18:
            return SoundSenseAlignment(
                status="aligned",
                title="Accord son / sens",
                detail=(
                    f"Matière sonore ample et résonante qui soutient le "
                    f"registre {de_lbl} (lecture lente et enveloppante)."
                ),
            )
        if fluid == "Percussif" and vowel == "Clair":
            return SoundSenseAlignment(
                status="contrast",
                title="Contraste son / sens",
                detail=(
                    f"Registre {de_lbl} mais sonorités sèches et claires : "
                    "effet plus nerveux ou incisif que rêveur."
                ),
            )

    if dominant_key in ("joie", "espoir", "merveille"):
        if vowel == "Clair" or fluid == "Fluide":
            return SoundSenseAlignment(
                status="aligned",
                title="Accord son / sens",
                detail=(
                    "Voyelles claires et rythme léger qui accompagnent "
                    f"naturellement l'élan {de_lbl}."
                ),
            )
        if vowel == "Grave" and fluid == "Percussif":
            return SoundSenseAlignment(
                status="contrast",
                title="Contraste son / sens",
                detail=(
                    f"Registre {de_lbl} sur une texture grave et heurtée : "
                    "la tonalité sonne plus solennelle ou retenue."
                ),
            )

    if dominant_key in ("passion", "revolte"):
        if (
            fluid == "Percussif"
            or breath.enjambment_ratio >= 0.3
            or breath.exclamation_count > 0
        ):
            return SoundSenseAlignment(
                status="aligned",
                title="Accord son / sens",
                detail=(
                    f"Texture vive et appuyée en accord avec le registre "
                    f"{de_lbl} (attaques marquées ou souffle tendu)."
                ),
            )
        if fluid == "Fluide" and vowel == "Clair" and breath.enjambment_ratio < 0.2:
            return SoundSenseAlignment(
                status="contrast",
                title="Contraste son / sens",
                detail=(
                    f"Registre {de_lbl} porté par des sons fluides et clairs : "
                    "produit un contraste contenu ou feutré."
                ),
            )

    if dominant_key == "angoisse":
        if fluid == "Percussif" or vowel == "Grave" or breath.enjambment_ratio >= 0.3:
            return SoundSenseAlignment(
                status="aligned",
                title="Accord son / sens",
                detail=(
                    f"Texture tendue en accord avec le registre {de_lbl} "
                    "(attaques marquées, gravité ou souffle suspendu)."
                ),
            )
        if fluid == "Fluide" and vowel == "Clair":
            return SoundSenseAlignment(
                status="contrast",
                title="Contraste son / sens",
                detail=(
                    f"Registre {de_lbl} porté par des sons fluides et clairs : "
                    "produit un contraste troublant ou ironique."
                ),
            )

    return SoundSenseAlignment(
        status="neutral",
        title="Texture équilibrée",
        detail=(
            f"Registre {de_lbl} sur des sonorités {fluid_fp} et "
            f"un timbre {vowel.lower()} : base souple qui ne force pas "
            "l'oreille dans un sens unique."
        ),
    )


def analyze_atmosphere(
    poem: Poem,
    rhymes: RhymeAnalysis,
    figures: FiguresAnalysis,
    verse_syllables: list[VerseSyllables],
) -> AtmosphereAnalysis:
    """Calcule la lecture sensible V1.5 (émotions, musicalité, souffle, voix)."""
    if not poem.stanzas or not any(s.verses for s in poem.stanzas):
        return AtmosphereAnalysis(
            summary="Écrivez quelques vers pour révéler l'atmosphère du poème.",
            dominant_emotion=None,
        )

    token_spans = build_poem_token_spans(poem)
    (
        emotions,
        valence_arc,
        stanza_progression,
        dominant_emotion,
        dominant_key,
    ) = _analyze_emotions(poem, token_spans)
    musicality = _analyze_musicality(poem, rhymes, figures)
    breath = _analyze_breath(poem, verse_syllables, token_spans)
    voice = _analyze_voice(poem)
    sound_sense = _analyze_sound_sense(dominant_key, musicality, breath)
    summary = _build_summary(dominant_emotion, emotions, musicality, breath, voice)

    return AtmosphereAnalysis(
        summary=summary,
        dominant_emotion=dominant_emotion,
        emotions=emotions,
        valence_arc=valence_arc,
        stanza_progression=stanza_progression,
        sound_sense=sound_sense,
        musicality=musicality,
        breath=breath,
        voice=voice,
    )
