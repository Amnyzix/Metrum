"""Détection et vérification de la forme poétique (haïku, tanka, sonnet, etc.).

Ce module permet deux usages complémentaires, sans jamais contraindre l'auteur :

1. **Détection automatique** : identifie la forme la plus probable du poème
   (``Haïku``, ``Tanka``, ``Sonnet classique (français/italien)``,
   ``Sonnet libre``, ``Quatrain(s)``, ``Distique(s)``, forme strophique simple
   ou ``Forme libre``) ainsi que son mètre dominant.
2. **Guidage vers un objectif facultatif** : compare le poème à une forme cible
   (et éventuellement un mètre cible) et retourne des diagnostics précis
   (structure des strophes, nombre de syllabes par vers, schéma de rimes,
   conseils d'alternance des genres masculin/féminin).
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass

from models import (
    FormAnalysis,
    FormIssue,
    IssueCategory,
    IssueSeverity,
    Poem,
    RhymeAnalysis,
    RhymeGender,
    StanzaRhymePattern,
    SyllableMode,
    Verse,
    VerseSyllables,
)
from prosody import count_verse_syllables
from rhyme_analyzer import _relabel_local, detect_stanza_pattern

METER_NAMES: dict[int, str] = {
    1: "Monosyllabe",
    2: "Dissyllabe",
    3: "Trisyllabe",
    4: "Tétrasyllabe",
    5: "Pentasyllabe",
    6: "Hexasyllabe",
    7: "Heptasyllabe",
    8: "Octosyllabe",
    9: "Ennéasyllabe",
    10: "Décasyllabe",
    11: "Hendécasyllabe",
    12: "Alexandrin",
}

_STANZA_SINGLE_NAMES: dict[int, tuple[str, str]] = {
    2: ("Distique", "Suite de distiques"),
    3: ("Tercet", "Suite de tercets"),
    4: ("Quatrain", "Suite de quatrains"),
    5: ("Quintil", "Suite de quintils"),
    6: ("Sizain", "Suite de sizains"),
    8: ("Huitain", "Suite de huitains"),
    10: ("Dizain", "Suite de dizains"),
}


@dataclass(frozen=True)
class FormSpec:
    """Description d'une forme poétique supportée par ``metrum``."""

    form_id: str
    label: str
    rules_summary: str
    fixed_syllables: tuple[int, ...] | None = None
    expected_stanzas: tuple[tuple[int, ...], ...] | None = None
    uniform_stanza_size: int | None = None
    check_gender_alternation: bool = False


FORM_SPECS: dict[str, FormSpec] = {
    "libre": FormSpec(
        form_id="libre",
        label="Poème libre",
        rules_summary=(
            "Aucune contrainte imposée ; vous pouvez fixer un mètre seul si souhaité."
        ),
    ),
    "haiku": FormSpec(
        form_id="haiku",
        label="Haïku",
        rules_summary="1 strophe de 3 vers en 5–7–5 syllabes (sans rimes exigées).",
        fixed_syllables=(5, 7, 5),
        expected_stanzas=((3,),),
    ),
    "tanka": FormSpec(
        form_id="tanka",
        label="Tanka",
        rules_summary=(
            "5 vers (1 strophe ou 3 + 2) en 5–7–5–7–7 syllabes (sans rimes exigées)."
        ),
        fixed_syllables=(5, 7, 5, 7, 7),
        expected_stanzas=((5,), (3, 2)),
    ),
    "sonnet": FormSpec(
        form_id="sonnet",
        label="Sonnet classique",
        rules_summary=(
            "4 strophes (4–4–3–3), quatrains ABBA ABBA, "
            "tercets CCD EDE (français) ou CCD EED (italien)."
        ),
        expected_stanzas=((4, 4, 3, 3),),
        check_gender_alternation=True,
    ),
    "sonnet_libre": FormSpec(
        form_id="sonnet_libre",
        label="Sonnet libre",
        rules_summary=(
            "4 strophes (4–4–3–3, 14 vers) rimées sans imposer "
            "ABBA ABBA ni CCD EDE."
        ),
        expected_stanzas=((4, 4, 3, 3),),
    ),
    "quatrains": FormSpec(
        form_id="quatrains",
        label="Quatrains",
        rules_summary=(
            "Strophes de 4 vers à rimes régulières (ABAB, ABBA, AABB ou AAAA)."
        ),
        uniform_stanza_size=4,
        check_gender_alternation=True,
    ),
    "distiques": FormSpec(
        form_id="distiques",
        label="Distiques",
        rules_summary="Strophes de 2 vers rimant ensemble (rimes suivies AA, BB…).",
        uniform_stanza_size=2,
        check_gender_alternation=True,
    ),
}


def format_meter_label(meter: str | int) -> str:
    """Retourne un libellé lisible pour un mètre (ex. ``12 -> Alexandrin (12)``)."""
    if meter == "libre":
        return "Libre"
    if meter == "isometric":
        return "Isométrique"
    if isinstance(meter, int):
        name = METER_NAMES.get(meter)
        return f"{name} ({meter})" if name else f"{meter} syllabes"
    return str(meter)


def _format_syll_list(counts: list[int]) -> str:
    return "–".join(str(c) for c in counts)


def _compute_meter_stats(
    sylls: list[VerseSyllables],
) -> tuple[int | None, str]:
    """Calcule le mètre dominant et son libellé descriptif."""
    known = [s.nb_syll for s in sylls if s.nb_unknown == 0]
    if not known:
        return None, "Indéterminé"

    counts = Counter(known)
    dominant, dom_freq = max(counts.items(), key=lambda pair: (pair[1], -pair[0]))

    if len(sylls) == 3 and all(s.nb_unknown == 0 for s in sylls):
        if known == [5, 7, 5]:
            return None, "5–7–5"
    if len(sylls) == 5 and all(s.nb_unknown == 0 for s in sylls):
        if known == [5, 7, 5, 7, 7]:
            return None, "5–7–5–7–7"

    if len(counts) == 1:
        return dominant, format_meter_label(dominant)

    if len(known) >= 3 and dom_freq / len(known) >= 0.75:
        return dominant, f"Majoritairement {format_meter_label(dominant).lower()}"

    return dominant, f"Polymétrique ({min(known)}–{max(known)} syll.)"


def _classify_sonnet_rhymes(rhymes: RhymeAnalysis) -> str | None:
    """Retourne ``'français'`` ou ``'italien'`` si les rimes sont classiques."""
    if len(rhymes.stanza_schemes) != 4:
        return None
    s1, s2, s3, s4 = rhymes.stanza_schemes
    if any(ch in ("-", "?") for ch in (s1 + s2 + s3 + s4)):
        return None
    if _relabel_local(s1 + s2) != "ABBAABBA":
        return None
    tercet_pattern = _relabel_local(s3 + s4)
    if tercet_pattern == "AABCBC":
        return "français"
    if tercet_pattern == "AABCCB":
        return "italien"
    return None


def detect_form_and_meter(
    poem: Poem,
    rhymes: RhymeAnalysis,
    verse_syllables: list[VerseSyllables],
) -> tuple[str, str, str, int | None]:
    """Détecte automatiquement la forme et le mètre d'un poème.

    Retourne ``(form_id, form_label, meter_label, dominant_syllables)``.
    """
    stanza_structure = [len(s.verses) for s in poem.stanzas]
    total_verses = sum(stanza_structure)
    if total_verses == 0:
        return "libre", "Aucun vers", "—", None

    dominant, meter_label = _compute_meter_stats(verse_syllables)
    all_known = all(s.nb_unknown == 0 for s in verse_syllables)
    syll_seq = [s.nb_syll for s in verse_syllables]

    if stanza_structure == [3] and all_known and syll_seq == [5, 7, 5]:
        return "haiku", "Haïku", meter_label, dominant

    if stanza_structure in ([5], [3, 2]) and all_known and syll_seq == [5, 7, 5, 7, 7]:
        return "tanka", "Tanka", meter_label, dominant

    if stanza_structure == [4, 4, 3, 3]:
        sonnet_kind = _classify_sonnet_rhymes(rhymes)
        if sonnet_kind is not None:
            return (
                "sonnet",
                f"Sonnet classique ({sonnet_kind})",
                meter_label,
                dominant,
            )
        labels = [vr.label for vr in rhymes.verse_rhymes]
        rhymed_count = sum(1 for lab in labels if lab not in ("-", "?"))
        if rhymed_count >= total_verses * 0.75:
            return "sonnet_libre", "Sonnet libre", meter_label, dominant

    if stanza_structure and len(set(stanza_structure)) == 1:
        size = stanza_structure[0]
        if size == 4:
            if len(stanza_structure) == 1:
                return "quatrains", "Quatrain", meter_label, dominant
            return "quatrains", "Suite de quatrains", meter_label, dominant

        if size == 2:
            if len(stanza_structure) == 1:
                scheme = rhymes.stanza_schemes[0] if rhymes.stanza_schemes else ""
                if (
                    len(scheme) == 2
                    and scheme[0] == scheme[1]
                    and scheme[0] not in ("-", "?")
                ):
                    return "distiques", "Distique", meter_label, dominant
                return "libre", "Forme libre (2 vers)", meter_label, dominant
            return "distiques", "Suite de distiques", meter_label, dominant

        names = _STANZA_SINGLE_NAMES.get(size)
        if names is not None:
            label = names[0] if len(stanza_structure) == 1 else names[1]
            return "libre", label, meter_label, dominant

    return "libre", "Forme libre", meter_label, dominant


def _plural_verse(count: int) -> str:
    return "vers" if count == 1 else "vers"


def _plural_stanza(count: int) -> str:
    return "strophe" if count == 1 else "strophes"


def _check_structure(
    poem: Poem,
    spec: FormSpec,
) -> list[FormIssue]:
    """Vérifie le nombre de strophes et le nombre de vers par strophe."""
    issues: list[FormIssue] = []
    actual = [len(s.verses) for s in poem.stanzas]

    if spec.expected_stanzas is not None:
        # Choisit la structure attendue la plus proche (utile pour le tanka 5 vs 3+2).
        expected = min(
            spec.expected_stanzas,
            key=lambda pat: (
                abs(len(actual) - len(pat)),
                sum(
                    abs(actual[i] - pat[i])
                    for i in range(min(len(actual), len(pat)))
                ),
            ),
        )
        if len(actual) < len(expected):
            diff = len(expected) - len(actual)
            issues.append(
                FormIssue(
                    category=IssueCategory.STRUCTURE,
                    severity=IssueSeverity.ERROR,
                    message=(
                        f"{diff} {_plural_stanza(diff)} manquante(s) "
                        f"({len(actual)} au lieu de {len(expected)})."
                    ),
                )
            )
        elif len(actual) > len(expected):
            diff = len(actual) - len(expected)
            extra_stanza = poem.stanzas[len(expected)]
            first_line = (
                extra_stanza.verses[0].line_number if extra_stanza.verses else None
            )
            issues.append(
                FormIssue(
                    category=IssueCategory.STRUCTURE,
                    severity=IssueSeverity.ERROR,
                    message=(
                        f"{diff} {_plural_stanza(diff)} en trop "
                        f"({len(actual)} au lieu de {len(expected)})."
                    ),
                    stanza_index=extra_stanza.index,
                    line_number=first_line,
                )
            )

        for idx in range(min(len(actual), len(expected))):
            stanza = poem.stanzas[idx]
            exp_len = expected[idx]
            act_len = actual[idx]
            if act_len > exp_len:
                diff = act_len - exp_len
                first_extra = stanza.verses[exp_len]
                issues.append(
                    FormIssue(
                        category=IssueCategory.STRUCTURE,
                        severity=IssueSeverity.ERROR,
                        message=(
                            f"Strophe {stanza.index} : {diff} {_plural_verse(diff)} "
                            f"en trop ({act_len} au lieu de {exp_len})."
                        ),
                        stanza_index=stanza.index,
                        verse_index=first_extra.index,
                        line_number=first_extra.line_number,
                    )
                )
            elif act_len < exp_len:
                diff = exp_len - act_len
                last_verse = stanza.verses[-1] if stanza.verses else None
                issues.append(
                    FormIssue(
                        category=IssueCategory.STRUCTURE,
                        severity=IssueSeverity.ERROR,
                        message=(
                            f"Strophe {stanza.index} : {diff} {_plural_verse(diff)} "
                            f"manquant(s) ({act_len} au lieu de {exp_len})."
                        ),
                        stanza_index=stanza.index,
                        verse_index=last_verse.index if last_verse else None,
                        line_number=last_verse.line_number if last_verse else None,
                    )
                )

    elif spec.uniform_stanza_size is not None:
        exp_len = spec.uniform_stanza_size
        for stanza in poem.stanzas:
            act_len = len(stanza.verses)
            if act_len == exp_len:
                continue
            if act_len > exp_len:
                diff = act_len - exp_len
                first_extra = stanza.verses[exp_len]
                issues.append(
                    FormIssue(
                        category=IssueCategory.STRUCTURE,
                        severity=IssueSeverity.ERROR,
                        message=(
                            f"Strophe {stanza.index} : {diff} {_plural_verse(diff)} "
                            f"en trop ({act_len} au lieu de {exp_len})."
                        ),
                        stanza_index=stanza.index,
                        verse_index=first_extra.index,
                        line_number=first_extra.line_number,
                    )
                )
            else:
                diff = exp_len - act_len
                last_verse = stanza.verses[-1] if stanza.verses else None
                issues.append(
                    FormIssue(
                        category=IssueCategory.STRUCTURE,
                        severity=IssueSeverity.ERROR,
                        message=(
                            f"Strophe {stanza.index} : {diff} {_plural_verse(diff)} "
                            f"manquant(s) ({act_len} au lieu de {exp_len})."
                        ),
                        stanza_index=stanza.index,
                        verse_index=last_verse.index if last_verse else None,
                        line_number=last_verse.line_number if last_verse else None,
                    )
                )

    return issues


def _check_meter(
    verses: list[tuple[int, Verse]],
    verse_syllables: list[VerseSyllables],
    spec: FormSpec,
    target_meter: str | int,
    dominant_syllables: int | None,
) -> tuple[list[FormIssue], dict[int, int]]:
    """Vérifie le nombre de syllabes de chaque vers selon la forme/mètre."""
    issues: list[FormIssue] = []
    expected_by_line: dict[int, int] = {}

    for pos, ((stanza_idx, verse), syll) in enumerate(zip(verses, verse_syllables)):
        expected: int | None = None
        if spec.fixed_syllables is not None:
            if pos < len(spec.fixed_syllables):
                expected = spec.fixed_syllables[pos]
        elif isinstance(target_meter, int):
            expected = target_meter
        elif target_meter == "isometric" and dominant_syllables is not None:
            expected = dominant_syllables

        if expected is None:
            continue
        if verse.line_number is not None:
            expected_by_line[verse.line_number] = expected

        if syll.nb_unknown > 0:
            issues.append(
                FormIssue(
                    category=IssueCategory.METER,
                    severity=IssueSeverity.WARNING,
                    message=(
                        f"Vers {verse.index} : {syll.nb_syll}+ syllabes "
                        f"({syll.nb_unknown} mot(s) inconnu(s), {expected} attendues)."
                    ),
                    stanza_index=stanza_idx,
                    verse_index=verse.index,
                    line_number=verse.line_number,
                )
            )
        elif syll.nb_syll != expected:
            delta = syll.nb_syll - expected
            issues.append(
                FormIssue(
                    category=IssueCategory.METER,
                    severity=IssueSeverity.ERROR,
                    message=(
                        f"Vers {verse.index} : {syll.nb_syll} syllabes "
                        f"au lieu de {expected} ({delta:+d})."
                    ),
                    stanza_index=stanza_idx,
                    verse_index=verse.index,
                    line_number=verse.line_number,
                )
            )

    return issues, expected_by_line


def _check_rhymes(
    poem: Poem,
    rhymes: RhymeAnalysis,
    spec: FormSpec,
) -> list[FormIssue]:
    """Vérifie le schéma de rimes propre à la forme choisie."""
    issues: list[FormIssue] = []
    if spec.form_id in ("libre", "haiku", "tanka"):
        return issues

    vr_by_verse = {vr.verse_index: vr for vr in rhymes.verse_rhymes}

    if spec.form_id == "sonnet_libre":
        for stanza in poem.stanzas:
            for verse in stanza.verses:
                vr = vr_by_verse.get(verse.index)
                if vr is not None and vr.label == "-":
                    issues.append(
                        FormIssue(
                            category=IssueCategory.RHYME,
                            severity=IssueSeverity.ERROR,
                            message=(
                                f"Vers {verse.index} (strophe {stanza.index}) : "
                                "rime orpheline."
                            ),
                            stanza_index=stanza.index,
                            verse_index=verse.index,
                            line_number=verse.line_number,
                        )
                    )
        return issues

    if spec.form_id == "sonnet":
        for stanza in poem.stanzas:
            for verse in stanza.verses:
                vr = vr_by_verse.get(verse.index)
                if vr is not None and vr.label == "-":
                    issues.append(
                        FormIssue(
                            category=IssueCategory.RHYME,
                            severity=IssueSeverity.ERROR,
                            message=(
                                f"Vers {verse.index} (strophe {stanza.index}) : "
                                "rime orpheline."
                            ),
                            stanza_index=stanza.index,
                            verse_index=verse.index,
                            line_number=verse.line_number,
                        )
                    )

        schemes = rhymes.stanza_schemes
        if len(poem.stanzas) >= 1 and len(poem.stanzas[0].verses) == 4:
            s1 = schemes[0]
            if "?" not in s1 and "-" not in s1 and _relabel_local(s1) != "ABBA":
                issues.append(
                    FormIssue(
                        category=IssueCategory.RHYME,
                        severity=IssueSeverity.ERROR,
                        message=(
                            f"Strophe 1 : schéma {s1} au lieu de rimes "
                            "embrassées (ABBA)."
                        ),
                        stanza_index=poem.stanzas[0].index,
                        line_number=poem.stanzas[0].verses[0].line_number,
                    )
                )

        if len(poem.stanzas) >= 2 and len(poem.stanzas[1].verses) == 4:
            s1, s2 = schemes[0], schemes[1]
            if "?" not in s2 and "-" not in s2:
                if _relabel_local(s2) != "ABBA":
                    issues.append(
                        FormIssue(
                            category=IssueCategory.RHYME,
                            severity=IssueSeverity.ERROR,
                            message=(
                                f"Strophe 2 : schéma {s2} au lieu de rimes "
                                "embrassées (ABBA)."
                            ),
                            stanza_index=poem.stanzas[1].index,
                            line_number=poem.stanzas[1].verses[0].line_number,
                        )
                    )
                elif (
                    len(s1) == 4
                    and "?" not in s1
                    and "-" not in s1
                    and _relabel_local(s1) == "ABBA"
                    and s2 != s1
                ):
                    issues.append(
                        FormIssue(
                            category=IssueCategory.RHYME,
                            severity=IssueSeverity.ERROR,
                            message=(
                                "Strophe 2 : le second quatrain doit reprendre "
                                f"les deux mêmes rimes que le premier ({s1}, "
                                f"actuellement {s2})."
                            ),
                            stanza_index=poem.stanzas[1].index,
                            line_number=poem.stanzas[1].verses[0].line_number,
                        )
                    )

        if (
            len(poem.stanzas) >= 4
            and len(poem.stanzas[2].verses) == 3
            and len(poem.stanzas[3].verses) == 3
        ):
            s3, s4 = schemes[2], schemes[3]
            tercet_scheme = s3 + s4
            if "?" not in tercet_scheme and "-" not in tercet_scheme:
                canon = _relabel_local(tercet_scheme)
                if canon not in ("AABCBC", "AABCCB"):
                    issues.append(
                        FormIssue(
                            category=IssueCategory.RHYME,
                            severity=IssueSeverity.ERROR,
                            message=(
                                f"Tercets : schéma {s3} {s4} non classique "
                                "(attendu : CCD EDE français ou CCD EED italien)."
                            ),
                            stanza_index=poem.stanzas[2].index,
                            line_number=poem.stanzas[2].verses[0].line_number,
                        )
                    )

            quatrain_labels = set("".join(schemes[:2])) - {"-", "?"}
            tercet_labels = set(tercet_scheme) - {"-", "?"}
            reused = sorted(quatrain_labels & tercet_labels)
            if reused:
                labels_str = ", ".join(reused)
                issues.append(
                    FormIssue(
                        category=IssueCategory.RHYME,
                        severity=IssueSeverity.WARNING,
                        message=(
                            f"Tercets : réutilisation de rime(s) des quatrains "
                            f"({labels_str})."
                        ),
                        stanza_index=poem.stanzas[2].index,
                        line_number=poem.stanzas[2].verses[0].line_number,
                    )
                )
        return issues

    if spec.form_id == "quatrains":
        for stanza, scheme in zip(poem.stanzas, rhymes.stanza_schemes):
            if len(stanza.verses) != 4:
                continue
            if "?" in scheme:
                continue
            if detect_stanza_pattern(scheme) == StanzaRhymePattern.OTHER:
                issues.append(
                    FormIssue(
                        category=IssueCategory.RHYME,
                        severity=IssueSeverity.ERROR,
                        message=(
                            f"Strophe {stanza.index} : schéma {scheme} irrégulier "
                            "(attendu : ABAB, ABBA, AABB ou AAAA)."
                        ),
                        stanza_index=stanza.index,
                        line_number=stanza.verses[0].line_number,
                    )
                )
        return issues

    if spec.form_id == "distiques":
        for stanza, scheme in zip(poem.stanzas, rhymes.stanza_schemes):
            if len(stanza.verses) != 2:
                continue
            if "?" in scheme:
                continue
            if scheme[0] != scheme[1] or scheme[0] in ("-", "?"):
                issues.append(
                    FormIssue(
                        category=IssueCategory.RHYME,
                        severity=IssueSeverity.ERROR,
                        message=(
                            f"Strophe {stanza.index} : les deux vers ne riment pas "
                            f"ensemble ({scheme})."
                        ),
                        stanza_index=stanza.index,
                        line_number=stanza.verses[0].line_number,
                    )
                )
        return issues

    return issues


def _check_gender_alternation(
    rhymes: RhymeAnalysis,
    spec: FormSpec,
) -> list[FormIssue]:
    """Signale (en conseil facultatif) les ruptures d'alternance F/M."""
    if not spec.check_gender_alternation:
        return []

    issues: list[FormIssue] = []
    group_by_label = {g.label: g for g in rhymes.groups}

    for group in rhymes.groups:
        if (
            RhymeGender.MASCULINE in group.genders
            and RhymeGender.FEMININE in group.genders
        ):
            issues.append(
                FormIssue(
                    category=IssueCategory.GENDER,
                    severity=IssueSeverity.WARNING,
                    message=(
                        f"Rime {group.label} : mélange de genres "
                        "(masculin et féminin)."
                    ),
                )
            )

    prev_label: str | None = None
    prev_gender: RhymeGender | None = None
    reported_pairs: set[frozenset[str]] = set()

    for vr in rhymes.verse_rhymes:
        if vr.label in ("-", "?"):
            continue
        group = group_by_label.get(vr.label)
        if group is None or len(group.genders) != 1:
            prev_label = vr.label
            prev_gender = None
            continue

        curr_gender = next(iter(group.genders))
        if (
            prev_label is not None
            and prev_label != vr.label
            and prev_gender is not None
            and curr_gender == prev_gender
        ):
            pair = frozenset((prev_label, vr.label))
            if pair not in reported_pairs:
                reported_pairs.add(pair)
                gender_word = (
                    "féminines"
                    if curr_gender == RhymeGender.FEMININE
                    else "masculines"
                )
                issues.append(
                    FormIssue(
                        category=IssueCategory.GENDER,
                        severity=IssueSeverity.WARNING,
                        message=(
                            f"Alternance des genres : les rimes {prev_label} et "
                            f"{vr.label} sont toutes deux {gender_word}."
                        ),
                    )
                )

        prev_label = vr.label
        prev_gender = curr_gender

    return issues


def analyze_form(
    poem: Poem,
    rhymes: RhymeAnalysis,
    verse_syllables: list[VerseSyllables] | None = None,
    *,
    target_form: str = "libre",
    target_meter: str | int = "libre",
) -> FormAnalysis:
    """Analyse la forme détectée d'un poème et les écarts face à un objectif."""
    spec = FORM_SPECS.get(target_form, FORM_SPECS["libre"])
    verses_with_stanza = [
        (stanza.index, verse)
        for stanza in poem.stanzas
        for verse in stanza.verses
    ]
    if verse_syllables is None:
        verse_syllables = [
            count_verse_syllables(verse, mode=SyllableMode.METRIC)
            for _, verse in verses_with_stanza
        ]

    stanza_structure = [len(s.verses) for s in poem.stanzas]
    total_verses = len(verses_with_stanza)

    detected_id, detected_label, detected_meter_label, dominant = (
        detect_form_and_meter(poem, rhymes, verse_syllables)
    )

    effective_meter: str | int = (
        _format_syll_list(list(spec.fixed_syllables))
        if spec.fixed_syllables is not None
        else target_meter
    )
    effective_meter_label = (
        f"Fixe ({effective_meter})"
        if spec.fixed_syllables is not None
        else format_meter_label(target_meter)
    )
    is_active_target = spec.form_id != "libre" or target_meter != "libre"

    if total_verses == 0:
        return FormAnalysis(
            detected_form_id=detected_id,
            detected_form_label=detected_label,
            detected_meter_label=detected_meter_label,
            dominant_syllables=dominant,
            stanza_structure=stanza_structure,
            total_verses=0,
            target_form=spec.form_id,
            target_form_label=spec.label,
            target_meter=effective_meter,
            target_meter_label=effective_meter_label,
            target_rules_summary=spec.rules_summary,
            is_active_target=is_active_target,
            is_valid=False,
            issues=[],
            expected_syllables_by_line={},
        )

    issues: list[FormIssue] = []
    expected_by_line: dict[int, int] = {}

    if is_active_target:
        issues.extend(_check_structure(poem, spec))
        meter_issues, expected_by_line = _check_meter(
            verses_with_stanza,
            verse_syllables,
            spec,
            target_meter,
            dominant,
        )
        issues.extend(meter_issues)
        issues.extend(_check_rhymes(poem, rhymes, spec))
        issues.extend(_check_gender_alternation(rhymes, spec))

    is_valid = total_verses > 0 and all(
        issue.severity != IssueSeverity.ERROR for issue in issues
    )

    return FormAnalysis(
        detected_form_id=detected_id,
        detected_form_label=detected_label,
        detected_meter_label=detected_meter_label,
        dominant_syllables=dominant,
        stanza_structure=stanza_structure,
        total_verses=total_verses,
        target_form=spec.form_id,
        target_form_label=spec.label,
        target_meter=effective_meter,
        target_meter_label=effective_meter_label,
        target_rules_summary=spec.rules_summary,
        is_active_target=is_active_target,
        is_valid=is_valid,
        issues=issues,
        expected_syllables_by_line=expected_by_line,
    )
