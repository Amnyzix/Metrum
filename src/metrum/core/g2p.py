"""Moteur de secours graphème → phonème (G2P) pour le français.

Estime la prononciation (en notation interne ``Lexique383``) des mots absents
du dictionnaire (noms propres, archaïsmes, néologismes, mots composés) afin
d'éviter les trous de comptage syllabique et de détection de rimes.
"""

from __future__ import annotations

import re

from metrum.core.models import GrammaticalCategory, Prononciation

_FRENCH_WORD_RE = re.compile(r"^[a-zàâäéèêëîïôöùûüçœæ'\-]+$")
_ORTHO_VOWELS = frozenset("aeiouyàâäéèêëîïôöùûüœæ")
_FRONT_VOWELS = frozenset("eiyéèêëîï")
_BACK_VOWELS = frozenset("aouàâôùû")
_PLAIN_VOWELS = frozenset("aeiouy")

_LEXIQUE_VOWELS = frozenset("aeEiouOy29@§51°")
_LEXIQUE_SEMIVOWELS = frozenset("jw8")
_LIQUIDS = frozenset("lR")
_CLUSTERS_OBSTRUENT = frozenset("pbtdkgfv")
_GEMINATE_CONSONANTS = frozenset("bcdfgklmnpqrstvz")
_FINAL_SILENT_CONSONANTS = frozenset("dstpxz")
_FINAL_SILENT_BEFORE_S = frozenset("dtp")

_ORTHO_ONSET_PAIRS = frozenset(
    {
        "pl",
        "bl",
        "tr",
        "dr",
        "cr",
        "gr",
        "pr",
        "br",
        "fr",
        "vr",
        "cl",
        "gl",
        "fl",
        "ch",
        "ph",
        "gn",
        "th",
        "rh",
        "qu",
        "gu",
    }
)


def _is_ortho_vowel(ch: str) -> bool:
    return ch in _ORTHO_VOWELS


def _has_ortho_vowel(text: str) -> bool:
    return any(ch in _ORTHO_VOWELS for ch in text)


def _has_phon_vowel(chunks: list[str]) -> bool:
    return any(ch in _LEXIQUE_VOWELS for chunk in chunks for ch in chunk)


def _is_consonant_liquid_before(text: str, pos: int) -> bool:
    """Indique si ``text[:pos]`` se termine par un groupe consonne + liquide."""
    if pos < 2:
        return False
    prev2 = text[pos - 2 : pos]
    return prev2[1] in "lr" and prev2[0] in "pbtdkgfvcs" and prev2 not in ("ll", "rr")


def _is_closed_e_context(word: str, i: int) -> bool:
    """Vrai si le ``e`` en position ``i`` est en syllabe fermée (→ ``E``)."""
    n = len(word)
    j = i + 1
    if j >= n:
        return False

    # Digramme consonantique unique ne fermant pas la syllabe s'il précède voyelle.
    next2 = word[j : j + 2]
    if next2 in ("ch", "ph", "gn", "th", "rh", "qu", "gu"):
        after = j + 2
        if after < n and _is_ortho_vowel(word[after]):
            return False
        return True

    # Consonne simple en fin de mot (r, l, f, c, etc.).
    if j == n - 1:
        return word[j] not in _FINAL_SILENT_CONSONANTS

    # Consonne + finale muette (e/es) ou consonne + consonne.
    c1 = word[j]
    c2 = word[j + 1]
    if _is_ortho_vowel(c1):
        return False
    if _is_ortho_vowel(c2):
        # Une seule consonne avant voyelle -> syllabe ouverte -> schwa.
        return False

    # Deux consonnes : sauf groupe occlusive/fricative + liquide avant voyelle.
    pair = c1 + c2
    if pair in _ORTHO_ONSET_PAIRS and j + 2 < n and _is_ortho_vowel(word[j + 2]):
        return False
    return True


def _is_open_o_context(word: str, i: int) -> bool:
    """Vrai si le ``o`` en position ``i`` se prononce fermé (``o``) plutôt que ``O``."""
    n = len(word)
    j = i + 1
    if j >= n:
        return True
    if word[j] == "s" and j + 1 < n and _is_ortho_vowel(word[j + 1]):
        # -ose, -oser, -osie…
        return True
    if j == n - 1 and word[j] in _FINAL_SILENT_CONSONANTS:
        # mot, dos, gros, pot…
        return True
    if j == n - 2 and word[j] in _FINAL_SILENT_BEFORE_S and word[j + 1] == "s":
        return True
    # Syllabe ouverte médiane (Ophélie, poète, Apollinaire) vs fermée (mort, Zorglub).
    if word[j : j + 2] in ("ch", "ph", "gn", "th", "rh", "qu", "gu"):
        after = j + 2
        if after < n and _is_ortho_vowel(word[after]):
            return True
    if (
        word[j] in _GEMINATE_CONSONANTS
        and j + 1 < n
        and word[j + 1] == word[j]
        and j + 2 < n
        and _is_ortho_vowel(word[j + 2])
    ):
        if j + 2 < n - 1 or word[j + 2] != "e":
            return True
    if not _is_ortho_vowel(word[j]) and j + 1 < n and _is_ortho_vowel(word[j + 1]):
        # Exceptions courantes où o est fermé uniquement devant s/z/t(e) final.
        if word[j] == "s" or word[j] == "z":
            return True
        if word[j] in ("m", "n", "l", "r", "b", "d", "g", "p", "v", "c", "f"):
            # En syllabe atone initiale/médiane ouverte, ``o`` reste proche de ``o``.
            if j + 1 < n - 1 or word[j + 1] not in ("e",):
                return True
    return False


def _is_close_eu_context(word: str, end_pos: int) -> bool:
    """Vrai si ``eu``/``œu`` finissant à ``end_pos`` (exclu) se prononce ``2``."""
    n = len(word)
    if end_pos >= n:
        return True
    ch = word[end_pos]
    if ch in ("s", "z") and end_pos + 1 < n and _is_ortho_vowel(word[end_pos + 1]):
        return True
    if ch == "x" and end_pos + 1 < n and word[end_pos + 1] in ("e", "i"):
        return True
    if end_pos == n - 1 and ch in ("x", "s", "t", "d"):
        return True
    if (
        end_pos == n - 2
        and ch in ("t", "d")
        and word[end_pos + 1] == "s"
    ):
        return True
    return False


def _is_silent_final_consonant(word: str, i: int, has_vowel: bool) -> bool:
    if not has_vowel:
        return False
    n = len(word)
    ch = word[i]
    if i == n - 1 and ch in _FINAL_SILENT_CONSONANTS:
        return True
    if i == n - 2 and ch in _FINAL_SILENT_BEFORE_S and word[i + 1] == "s":
        return True
    return False


def _transcribe_simple(word: str, *, pos: GrammaticalCategory | None = None) -> str:
    """Transcrit un mot simple (sans trait d'union) en notation ``Lexique383``."""
    n = len(word)
    out: list[str] = []
    i = 0

    while i < n:
        rem = word[i:]
        ch = word[i]
        has_vowel = _has_phon_vowel(out)
        prev_ch = word[i - 1] if i > 0 else ""

        if ch == "'":
            i += 1
            continue

        # --- 1. Terminaisons verbales & suffixes prioritaires ---
        if rem == "aient" and has_vowel:
            out.append("E")
            break
        if rem == "ent" and pos == GrammaticalCategory.VERB and has_vowel:
            # Terminaison verbale muette ; prosody.py gère le e caduc métrique.
            break
        if rem == "eaux":
            out.append("o")
            break
        if rem.startswith("eau"):
            out.append("o")
            i += 3
            continue
        if rem == "tions" and has_vowel and prev_ch != "s":
            out.append("sj§")
            break
        if rem == "tion" and has_vowel and prev_ch != "s":
            out.append("sj§")
            break

        # Groupes palataux : ouill, euill, œill, ueill, eill, aill
        if rem.startswith("ouill"):
            out.append("uj")
            i += 5
            continue
        if rem.startswith(("euill", "ueill")):
            out.append("9j")
            i += 5
            continue
        if rem.startswith("œill"):
            out.append("9j")
            i += 4
            continue
        if rem.startswith("eill"):
            out.append("Ej")
            i += 4
            continue
        if rem.startswith("aill"):
            out.append("aj")
            i += 4
            continue

        # Terminaisons -ail(s), -eil(s), -euil(s), -œil(s), -ueil(s), -ouil(s)
        if rem in ("ouil", "ouils"):
            out.append("uj")
            break
        if rem in ("euil", "euils", "ueil", "ueils", "œil", "œils"):
            out.append("9j")
            break
        if rem in ("eil", "eils"):
            out.append("Ej")
            break
        if rem in ("ail", "ails"):
            out.append("aj")
            break

        # -ille(s) après consonne en fin de mot (hors mots déjà traités)
        if rem in ("ille", "illes") and i > 0 and not _is_ortho_vowel(prev_ch):
            out.append("ij")
            break

        # -ier(s), -er(s), -ez, -et(s) en fin de mot
        if rem in ("ier", "iers") and has_vowel:
            out.append("je")
            break
        if (
            rem in ("er", "ers")
            and has_vowel
            and pos != GrammaticalCategory.PROPN
        ):
            out.append("e")
            break
        if rem == "ez" and has_vowel:
            out.append("e")
            break
        if rem in ("et", "ets") and has_vowel:
            out.append("E")
            break

        # --- 2. Digrammes / trigrammes consonantiques ---
        if rem.startswith("tch"):
            out.append("tS")
            i += 3
            continue
        if rem.startswith("sch"):
            out.append("S")
            i += 3
            continue
        if rem.startswith("ch"):
            nxt = word[i + 2] if i + 2 < n else ""
            out.append("k" if nxt in ("r", "l", "n") else "S")
            i += 2
            continue
        if rem.startswith("ph"):
            out.append("f")
            i += 2
            continue
        if rem.startswith("gn"):
            out.append("N")
            i += 2
            continue
        if rem.startswith("qu"):
            out.append("k")
            i += 2
            continue
        if rem.startswith("gu") and i + 2 < n and word[i + 2] in _FRONT_VOWELS:
            out.append("g")
            i += 2
            continue
        if rem.startswith("ge") and i + 2 < n and word[i + 2] in _BACK_VOWELS:
            out.append("Z")
            i += 2
            continue
        if rem.startswith("th"):
            out.append("t")
            i += 2
            continue
        if rem.startswith("rh"):
            out.append("R")
            i += 2
            continue
        if rem == "ng" and has_vowel:
            out.append("G")
            break
        if rem.startswith("sc") and i + 2 < n and word[i + 2] in _FRONT_VOWELS:
            out.append("s")
            i += 2
            continue
        if rem.startswith("cc") and i + 2 < n and word[i + 2] in _FRONT_VOWELS:
            out.append("ks")
            i += 2
            continue

        # Consonnes géminées -> consonne simple
        if (
            ch in _GEMINATE_CONSONANTS
            and i + 1 < n
            and word[i + 1] == ch
        ):
            i += 1
            continue

        # --- 3. Voyelles composées ---
        if rem.startswith("au"):
            out.append("o")
            i += 2
            continue
        if rem.startswith("ouin"):
            after = word[i + 4] if i + 4 < n else ""
            if not after or (not _is_ortho_vowel(after) and after != "n"):
                out.append("w5")
                i += 4
                continue
        if rem.startswith("oin"):
            after = word[i + 3] if i + 3 < n else ""
            if not after or (not _is_ortho_vowel(after) and after != "n"):
                out.append("w5")
                i += 3
                continue
        if rem.startswith("ien"):
            after = word[i + 3] if i + 3 < n else ""
            if not after or (not _is_ortho_vowel(after) and after != "n"):
                out.append("j5")
                i += 3
                continue
        if rem.startswith(("ain", "aim", "ein", "eim")):
            after = word[i + 3] if i + 3 < n else ""
            if not after or (not _is_ortho_vowel(after) and after not in ("n", "m")):
                out.append("5")
                i += 3
                continue
        if rem.startswith("oeu"):
            out.append("2" if _is_close_eu_context(word, i + 3) else "9")
            i += 3
            continue
        if rem.startswith("œu"):
            out.append("2" if _is_close_eu_context(word, i + 2) else "9")
            i += 2
            continue
        if rem.startswith(("eu", "eû")):
            out.append("2" if _is_close_eu_context(word, i + 2) else "9")
            i += 2
            continue
        if rem.startswith(("ou", "où", "oû")):
            # "oui" -> wi
            if rem.startswith("oui") and (i + 3 == n or word[i + 3] in "es"):
                out.append("wi")
                i += 3
                continue
            out.append("u")
            i += 2
            continue
        if rem.startswith("oy") and i + 2 < n and _is_ortho_vowel(word[i + 2]):
            out.append("waj")
            i += 2
            continue
        if rem.startswith(("oi", "oî")):
            out.append("wa")
            i += 2
            continue
        if rem.startswith(("ui", "uî")):
            out.append("8i")
            i += 2
            continue
        if (
            rem.startswith(("ay", "ey"))
            and i + 2 < n
            and _is_ortho_vowel(word[i + 2])
        ):
            out.append("Ej")
            i += 2
            continue
        if rem.startswith(("ai", "aî", "ei", "eî")):
            out.append("E")
            i += 2
            continue
        if ch in ("œ", "æ"):
            out.append("e")
            i += 1
            continue

        # --- 4. Voyelles nasales ---
        if i + 1 < n and word[i + 1] in ("n", "m"):
            nasal_pair = word[i : i + 2]
            after = word[i + 2] if i + 2 < n else ""
            if not after or (
                not _is_ortho_vowel(after)
                and after != word[i + 1]
                and not (nasal_pair[1] == "m" and after == "n")
            ):
                if nasal_pair in ("an", "am", "en", "em"):
                    out.append("@")
                    i += 2
                    continue
                if nasal_pair in ("on", "om"):
                    out.append("§")
                    i += 2
                    continue
                if nasal_pair in ("in", "im", "yn", "ym"):
                    out.append("5")
                    i += 2
                    continue
                if nasal_pair in ("un", "um"):
                    if nasal_pair == "um" and not after and has_vowel:
                        out.append("Om")
                    else:
                        out.append("1")
                    i += 2
                    continue

        # --- 5. Voyelles simples ---
        if ch in ("a", "à", "â"):
            out.append("a")
            i += 1
            continue
        if ch == "é":
            out.append("e")
            i += 1
            continue
        if ch in ("è", "ê", "ë"):
            out.append("E")
            i += 1
            continue
        if ch in ("u", "û", "ü"):
            out.append("y")
            i += 1
            continue
        if ch == "e":
            if rem == "e":
                if has_vowel:
                    break
                out.append("°")
                break
            if rem == "es":
                if has_vowel:
                    break
                out.append("e")
                break
            out.append("E" if _is_closed_e_context(word, i) else "°")
            i += 1
            continue
        if ch in ("i", "î", "ï"):
            if (
                ch == "i"
                and i + 1 < n
                and _is_ortho_vowel(word[i + 1])
                and word[i + 1 :] not in ("e", "es")
            ):
                if _is_consonant_liquid_before(word, i):
                    out.append("ij")
                else:
                    out.append("j")
            else:
                out.append("i")
            i += 1
            continue
        if ch == "ô":
            out.append("o")
            i += 1
            continue
        if ch == "o":
            out.append("o" if _is_open_o_context(word, i) else "O")
            i += 1
            continue
        if ch == "y":
            nxt = word[i + 1] if i + 1 < n else ""
            if nxt in _ORTHO_VOWELS and (i == 0 or prev_ch in _ORTHO_VOWELS):
                out.append("j")
            else:
                out.append("i")
            i += 1
            continue

        # --- 6. Consonnes simples & finales muettes ---
        if _is_silent_final_consonant(word, i, has_vowel):
            i += 1
            continue
        if ch == "c":
            nxt = word[i + 1] if i + 1 < n else ""
            out.append("s" if nxt in _FRONT_VOWELS else "k")
            i += 1
            continue
        if ch == "ç":
            out.append("s")
            i += 1
            continue
        if ch == "g":
            nxt = word[i + 1] if i + 1 < n else ""
            out.append("Z" if nxt in _FRONT_VOWELS else "g")
            i += 1
            continue
        if ch == "h":
            i += 1
            continue
        if ch == "j":
            out.append("Z")
            i += 1
            continue
        if ch == "q":
            out.append("k")
            i += 1
            continue
        if ch == "r":
            out.append("R")
            i += 1
            continue
        if ch == "s":
            nxt = word[i + 1] if i + 1 < n else ""
            if prev_ch in _ORTHO_VOWELS and nxt in _ORTHO_VOWELS:
                out.append("z")
            else:
                out.append("s")
            i += 1
            continue
        if ch == "t":
            if (
                i > 0
                and prev_ch not in ("s", "x")
                and i + 2 < n
                and word[i + 1] == "i"
                and word[i + 2] in _ORTHO_VOWELS
                and word[i + 1 :] not in ("ie", "ies")
            ):
                out.append("s")
            else:
                out.append("t")
            i += 1
            continue
        if ch == "x":
            if (
                i > 0
                and prev_ch == "e"
                and i + 1 < n
                and (word[i + 1] in _ORTHO_VOWELS or word[i + 1] == "h")
            ):
                out.append("gz")
            else:
                out.append("ks")
            i += 1
            continue
        if ch in "bdfklmnpvwz":
            out.append(ch)
            i += 1
            continue

        i += 1

    return "".join(out)


def syllabify_phon(phon: str) -> tuple[str, int]:
    """Découpe une transcription ``Lexique383`` en syllabes phonétiques."""
    vowel_positions = [idx for idx, ch in enumerate(phon) if ch in _LEXIQUE_VOWELS]
    nb_syll = len(vowel_positions)
    if nb_syll == 0:
        return phon, 0
    if nb_syll == 1:
        return phon, 1

    splits: list[int] = []
    for v_idx in range(nb_syll - 1):
        left_v = vowel_positions[v_idx]
        right_v = vowel_positions[v_idx + 1]
        between = phon[left_v + 1 : right_v]
        if not between:
            splits.append(right_v)
            continue

        # Garde les semi-voyelles dans l'attaque de la syllabe suivante.
        onset_start = len(between)
        if onset_start > 0 and between[onset_start - 1] in _LEXIQUE_SEMIVOWELS:
            onset_start -= 1

        if onset_start >= 2:
            c1, c2 = between[onset_start - 2], between[onset_start - 1]
            if c1 in _CLUSTERS_OBSTRUENT and c2 in _LIQUIDS:
                onset_start -= 2
            elif between[len(between) - 1] in _LEXIQUE_SEMIVOWELS:
                # ex. p-R-j -> garde la consonne avant semi-voyelle
                onset_start -= 1
            else:
                onset_start -= 1
        elif onset_start == 1:
            onset_start = 0

        # Si toute la séquence est une unique semi-voyelle, elle attaque la suivante.
        splits.append(left_v + 1 + onset_start)

    parts: list[str] = []
    prev = 0
    for split in splits:
        parts.append(phon[prev:split])
        prev = split
    parts.append(phon[prev:])
    return "-".join(parts), nb_syll


def estimate_prononciation(
    word: str,
    *,
    pos: GrammaticalCategory | None = None,
) -> Prononciation | None:
    """Estime la prononciation française d'un mot absent de ``Lexique383``."""
    cleaned = word.strip().lower().replace("’", "'")
    if not cleaned or not _FRENCH_WORD_RE.match(cleaned):
        return None
    if not _has_ortho_vowel(cleaned):
        return None

    if "-" in cleaned:
        segments = [seg for seg in cleaned.split("-") if seg]
        if not segments:
            return None
        phons: list[str] = []
        sylls: list[str] = []
        total_syll = 0
        for seg in segments:
            seg_pron = estimate_prononciation(seg, pos=pos)
            if seg_pron is None:
                return None
            phons.append(seg_pron.phon)
            sylls.append(seg_pron.syll)
            total_syll += seg_pron.nb_syll
        if total_syll == 0:
            return None
        return Prononciation(
            ortho=cleaned,
            phon="".join(phons),
            syll="-".join(sylls),
            nb_syll=total_syll,
            is_estimated=True,
        )

    phon = _transcribe_simple(cleaned, pos=pos)
    if not phon:
        return None
    syll, nb_syll = syllabify_phon(phon)
    if nb_syll == 0:
        return None

    return Prononciation(
        ortho=cleaned,
        phon=phon,
        syll=syll,
        nb_syll=nb_syll,
        is_estimated=True,
    )
