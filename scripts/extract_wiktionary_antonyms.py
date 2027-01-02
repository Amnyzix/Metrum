"""Extrait les paires d'antonymes français depuis un dump Kaikki/Wiktionnaire.

Usage typique :
    .venv/bin/python scripts/extract_wiktionary_antonyms.py \
        --input data/fr-extract.jsonl.gz \
        --output data/antonyms_wikt_fr.dat

Le dump JSONL compressé est lu en streaming sans décompression sur disque.
"""

from __future__ import annotations

import argparse
import gzip
import json
import re
import sys
from pathlib import Path
from typing import TextIO

_PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(_PROJECT_ROOT / "src") not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT / "src"))

from metrum.paths import (  # noqa: E402
    DATA_DIR,
    DEFAULT_WIKTIONARY_ANTONYMS_PATH,
)

DEFAULT_KAIKKI_INPUT_PATH = DATA_DIR / "fr-extract.jsonl.gz"

_POS_MAP: dict[str, str] = {
    "noun": "nom",
    "adj": "adjectif",
    "verb": "verbe",
    "adv": "adverbe",
}
_VALID_WORD_RE = re.compile(r"^[a-zà-öø-ÿœæ'’-]+$")
_FR_LANG_NAMES: frozenset[str] = frozenset({"français", "french"})


def _open_jsonl(path: Path) -> TextIO:
    if path.suffix == ".gz":
        return gzip.open(path, "rt", encoding="utf-8")
    return path.open("r", encoding="utf-8")


def _clean_term(raw: object) -> str | None:
    if not isinstance(raw, str):
        return None
    term = raw.strip().lower()
    if len(term) < 2 or " " in term or "|" in term:
        return None
    if not _VALID_WORD_RE.match(term):
        return None
    return term


def _iter_entry_antonyms(obj: dict) -> list[str]:
    found: list[str] = []
    for item in obj.get("antonyms") or ():
        if isinstance(item, dict) and "word" in item:
            found.append(item["word"])
        elif isinstance(item, str):
            found.append(item)

    for sense in obj.get("senses") or ():
        if not isinstance(sense, dict):
            continue
        for item in sense.get("antonyms") or ():
            if isinstance(item, dict) and "word" in item:
                found.append(item["word"])
            elif isinstance(item, str):
                found.append(item)

    return found


def _is_french_entry(obj: dict) -> bool:
    lang_code = obj.get("lang_code")
    if isinstance(lang_code, str) and lang_code:
        return lang_code.lower() == "fr"
    lang = obj.get("lang")
    return isinstance(lang, str) and lang.strip().lower() in _FR_LANG_NAMES


def extract_wiktionary_antonyms(
    input_path: Path,
    output_path: Path,
    *,
    lexique_words: set[str] | None = None,
    filter_lexique: bool = True,
    progress_every: int = 200_000,
) -> dict[str, int]:
    """Parcourt un dump Kaikki JSONL(.gz) et écrit ``mot_a|mot_b|pos``."""
    if not input_path.is_file():
        raise FileNotFoundError(
            f"Fichier introuvable : {input_path}\n"
            "Téléchargez fr-extract.jsonl.gz depuis "
            "https://kaikki.org/dictionary/downloads/fr/fr-extract.jsonl.gz "
            "et placez-le dans data/."
        )

    allowed_words: set[str] | None = None
    if filter_lexique:
        if lexique_words is not None:
            allowed_words = {w.lower() for w in lexique_words}
        else:
            from metrum.core.phonetics import get_lexique

            allowed_words = {k.lower() for k in get_lexique().lexique}

    lines_read = 0
    fr_entries = 0
    raw_pairs = 0
    unique_pairs: set[tuple[str, str, str]] = set()

    with _open_jsonl(input_path) as fh:
        for line in fh:
            lines_read += 1
            if progress_every > 0 and lines_read % progress_every == 0:
                print(
                    f"  … {lines_read:,} lignes lues "
                    f"({fr_entries:,} entrées FR, {len(unique_pairs):,} paires)"
                )

            stripped = line.strip()
            if not stripped:
                continue
            try:
                obj = json.loads(stripped)
            except json.JSONDecodeError:
                continue
            if not isinstance(obj, dict) or not _is_french_entry(obj):
                continue

            fr_entries += 1
            pos_raw = str(obj.get("pos") or "").strip().lower()
            pos_fr = _POS_MAP.get(pos_raw)
            if pos_fr is None:
                continue

            word = _clean_term(obj.get("word"))
            if word is None:
                continue
            if allowed_words is not None and word not in allowed_words:
                continue

            for raw_ant in _iter_entry_antonyms(obj):
                ant = _clean_term(raw_ant)
                if ant is None or ant == word:
                    continue
                if allowed_words is not None and ant not in allowed_words:
                    continue
                raw_pairs += 1
                left, right = (word, ant) if word < ant else (ant, word)
                unique_pairs.add((left, right, pos_fr))

    sorted_pairs = sorted(unique_pairs)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    header_lines = [
        "# Paires d'antonymes français extraites de Kaikki.org / frwiktionary",
        "# Licence source : CC BY-SA (Wiktionnaire français)",
        "# Format UTF-8 : mot_a|mot_b|pos (pos in {nom, adjectif, verbe, adverbe})",
        "",
    ]
    body_lines = [f"{a}|{b}|{pos}" for a, b, pos in sorted_pairs]
    output_path.write_text(
        "\n".join(header_lines + body_lines) + "\n",
        encoding="utf-8",
    )

    size_kb = round(output_path.stat().st_size / 1024.0, 1)
    return {
        "lines_read": lines_read,
        "fr_entries": fr_entries,
        "raw_pairs": raw_pairs,
        "unique_pairs": len(sorted_pairs),
        "size_kb": int(round(size_kb)),
    }


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Extrait les paires d'antonymes français depuis un dump "
            "Kaikki/frwiktionary (.jsonl ou .jsonl.gz)."
        )
    )
    parser.add_argument(
        "--input",
        type=Path,
        default=DEFAULT_KAIKKI_INPUT_PATH,
        help=f"Dump Kaikki JSONL(.gz) (défaut : {DEFAULT_KAIKKI_INPUT_PATH})",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=DEFAULT_WIKTIONARY_ANTONYMS_PATH,
        help=(
            "Fichier de sortie mot_a|mot_b|pos "
            f"(défaut : {DEFAULT_WIKTIONARY_ANTONYMS_PATH})"
        ),
    )
    parser.add_argument(
        "--no-lexique-filter",
        action="store_true",
        help="Désactive le filtrage par Lexique383.",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    try:
        stats = extract_wiktionary_antonyms(
            args.input,
            args.output,
            filter_lexique=not args.no_lexique_filter,
        )
    except FileNotFoundError as exc:
        print(str(exc), file=sys.stderr)
        return 1

    print(
        f"Extraction terminée : {args.output}\n"
        f"  Lignes lues     : {stats['lines_read']:,}\n"
        f"  Entrées FR      : {stats['fr_entries']:,}\n"
        f"  Paires brutes   : {stats['raw_pairs']:,}\n"
        f"  Paires uniques  : {stats['unique_pairs']:,}\n"
        f"  Taille fichier  : {stats['size_kb']:,} Ko"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
