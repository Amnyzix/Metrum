"""Moteur de recherche de synonymes contextualisé pour la poésie française.

Ce module exploite le thésaurus MyThes de LibreOffice (``data/thes_fr.dat``)
couplé à ``Lexique383``, ``prosody.count_verse_syllables`` et ``rhyme_analyzer``
afin de proposer des synonymes :

1. **Chargement et indexation** : lecture paresseuse et mise en cache de
   ``thes_fr.dat`` ainsi que d'un index inverse ``lemme -> formes fléchies``
   construit à partir de ``Lexique383``.
2. **Résolution du mot cible** : récupération du ``Token`` dans le vers et de
   son contexte (position en fin de vers, syllabes actuelles, rime éventuelle).
3. **Extraction brute** : recherche par forme de surface et par lemme, filtrage
   par catégorie grammaticale (UPOS), exclusion des locutions multi-mots et des
   auto-références, déduplication avec suivi du rang et du nombre de sens.
4. **Accord morphologique** : flexion automatique du synonyme (genre, nombre,
   mode/temps/personne des verbes) à partir des traits Stanza et de
   ``Lexique383``, récupération de sa prononciation et respect de la casse.
5. **Simulation prosodique en contexte** : remplacement du token dans une copie
   du vers puis recalcul complet via ``count_verse_syllables`` (gère l'élision
   du mot précédent et le *e* caduc du synonyme devant le mot suivant).
   Vérifie également la conservation de la rime si le mot est en fin de vers.
6. **Scoring et tri** : classement par pertinence combinant qualité d'accord,
   proximité dans le thésaurus, fréquence littéraire (``freqlivres``) et
   conservation éventuelle de la rime.
7. **API publique** : ``find_synonyms(...)`` retourne un ``SynonymSearchResult``
   prêt à être consommé par le CLI ou l'API web FastAPI.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from models import (
    GrammaticalCategory,
    Prononciation,
    SyllableMode,
    SynonymCandidate,
    SynonymSearchResult,
    Token,
    Verse,
)
from phonetic_engine import (
    LEXIQUE,
    _item_freq,
    _matches_upos,
    _to_prononciation,
    lexique_to_ipa,
)
from prosody import count_verse_syllables
from rhyme_analyzer import extract_rhyme_sound, normalize_rhyme_sound

DEFAULT_THESAURUS_PATH = (
    Path(__file__).resolve().parent.parent / "data" / "thes_fr.dat"
)

# Correspondance entre les étiquettes MyThes (normalisées en minuscules)
# et les catégories universelles UPOS utilisées dans metrum.
_THES_POS_TO_UPOS: dict[str, set[GrammaticalCategory]] = {
    "nom": {GrammaticalCategory.NOUN},
    "verbe": {GrammaticalCategory.VERB, GrammaticalCategory.AUX},
    "adjectif": {GrammaticalCategory.ADJ},
    "adj": {GrammaticalCategory.ADJ},
    "adverbe": {GrammaticalCategory.ADV},
    "adv": {GrammaticalCategory.ADV},
    "interjection": {GrammaticalCategory.INTJ},
    "pronom": {GrammaticalCategory.PRON},
    "conjonction": {GrammaticalCategory.CCONJ, GrammaticalCategory.SCONJ},
    "preposition": {GrammaticalCategory.ADP},
    "préposition": {GrammaticalCategory.ADP},
    "determinant": {GrammaticalCategory.DET},
    "déterminant": {GrammaticalCategory.DET},
}

# Conversion des traits morphologiques UD (Stanza) vers les codes ``infover``
# de Lexique383 (ex. ``Mood=Ind|Tense=Imp|Person=3|Number=Plur`` -> ``ind:imp:3p``).
_MOOD_MAP: dict[str, str] = {
    "Ind": "ind",
    "Sub": "sub",
    "Cnd": "cnd",
    "Imp": "imp",
}

_TENSE_MAP: dict[str, str] = {
    "Pres": "pre",
    "Imp": "imp",
    "Past": "pas",
    "Fut": "fut",
}

_NUMBER_TO_LEX: dict[str, str] = {
    "Sing": "s",
    "Plur": "p",
}

_GENDER_TO_LEX: dict[str, str] = {
    "Masc": "m",
    "Fem": "f",
}

# Formes verbales strictement syncrétiques en français : si une entrée de
# Lexique383 omet l'une des deux étiquettes, l'autre donne la même forme.
_SYNCRETIC_INFOVER: dict[str, tuple[str, ...]] = {
    "ind:imp:1s": ("ind:imp:2s",),
    "ind:imp:2s": ("ind:imp:1s",),
    "cnd:pre:1s": ("cnd:pre:2s",),
    "cnd:pre:2s": ("cnd:pre:1s",),
}


# ===========================================================================
# === Étape 1 : Chargement et indexation (thes_fr.dat + inverse Lexique383) ===
# ===========================================================================


@dataclass(frozen=True)
class ThesaurusSense:
    """Représente un sens d'une entrée MyThes et ses synonymes ordonnés."""

    categories: frozenset[GrammaticalCategory]
    synonyms: tuple[str, ...]


@dataclass
class _RawSynonym:
    """Accumulateur interne des statistiques d'un synonyme avant accord."""

    word: str
    best_rank: int
    sense_hits: int = 1


def _parse_pos_header(raw_pos: str) -> frozenset[GrammaticalCategory]:
    """Convertit un en-tête de catégorie MyThes en ensemble UPOS.

    Gère les variations de casse (``(Nom)`` / ``(nom)`` / ``(adj)``), les
    catégories multiples sur une même ligne (``(Adjectif Nom)``) ainsi que
    les entrées indéterminées (``(?)``), retournées comme ensemble vide.
    """
    cleaned = raw_pos.strip()
    if not (cleaned.startswith("(") and cleaned.endswith(")")):
        return frozenset()

    inner = cleaned[1:-1].strip().lower()
    if not inner or inner == "?":
        return frozenset()

    categories: set[GrammaticalCategory] = set()
    for part in inner.split():
        categories.update(_THES_POS_TO_UPOS.get(part, ()))
    return frozenset(categories)


@lru_cache(maxsize=2)
def _load_thesaurus_cached(path_str: str) -> dict[str, list[ThesaurusSense]]:
    """Lit et indexe un fichier ``thes_fr.dat`` (format MyThes) en mémoire."""
    path = Path(path_str)
    raw_bytes = path.read_bytes()
    lines_bytes = raw_bytes.splitlines()
    if not lines_bytes:
        return {}

    # La première ligne d'un fichier MyThes indique son encodage (ex. "UTF-8").
    encoding = lines_bytes[0].decode("ascii", errors="ignore").strip() or "utf-8"
    lines = raw_bytes.decode(encoding, errors="replace").splitlines()

    index: dict[str, list[ThesaurusSense]] = {}
    cursor = 1
    total_lines = len(lines)

    while cursor < total_lines:
        header = lines[cursor]
        parts = header.split("|")
        if len(parts) != 2 or not parts[1].isdigit():
            cursor += 1
            continue

        headword = parts[0].strip().lower()
        sense_count = int(parts[1])
        senses: list[ThesaurusSense] = []

        for offset in range(1, sense_count + 1):
            if cursor + offset >= total_lines:
                break
            row_parts = lines[cursor + offset].split("|")
            if len(row_parts) < 2:
                continue

            # Certaines rares lignes de thes_fr.dat omettent la parenthèse POS.
            first_field = row_parts[0].strip()
            if first_field.startswith("(") and first_field.endswith(")"):
                categories = _parse_pos_header(first_field)
                raw_syns = row_parts[1:]
            else:
                categories = frozenset()
                raw_syns = row_parts

            synonyms = tuple(s.strip() for s in raw_syns if s.strip())
            if synonyms:
                senses.append(ThesaurusSense(categories=categories, synonyms=synonyms))

        if headword and senses:
            index.setdefault(headword, []).extend(senses)

        cursor += sense_count + 1

    return index


def load_thesaurus(
    path: Path = DEFAULT_THESAURUS_PATH,
) -> dict[str, list[ThesaurusSense]]:
    """Charge (avec cache) le thésaurus MyThes depuis ``path``."""
    return _load_thesaurus_cached(str(path.resolve()))


@lru_cache(maxsize=1)
def _get_lexique_lemma_index() -> dict[str, list]:
    """Construit un index inverse ``lemme -> entrées Lexique383``.

    Permet de retrouver en ``O(1)`` toutes les formes fléchies d'un lemme
    (singulier/pluriel, masculin/féminin, conjugaisons verbales) lors de
    l'étape d'accord automatique.
    """
    lemma_index: dict[str, list] = {}
    for value in LEXIQUE.lexique.values():
        items = value if isinstance(value, list) else [value]
        for item in items:
            lemma_key = item.lemme.lower()
            lemma_index.setdefault(lemma_key, []).append(item)
    return lemma_index


# ===========================================================================
# === Étape 2 : Résolution du mot cible et de son contexte dans le vers  ===
# ===========================================================================


def _locate_target(verse: Verse, token_index: int) -> tuple[int, Token, bool]:
    """Trouve le token cible dans ``verse`` et indique s'il porte la rime.

    Retourne ``(list_pos, target_token, is_verse_end)`` où ``list_pos`` est
    l'indice dans ``verse.tokens`` et ``is_verse_end`` vaut ``True`` si le mot
    est le dernier token non-ponctuation du vers.
    """
    list_pos = -1
    target_token: Token | None = None
    last_word_pos = -1

    for idx, tok in enumerate(verse.tokens):
        if tok.pos != GrammaticalCategory.PUNCT:
            last_word_pos = idx
        if tok.index == token_index:
            list_pos = idx
            target_token = tok

    if target_token is None:
        raise ValueError(
            f"Token d'index {token_index} introuvable dans le vers {verse.index}."
        )

    is_verse_end = (
        target_token.pos != GrammaticalCategory.PUNCT and list_pos == last_word_pos
    )
    return list_pos, target_token, is_verse_end


# ===========================================================================
# === Étape 3 : Extraction et nettoyage des synonymes bruts               ===
# ===========================================================================


def _extract_raw_synonyms(
    token: Token,
    thesaurus: dict[str, list[ThesaurusSense]],
) -> list[_RawSynonym]:
    """Extrait les synonymes bruts compatibles avec la catégorie du token.

    Stratégie :
    - interroge le thésaurus par forme de surface **et** par lemme (car
      ``thes_fr.dat`` mélange formes fléchies et lemmes) ;
    - filtre les sens par UPOS compatible (en conservant les sens sans
      catégorie connue) avec repli sur tous les sens si le filtre vide tout ;
    - exclut les locutions multi-mots et les auto-références ;
    - fusionne les doublons en conservant le meilleur rang et le nombre de sens.
    """
    lookup_keys: list[str] = []
    surface_lower = token.token.lower()
    if surface_lower:
        lookup_keys.append(surface_lower)
    if token.lemma:
        lemma_lower = token.lemma.lower()
        if lemma_lower not in lookup_keys:
            lookup_keys.append(lemma_lower)

    all_senses: list[ThesaurusSense] = []
    for key in lookup_keys:
        all_senses.extend(thesaurus.get(key, ()))

    if not all_senses:
        return []

    matching_senses = [
        sense
        for sense in all_senses
        if not sense.categories or token.pos in sense.categories
    ]
    selected_senses = matching_senses if matching_senses else all_senses

    excluded = set(lookup_keys)
    collected: dict[str, _RawSynonym] = {}

    for sense in selected_senses:
        seen_in_sense: set[str] = set()
        for rank, syn in enumerate(sense.synonyms):
            # En V1, on écarte les locutions multi-mots pour garder un accord fiable.
            if " " in syn or not syn:
                continue
            key = syn.lower()
            if key in excluded or key in seen_in_sense:
                continue
            seen_in_sense.add(key)

            existing = collected.get(key)
            if existing is None:
                collected[key] = _RawSynonym(word=syn, best_rank=rank, sense_hits=1)
            else:
                existing.best_rank = min(existing.best_rank, rank)
                existing.sense_hits += 1

    return list(collected.values())


# ===========================================================================
# === Étape 4 : Accord morphologique (croisement Stanza + Lexique383)     ===
# ===========================================================================


def _stanza_feats_to_infover(feats: dict[str, str]) -> str | None:
    """Traduit les traits verbaux UD (Stanza) en tag ``infover`` Lexique383."""
    verb_form = feats.get("VerbForm")
    if verb_form == "Inf":
        return "inf"
    if verb_form == "Part":
        tense = feats.get("Tense")
        if tense == "Past" or feats.get("Voice") == "Pass":
            return "par:pas"
        if tense == "Pres":
            return "par:pre"
        return None

    mood = _MOOD_MAP.get(feats.get("Mood", ""))
    tense = _TENSE_MAP.get(feats.get("Tense", ""))
    person = feats.get("Person", "")
    number = _NUMBER_TO_LEX.get(feats.get("Number", ""))

    if mood and tense and person in ("1", "2", "3") and number:
        return f"{mood}:{tense}:{person}{number}"
    return None


def _extract_infover_tags(infover: str) -> list[str]:
    """Extrait les tags ``infover`` uniques et non vides d'une entrée Lexique."""
    if not infover:
        return []
    tags: list[str] = []
    seen: set[str] = set()
    for raw_tag in infover.strip().strip('"').split(";"):
        tag = raw_tag.strip()
        if tag and tag not in seen:
            seen.add(tag)
            tags.append(tag)
    return tags


def _infover_has_tag(infover: str, expected_tag: str) -> bool:
    """Vérifie si ``expected_tag`` figure dans le champ ``infover`` Lexique383."""
    return expected_tag in _extract_infover_tags(infover)


def _score_infover_against_feats(tag: str, feats: dict[str, str]) -> int:
    """Évalue la compatibilité d'un tag ``infover`` avec les traits Stanza.

    Permet de départager plusieurs analyses valides de ``Lexique383`` (ex.
    ``ind:imp:1s`` vs ``ind:imp:2s``) même si Stanza se trompe sur le temps
    ou le mode.
    """
    verb_form = feats.get("VerbForm")
    tense_feat = feats.get("Tense")
    if tag == "inf":
        return 4 if verb_form == "Inf" else 0
    if tag == "par:pas":
        score = 2 if verb_form == "Part" else 0
        if tense_feat == "Past" or feats.get("Voice") == "Pass":
            score += 2
        return score
    if tag == "par:pre":
        score = 2 if verb_form == "Part" else 0
        if tense_feat == "Pres":
            score += 2
        return score

    parts = tag.split(":")
    if len(parts) != 3:
        return 0

    mood, tense, person_number = parts
    score = 0
    if verb_form == "Fin" or feats.get("Mood"):
        score += 1
    if person_number and person_number[0] == feats.get("Person"):
        score += 3
    if person_number[1:] == _NUMBER_TO_LEX.get(feats.get("Number", "")):
        score += 2
    if mood == _MOOD_MAP.get(feats.get("Mood", "")):
        score += 2
    if tense == _TENSE_MAP.get(feats.get("Tense", "")):
        score += 1
    return score


def _resolve_target_infover(target_token: Token) -> str | None:
    """Détermine l'``infover`` cible en croisant Stanza et ``Lexique383``.

    Corrige les erreurs fréquentes de Stanza sur la morphologie verbale (ex.
    imparfait ``réfugiais`` étiqueté ``Tense=Pres`` ou subjonctif ``souvienne``
    étiqueté ``Mood=Ind``) tout en utilisant les traits de personne/nombre pour
    désambiguïser les formes syncrétiques dans ``Lexique383``.
    """
    stanza_tag = _stanza_feats_to_infover(target_token.feats)
    raw_entry = LEXIQUE.lexique.get(target_token.token.lower())
    if raw_entry is None:
        return stanza_tag

    items = raw_entry if isinstance(raw_entry, list) else [raw_entry]
    pos_items = [it for it in items if _matches_upos(it, target_token.pos)]
    if target_token.lemma:
        lemma_lower = target_token.lemma.lower()
        lemma_items = [it for it in pos_items if it.lemme.lower() == lemma_lower]
        if lemma_items:
            pos_items = lemma_items

    lex_tags: list[str] = []
    seen: set[str] = set()
    for item in pos_items:
        for tag in _extract_infover_tags(item.infover):
            if tag not in seen:
                seen.add(tag)
                lex_tags.append(tag)

    if not lex_tags:
        return stanza_tag
    if stanza_tag in lex_tags:
        return stanza_tag
    if len(lex_tags) == 1:
        return lex_tags[0]
    return max(
        lex_tags, key=lambda tag: _score_infover_against_feats(tag, target_token.feats)
    )


def _match_gender_number(
    items: list,
    gender: str | None,
    number: str | None,
    *,
    require_gender: bool,
) -> tuple[list, bool]:
    """Filtre des entrées Lexique383 par genre et nombre.

    Retourne ``(résultats, accord_exact)`` sans jamais vider la liste.
    """
    candidates = items
    exact = True

    if number:
        strict_num = [it for it in candidates if it.nombre == number]
        loose_num = [it for it in candidates if it.nombre in (number, "")]
        if strict_num:
            candidates = strict_num
        elif loose_num:
            candidates = loose_num
        else:
            exact = False

    if gender and require_gender:
        strict_gen = [it for it in candidates if it.genre == gender]
        loose_gen = [it for it in candidates if it.genre in (gender, "")]
        if strict_gen:
            candidates = strict_gen
        elif loose_gen:
            candidates = loose_gen
        else:
            exact = False

    return candidates, exact


def _pick_best_lexique_item(
    items: list,
    *,
    preferred_gender: str | None = None,
    preferred_number: str | None = None,
):
    """Sélectionne la meilleure entrée Lexique383 (spécificité puis fréquence)."""
    def sort_key(item) -> tuple[int, int, float]:
        gen_bonus = int(bool(preferred_gender and item.genre == preferred_gender))
        num_bonus = int(bool(preferred_number and item.nombre == preferred_number))
        return (gen_bonus, num_bonus, _item_freq(item))

    return max(items, key=sort_key)


def _apply_case_like(source: str, replacement: str) -> str:
    """Reproduit la casse (MAJUSCULES ou Initiale) du mot remplacé."""
    if len(source) > 1 and source.isupper():
        return replacement.upper()
    if source and source[0].isupper():
        return replacement[0].upper() + replacement[1:]
    return replacement


def _inflect_candidate(
    raw_syn: str,
    target_token: Token,
    lemma_index: dict[str, list],
) -> tuple[str, str, Prononciation, float, bool, bool] | None:
    """Accorde un synonyme brut sur les traits morphologiques du token cible.

    Retourne ``(mot_accordé, lemme, prononciation, freq, exact_agreement,
    same_gender)`` ou ``None`` si le synonyme est absent de ``Lexique383``.
    """
    raw_entry = LEXIQUE.lexique.get(raw_syn.lower())
    if raw_entry is None:
        return None
    seed_items = raw_entry if isinstance(raw_entry, list) else [raw_entry]

    # On cible d'abord les entrées du synonyme ayant la même UPOS que la source.
    seed_pos = [it for it in seed_items if _matches_upos(it, target_token.pos)]
    if not seed_pos:
        return None

    chosen_seed = _pick_best_lexique_item(seed_pos)
    lemma = chosen_seed.lemme.lower()

    # Récupère toutes les formes fléchies de ce lemme compatibles avec l'UPOS.
    family = [
        it
        for it in lemma_index.get(lemma, seed_pos)
        if _matches_upos(it, target_token.pos)
    ]
    if not family:
        family = seed_pos

    target_gender = _GENDER_TO_LEX.get(target_token.feats.get("Gender", ""))
    target_number = _NUMBER_TO_LEX.get(target_token.feats.get("Number", ""))
    exact_agreement = True
    same_gender = False

    if target_token.pos == GrammaticalCategory.ADJ:
        # Pour un adjectif, on vise l'accord strict en genre ET en nombre.
        matched, exact_agreement = _match_gender_number(
            family, target_gender, target_number, require_gender=True
        )
        chosen = _pick_best_lexique_item(
            matched,
            preferred_gender=target_gender,
            preferred_number=target_number,
        )
        same_gender = bool(target_gender and chosen.genre in (target_gender, ""))

    elif target_token.pos == GrammaticalCategory.NOUN:
        # Pour un nom, on accorde en nombre sans rejeter un synonyme d'autre
        # genre (ex. "nuit" [F] -> "crépuscule" [M]), tout en le bonusant.
        matched, exact_agreement = _match_gender_number(
            family, target_gender, target_number, require_gender=False
        )
        chosen = _pick_best_lexique_item(
            matched,
            preferred_gender=target_gender,
            preferred_number=target_number,
        )
        same_gender = bool(target_gender and chosen.genre == target_gender)

    elif target_token.pos in (GrammaticalCategory.VERB, GrammaticalCategory.AUX):
        expected_infover = _resolve_target_infover(target_token)
        matched = family
        if expected_infover:
            by_verb = [
                it for it in family if _infover_has_tag(it.infover, expected_infover)
            ]
            if not by_verb:
                for alt_tag in _SYNCRETIC_INFOVER.get(expected_infover, ()):
                    by_verb = [
                        it for it in family if _infover_has_tag(it.infover, alt_tag)
                    ]
                    if by_verb:
                        break
            if not by_verb:
                # Évite de retomber sur un infinitif, présent ou participe hors temps
                # lorsqu'une conjugaison manque dans Lexique383 (ex. tapir, terrer).
                return None
            matched = by_verb

        # Participe passé : on accorde également en genre et en nombre.
        if expected_infover == "par:pas" and (target_gender or target_number):
            matched, gn_exact = _match_gender_number(
                matched, target_gender, target_number, require_gender=True
            )
            exact_agreement = exact_agreement and gn_exact

        chosen = _pick_best_lexique_item(
            matched,
            preferred_gender=target_gender,
            preferred_number=target_number,
        )
        same_gender = bool(target_gender and chosen.genre in (target_gender, ""))

    else:
        chosen = _pick_best_lexique_item(family)

    pron = _to_prononciation(chosen)
    surface_word = _apply_case_like(target_token.token, chosen.ortho)
    freq = _item_freq(chosen)
    return surface_word, lemma, pron, freq, exact_agreement, same_gender


# ===========================================================================
# === Étape 5 : Simulation prosodique dans le vers complet                ===
# ===========================================================================


def _simulate_in_verse(
    verse: Verse,
    list_pos: int,
    candidate_token: Token,
    syllable_mode: SyllableMode,
    original_rhyme_key: str | None,
    is_verse_end: bool,
    tolerant_rhymes: bool,
) -> tuple[int, int, bool | None]:
    """Remplace le token cible dans une copie du vers et recalcule la prosodie.

    Passer le vers complet à ``count_verse_syllables`` est essentiel car un
    synonyme commençant par une voyelle peut élider le *-e* du mot précédent,
    et un *-e* caduc final dépend du mot suivant (ou ne compte pas en fin de
    vers).
    """
    simulated_tokens = list(verse.tokens)
    simulated_tokens[list_pos] = candidate_token
    simulated_verse = Verse(
        index=verse.index,
        text=verse.text,
        tokens=simulated_tokens,
        line_number=verse.line_number,
    )
    syll_info = count_verse_syllables(simulated_verse, mode=syllable_mode)

    # Indice dans la liste des tokens non-ponctuation (pour lire word_syllables).
    word_pos = sum(
        1
        for tok in simulated_tokens[:list_pos]
        if tok.pos != GrammaticalCategory.PUNCT
    )
    word_syll = (
        syll_info.token_syllables[word_pos]
        if word_pos < len(syll_info.token_syllables)
        and syll_info.token_syllables[word_pos] is not None
        else (
            candidate_token.best_prononciation.nb_syll
            if candidate_token.best_prononciation is not None
            else 0
        )
    )

    keeps_rhyme: bool | None = None
    if is_verse_end and original_rhyme_key is not None:
        cand_phon = (
            candidate_token.best_prononciation.phon
            if candidate_token.best_prononciation is not None
            else ""
        )
        cand_sound = extract_rhyme_sound(cand_phon)
        cand_key = (
            normalize_rhyme_sound(cand_sound, tolerant=tolerant_rhymes)
            if cand_sound is not None
            else None
        )
        keeps_rhyme = cand_key == original_rhyme_key

    return syll_info.nb_syll, word_syll, keeps_rhyme


# ===========================================================================
# === Étape 6 : Scoring et tri par pertinence                             ===
# ===========================================================================


def _score_candidate(
    raw_syn: _RawSynonym,
    freq: float,
    exact_agreement: bool,
    same_gender: bool,
    keeps_rhyme: bool | None,
) -> float:
    """Calcule un score de pertinence local (plus élevé = plus pertinent).

    Critères pondérés :
    - accord morphologique exact (priorité forte pour préserver la grammaire) ;
    - proximité dans ``thes_fr.dat`` (meilleur rang + nombre de sens partagés) ;
    - fréquence littéraire ``log(1 + freqlivres)`` (évite les termes obscurs) ;
    - bonus si le nom conserve le genre grammatical d'origine ;
    - bonus si un mot en fin de vers conserve la rime.
    """
    agreement_score = 3.0 if exact_agreement else 0.0
    gender_score = 0.8 if same_gender else 0.0
    rank_score = 2.0 / (1.0 + 0.15 * raw_syn.best_rank)
    sense_score = 0.5 * (raw_syn.sense_hits - 1)
    freq_score = 0.6 * math.log1p(max(0.0, freq))
    rhyme_score = 1.5 if keeps_rhyme is True else 0.0
    return round(
        agreement_score + gender_score + rank_score + sense_score + freq_score
        + rhyme_score,
        4,
    )


# ===========================================================================
# === Étape 7 : API publique du moteur de synonymes                       ===
# ===========================================================================


def find_synonyms(
    verse: Verse,
    token_index: int,
    *,
    target_verse_syllables: int | None = None,
    target_word_syllables: int | None = None,
    syllable_mode: SyllableMode = SyllableMode.METRIC,
    require_same_rhyme: bool = False,
    tolerant_rhymes: bool = True,
    limit: int = 20,
    thesaurus_path: Path = DEFAULT_THESAURUS_PATH,
) -> SynonymSearchResult:
    """Recherche des synonymes accordés et filtrés pour un mot d'un vers.

    Paramètres principaux :
    - ``verse`` : vers enrichi (tokens + prononciations ``Lexique383``).
    - ``token_index`` : attribut ``index`` du ``Token`` à remplacer.
    - ``target_verse_syllables`` : si renseigné, ne garde que les synonymes
      donnant exactement ce nombre de syllabes **pour le vers entier**.
    - ``target_word_syllables`` : filtre optionnel sur les syllabes du seul mot.
    - ``syllable_mode`` : ``SyllableMode.METRIC`` (défaut) ou ``ORAL``.
    - ``require_same_rhyme`` : si ``True`` et mot en fin de vers, ne garde que
      les synonymes qui conservent la rime d'origine.
    - ``tolerant_rhymes`` : applique les tolérances phonétiques (é/è, o/ô, etc.).
    - ``limit`` : nombre maximal de candidats retournés.
    """
    # Étape 2 : localiser le token et mesurer la référence prosodique/rimique.
    list_pos, target_token, is_verse_end = _locate_target(verse, token_index)
    original_syll_info = count_verse_syllables(verse, mode=syllable_mode)

    if target_token.pos == GrammaticalCategory.PUNCT:
        return SynonymSearchResult(
            verse_index=verse.index,
            token_index=target_token.index,
            original_word=target_token.token,
            original_lemma=target_token.lemma,
            pos=target_token.pos,
            original_verse_syllables=original_syll_info.nb_syll,
            target_verse_syllables=target_verse_syllables,
            syllable_mode=syllable_mode,
            is_verse_end=False,
            candidates=[],
        )

    original_rhyme_key: str | None = None
    if is_verse_end and target_token.best_prononciation is not None:
        orig_sound = extract_rhyme_sound(target_token.best_prononciation.phon)
        if orig_sound is not None:
            original_rhyme_key = normalize_rhyme_sound(
                orig_sound, tolerant=tolerant_rhymes
            )

    # Étape 1 & 3 : charger le thésaurus et extraire les synonymes bruts.
    thesaurus = load_thesaurus(thesaurus_path)
    lemma_index = _get_lexique_lemma_index()
    raw_synonyms = _extract_raw_synonyms(target_token, thesaurus)

    # Étapes 4, 5 & 6 : accord, simulation en vers et scoring.
    best_by_word: dict[str, SynonymCandidate] = {}

    for raw_syn in raw_synonyms:
        inflected = _inflect_candidate(raw_syn.word, target_token, lemma_index)
        if inflected is None:
            continue

        word, lemma, pron, freq, exact_agreement, same_gender = inflected
        if word.lower() == target_token.token.lower():
            continue

        cand_token = Token(
            token=word,
            index=target_token.index,
            pos=target_token.pos,
            lemma=lemma,
            feats=dict(target_token.feats),
            prononciations=[pron],
        )

        verse_syll, word_syll, keeps_rhyme = _simulate_in_verse(
            verse=verse,
            list_pos=list_pos,
            candidate_token=cand_token,
            syllable_mode=syllable_mode,
            original_rhyme_key=original_rhyme_key,
            is_verse_end=is_verse_end,
            tolerant_rhymes=tolerant_rhymes,
        )

        # Filtrages demandés par l'utilisateur.
        if (
            target_verse_syllables is not None
            and verse_syll != target_verse_syllables
        ):
            continue
        if (
            target_word_syllables is not None
            and word_syll != target_word_syllables
        ):
            continue
        if require_same_rhyme and is_verse_end and keeps_rhyme is not True:
            continue

        score = _score_candidate(
            raw_syn=raw_syn,
            freq=freq,
            exact_agreement=exact_agreement,
            same_gender=same_gender,
            keeps_rhyme=keeps_rhyme,
        )

        candidate = SynonymCandidate(
            word=word,
            lemma=lemma,
            pos=target_token.pos,
            phon=pron.phon,
            ipa=lexique_to_ipa(pron.phon),
            word_syllables=word_syll,
            verse_syllables=verse_syll,
            delta_syllables=verse_syll - original_syll_info.nb_syll,
            keeps_rhyme=keeps_rhyme,
            exact_agreement=exact_agreement,
            freq=freq,
            score=score,
        )

        dedup_key = word.lower()
        existing = best_by_word.get(dedup_key)
        if existing is None or candidate.score > existing.score:
            best_by_word[dedup_key] = candidate

    ranked = sorted(
        best_by_word.values(),
        key=lambda cand: (-cand.score, -cand.freq, cand.word.lower()),
    )[:limit]

    return SynonymSearchResult(
        verse_index=verse.index,
        token_index=target_token.index,
        original_word=target_token.token,
        original_lemma=target_token.lemma,
        pos=target_token.pos,
        original_verse_syllables=original_syll_info.nb_syll,
        target_verse_syllables=target_verse_syllables,
        syllable_mode=syllable_mode,
        is_verse_end=is_verse_end,
        candidates=ranked,
    )


if __name__ == "__main__":
    from parser import PoemParser

    from phonetic_engine import enrich_poem_phonetics
    from tokenizer import tokenize_poem

    sample_poem = PoemParser.parse("Une sombre forêt où la nuit se repose")
    tokenize_poem(sample_poem)
    enrich_poem_phonetics(sample_poem)
    sample_verse = sample_poem.stanzas[0].verses[0]

    # Remplacer "sombre" (index=2) en visant un vers de 12 syllabes (alexandrin)
    res = find_synonyms(sample_verse, token_index=2, target_verse_syllables=12, limit=8)
    print(
        f"'{res.original_word}' ({res.original_verse_syllables} syll.) "
        f"-> cible {res.target_verse_syllables} syll. :"
    )
    for cand in res.candidates:
        print(
            f"  {cand.word:16} [{cand.ipa}]  "
            f"mot={cand.word_syllables} vers={cand.verse_syllables} "
            f"(Δ={cand.delta_syllables:+d}) score={cand.score:.2f}"
        )
