"""Récupération et mise en cache locale des définitions du Wiktionnaire français."""

from __future__ import annotations

import json
import re
import sqlite3
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable
from html.parser import HTMLParser
from pathlib import Path

from metrum.paths import DEFAULT_DEFINITIONS_CACHE_PATH
from metrum.rewriting.models import DefinitionResult, DefinitionSection

WIKTIONARY_API_URL = "https://fr.wiktionary.org/w/api.php"
WIKTIONARY_WIKI_URL = "https://fr.wiktionary.org/wiki/"
USER_AGENT = "metrum/0.2 (Atelier de poesie francaise; local)"
MISSING_CACHE_TTL_SECONDS = 7 * 24 * 3600

MAX_PRIMARY_SECTIONS = 4
MAX_FALLBACK_SECTIONS = 2
MAX_DEFS_PER_SECTION = 4
MAX_DEF_LENGTH = 240

_VOID_TAGS = frozenset(
    {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "wbr"}
)
_SKIP_TAGS = frozenset({"style", "script", "sup"})
_SKIP_CLASSES = frozenset({"mw-editsection", "reference", "noprint"})

_PRIMARY_POS_TABLE: tuple[tuple[str, str, str], ...] = (
    ("locution nominale", "Locution nominale", "nom"),
    ("nom de famille", "Nom de famille", "nom"),
    ("nom commun", "Nom commun", "nom"),
    ("nom propre", "Nom propre", "nom"),
    ("prénom", "Prénom", "nom"),
    ("sigle", "Sigle", "nom"),
    ("acronyme", "Acronyme", "nom"),
    ("nom", "Nom", "nom"),
    ("locution adjectivale", "Locution adjectivale", "adjectif"),
    ("adjectif qualificatif", "Adjectif", "adjectif"),
    ("adjectif numéral", "Adjectif numéral", "adjectif"),
    ("adjectif démonstratif", "Adjectif démonstratif", "adjectif"),
    ("adjectif indéfini", "Adjectif indéfini", "adjectif"),
    ("adjectif interrogatif", "Adjectif interrogatif", "adjectif"),
    ("adjectif possessif", "Adjectif possessif", "adjectif"),
    ("adjectif", "Adjectif", "adjectif"),
    ("locution verbale", "Locution verbale", "verbe"),
    ("verbe", "Verbe", "verbe"),
    ("locution adverbiale", "Locution adverbiale", "adverbe"),
    ("adverbe", "Adverbe", "adverbe"),
    ("locution prépositive", "Locution prépositive", "autre"),
    ("locution conjonctive", "Locution conjonctive", "autre"),
    ("locution interjective", "Locution interjective", "autre"),
    ("locution-phrase", "Locution-phrase", "autre"),
    ("interjection", "Interjection", "autre"),
    ("préposition", "Préposition", "autre"),
    ("conjonction", "Conjonction", "autre"),
    ("pronom", "Pronom", "autre"),
    ("déterminant", "Déterminant", "autre"),
    ("article", "Article", "autre"),
    ("onomatopée", "Onomatopée", "autre"),
    ("particule", "Particule", "autre"),
    ("symbole", "Symbole", "autre"),
)

_POS_KEY_ALIASES: dict[str, str] = {
    "nom": "nom",
    "nom commun": "nom",
    "nom propre": "nom",
    "noun": "nom",
    "adjectif": "adjectif",
    "adj": "adjectif",
    "verbe": "verbe",
    "verb": "verbe",
    "auxiliaire": "verbe",
    "aux": "verbe",
    "adverbe": "adverbe",
    "adv": "adverbe",
}

_EDIT_SUFFIX_RE = re.compile(r"\[\s*modifier[^\]]*\]", re.IGNORECASE)
_TRAILING_NUM_RE = re.compile(r"\s+\d+$")
_WHITESPACE_RE = re.compile(r"\s+")
_SPACE_BEFORE_PUNCT_RE = re.compile(r"\s+([,.;:!?])")
_SPACE_AFTER_OPEN_PAREN_RE = re.compile(r"\(\s+")
_SPACE_BEFORE_CLOSE_PAREN_RE = re.compile(r"\s+\)")
_EMPTY_PARENS_RE = re.compile(r"\(\s*\)")

_CACHE_LOCK = threading.Lock()


def _normalize_pos_key(pos: str | None) -> str | None:
    if not pos:
        return None
    cleaned = pos.strip().lower()
    return _POS_KEY_ALIASES.get(cleaned)


def _clean_heading_text(raw: str) -> str:
    text = _EDIT_SUFFIX_RE.sub("", raw)
    text = _WHITESPACE_RE.sub(" ", text).strip()
    return _TRAILING_NUM_RE.sub("", text).strip()


def _classify_pos_heading(text: str) -> tuple[str, str, bool] | None:
    """Retourne ``(label, pos_key, is_inflected_form)`` ou ``None``."""
    lowered = text.lower().strip()
    if not lowered:
        return None

    if (
        lowered.startswith("forme de ")
        or lowered.startswith("forme d'")
        or lowered.startswith("forme d’")
    ):
        return text, "autre", True

    for prefix, label, pos_key in _PRIMARY_POS_TABLE:
        if lowered == prefix or lowered.startswith(f"{prefix} "):
            return label, pos_key, False

    return None


def _clean_definition_text(raw: str) -> str:
    text = _WHITESPACE_RE.sub(" ", raw).strip()
    text = _EMPTY_PARENS_RE.sub("", text)
    text = _SPACE_BEFORE_PUNCT_RE.sub(r"\1", text)
    text = _SPACE_AFTER_OPEN_PAREN_RE.sub("(", text)
    text = _SPACE_BEFORE_CLOSE_PAREN_RE.sub(")", text)
    text = _WHITESPACE_RE.sub(" ", text).strip()
    text = text.strip(" ,;")
    if not text:
        return ""
    if len(text) > MAX_DEF_LENGTH:
        cutoff = text.rfind(" ", 0, MAX_DEF_LENGTH - 1)
        if cutoff < MAX_DEF_LENGTH // 2:
            cutoff = MAX_DEF_LENGTH - 1
        text = text[:cutoff].rstrip(" ,;:") + "…"
    return text


class _WiktionaryFRParser(HTMLParser):
    """Parseur minimal du HTML renvoyé par ``fr.wiktionary.org/w/api.php``."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.in_french = False
        self.done_french = False

        self.primary_sections: list[DefinitionSection] = []
        self.fallback_sections: list[DefinitionSection] = []
        self._current_section: DefinitionSection | None = None
        self._current_is_fallback = False
        self._consumed_first_ol = False

        self._heading_tag: str | None = None
        self._heading_ids: list[str] = []
        self._heading_parts: list[str] = []
        self._heading_skip_stack: list[bool] = []

        self._ol_depth = 0
        self._li_depth = 0
        self._ul_depth = 0
        self._dl_depth = 0
        self._def_parts: list[str] = []
        self._def_skip_stack: list[bool] = []

    def _has_skip_class(self, attrs_dict: dict[str, str | None]) -> bool:
        cls = attrs_dict.get("class") or ""
        if not cls:
            return False
        classes = set(cls.split())
        return bool(classes & _SKIP_CLASSES)

    def _finalize_current_section(self) -> None:
        if self._current_section and self._current_section.definitions:
            if self._current_is_fallback:
                self.fallback_sections.append(self._current_section)
            else:
                self.primary_sections.append(self._current_section)
        self._current_section = None
        self._current_is_fallback = False
        self._consumed_first_ol = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if self.done_french:
            return

        attrs_dict = dict(attrs)
        is_void = tag in _VOID_TAGS

        if tag in ("h2", "h3", "h4"):
            if tag == "h2" and self.in_french:
                self._finalize_current_section()
                self.in_french = False
                self.done_french = True
                return
            self._heading_tag = tag
            self._heading_ids = []
            el_id = attrs_dict.get("id")
            if el_id:
                self._heading_ids.append(el_id)
            self._heading_parts = []
            self._heading_skip_stack = []
            return

        if self._heading_tag is not None:
            el_id = attrs_dict.get("id")
            if tag == "span" and el_id:
                self._heading_ids.append(el_id)
            if not is_void:
                parent_skip = (
                    self._heading_skip_stack[-1] if self._heading_skip_stack else False
                )
                skip_here = (
                    parent_skip
                    or tag in _SKIP_TAGS
                    or self._has_skip_class(attrs_dict)
                )
                self._heading_skip_stack.append(skip_here)
            return

        if not self.in_french or self._current_section is None:
            return

        if tag == "ol":
            if self._ol_depth == 0 and self._consumed_first_ol:
                return
            self._ol_depth += 1
            if not is_void:
                self._push_def_skip(tag, attrs_dict)
            return

        if self._ol_depth > 0:
            if not is_void:
                self._push_def_skip(tag, attrs_dict)
            if tag == "ul":
                self._ul_depth += 1
            elif tag == "dl":
                self._dl_depth += 1
            elif tag == "li":
                if self._ol_depth == 1 and self._ul_depth == 0 and self._dl_depth == 0:
                    self._li_depth += 1
                    if self._li_depth == 1:
                        self._def_parts = []

    def _push_def_skip(self, tag: str, attrs_dict: dict[str, str | None]) -> None:
        parent_skip = self._def_skip_stack[-1] if self._def_skip_stack else False
        skip_here = (
            parent_skip or tag in _SKIP_TAGS or self._has_skip_class(attrs_dict)
        )
        self._def_skip_stack.append(skip_here)

    def handle_endtag(self, tag: str) -> None:
        if self.done_french or tag in _VOID_TAGS:
            return

        if self._heading_tag is not None:
            if tag == self._heading_tag:
                self._process_heading()
                self._heading_tag = None
                self._heading_ids = []
                self._heading_parts = []
                self._heading_skip_stack = []
            elif self._heading_skip_stack:
                self._heading_skip_stack.pop()
            return

        if not self.in_french or self._current_section is None:
            return

        if self._ol_depth > 0:
            if tag == "li":
                if self._ol_depth == 1 and self._ul_depth == 0 and self._dl_depth == 0:
                    if self._li_depth == 1:
                        self._store_definition()
                    if self._li_depth > 0:
                        self._li_depth -= 1
            elif tag == "ul" and self._ul_depth > 0:
                self._ul_depth -= 1
            elif tag == "dl" and self._dl_depth > 0:
                self._dl_depth -= 1
            elif tag == "ol":
                self._ol_depth -= 1
                if self._ol_depth == 0:
                    self._consumed_first_ol = True
                    self._li_depth = 0
                    self._ul_depth = 0
                    self._dl_depth = 0
                    self._def_skip_stack = []
                    return

            if self._def_skip_stack:
                self._def_skip_stack.pop()

    def handle_data(self, data: str) -> None:
        if self.done_french:
            return

        if self._heading_tag is not None:
            if not (
                self._heading_skip_stack and self._heading_skip_stack[-1]
            ):
                self._heading_parts.append(data)
            return

        if (
            self.in_french
            and self._current_section is not None
            and self._ol_depth == 1
            and self._li_depth == 1
            and self._ul_depth == 0
            and self._dl_depth == 0
            and not (self._def_skip_stack and self._def_skip_stack[-1])
        ):
            self._def_parts.append(data)

    def _process_heading(self) -> None:
        heading_tag = self._heading_tag
        cleaned = _clean_heading_text("".join(self._heading_parts))
        if heading_tag == "h2":
            is_fr = (
                "Français" in self._heading_ids
                or cleaned.lower() == "français"
            )
            if is_fr:
                self.in_french = True
            return

        if not self.in_french:
            return

        self._finalize_current_section()
        classified = _classify_pos_heading(cleaned)
        if classified is not None:
            label, pos_key, is_fallback = classified
            self._current_section = DefinitionSection(
                pos=label, pos_key=pos_key, definitions=[]
            )
            self._current_is_fallback = is_fallback
            self._consumed_first_ol = False

    def _store_definition(self) -> None:
        if self._current_section is None:
            return
        if len(self._current_section.definitions) >= MAX_DEFS_PER_SECTION:
            return
        cleaned = _clean_definition_text("".join(self._def_parts))
        if cleaned:
            self._current_section.definitions.append(cleaned)
        self._def_parts = []

    def finish(self) -> list[DefinitionSection]:
        self._finalize_current_section()
        if self.primary_sections:
            return self.primary_sections[:MAX_PRIMARY_SECTIONS]
        return self.fallback_sections[:MAX_FALLBACK_SECTIONS]


def parse_wiktionary_fr_html(html: str) -> list[DefinitionSection]:
    """Extrait les définitions françaises d'une page HTML du Wiktionnaire."""
    if not html:
        return []
    parser = _WiktionaryFRParser()
    parser.feed(html)
    parser.close()
    return parser.finish()


def _init_cache_db(cache_path: Path) -> None:
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(cache_path) as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS definitions_cache (
                term TEXT PRIMARY KEY,
                found INTEGER NOT NULL,
                resolved_title TEXT,
                entries_json TEXT NOT NULL,
                source_url TEXT,
                updated_at REAL NOT NULL
            )
            """
        )
        conn.commit()


def _read_cache(
    cache_path: Path, term: str
) -> tuple[bool, str | None, list[DefinitionSection], str | None] | None:
    if not cache_path.exists():
        return None
    with _CACHE_LOCK:
        _init_cache_db(cache_path)
        with sqlite3.connect(cache_path) as conn:
            row = conn.execute(
                """
                SELECT found, resolved_title, entries_json, source_url, updated_at
                FROM definitions_cache
                WHERE term = ?
                """,
                (term,),
            ).fetchone()
    if row is None:
        return None

    found_int, resolved_title, entries_json, source_url, updated_at = row
    found = bool(found_int)
    if not found and (time.time() - float(updated_at)) >= MISSING_CACHE_TTL_SECONDS:
        return None

    try:
        raw_sections = json.loads(entries_json)
        sections = [
            DefinitionSection(
                pos=item["pos"],
                pos_key=item["pos_key"],
                definitions=list(item["definitions"]),
            )
            for item in raw_sections
        ]
    except (ValueError, KeyError, TypeError):
        return None

    return found, resolved_title, sections, source_url


def _write_cache(
    cache_path: Path,
    term: str,
    *,
    found: bool,
    resolved_title: str | None,
    sections: list[DefinitionSection],
    source_url: str | None,
) -> None:
    payload = json.dumps(
        [
            {
                "pos": sec.pos,
                "pos_key": sec.pos_key,
                "definitions": sec.definitions,
            }
            for sec in sections
        ],
        ensure_ascii=False,
    )
    with _CACHE_LOCK:
        _init_cache_db(cache_path)
        with sqlite3.connect(cache_path) as conn:
            conn.execute(
                """
                INSERT INTO definitions_cache
                    (term, found, resolved_title, entries_json, source_url, updated_at)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(term) DO UPDATE SET
                    found = excluded.found,
                    resolved_title = excluded.resolved_title,
                    entries_json = excluded.entries_json,
                    source_url = excluded.source_url,
                    updated_at = excluded.updated_at
                """,
                (
                    term,
                    1 if found else 0,
                    resolved_title,
                    payload,
                    source_url,
                    time.time(),
                ),
            )
            conn.commit()


def _fetch_wiktionary_html(
    term: str, *, timeout: float = 4.0
) -> tuple[str | None, str | None]:
    params = urllib.parse.urlencode(
        {
            "action": "parse",
            "page": term,
            "prop": "text",
            "format": "json",
            "formatversion": 2,
            "redirects": 1,
        }
    )
    url = f"{WIKTIONARY_API_URL}?{params}"
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        raw = response.read().decode("utf-8")
    data = json.loads(raw)
    if data.get("error"):
        return None, None
    parsed = data.get("parse")
    if not isinstance(parsed, dict):
        return None, None
    title = parsed.get("title") or term
    text = parsed.get("text") or ""
    return title, text


def _sort_sections_by_pos(
    sections: list[DefinitionSection], pos_key: str | None
) -> list[DefinitionSection]:
    if not pos_key:
        return list(sections)
    return sorted(sections, key=lambda sec: 0 if sec.pos_key == pos_key else 1)


def _lookup_lexique_lemma(word: str) -> str | None:
    try:
        from metrum.core.phonetics import _item_freq, get_lexique

        entry = get_lexique().lexique.get(word)
        if entry is None:
            return None
        items = entry if isinstance(entry, list) else [entry]
        best = max(items, key=_item_freq)
        lem = (best.lemme or "").strip().lower()
        return lem or None
    except Exception:
        return None


def _capitalize_first(text: str) -> str:
    if not text:
        return ""
    return text[:1].upper() + text[1:]


def _build_candidate_terms(
    cleaned_word: str,
    cleaned_lemma: str,
    pos: str | None,
) -> list[str]:
    is_proper = (pos or "").strip().lower() in ("nom propre", "propn")
    raw_order: list[str] = []
    if is_proper:
        if cleaned_lemma:
            raw_order.extend([cleaned_lemma, _capitalize_first(cleaned_lemma)])
        raw_order.extend([cleaned_word, _capitalize_first(cleaned_word)])
        if cleaned_lemma:
            raw_order.append(cleaned_lemma.lower())
        raw_order.append(cleaned_word.lower())
    else:
        if cleaned_lemma:
            raw_order.append(cleaned_lemma.lower())
        raw_order.append(cleaned_word.lower())
        if cleaned_lemma:
            raw_order.extend([cleaned_lemma, _capitalize_first(cleaned_lemma)])
        raw_order.extend([cleaned_word, _capitalize_first(cleaned_word)])

    seen: set[str] = set()
    candidates: list[str] = []
    for term in raw_order:
        if term and term not in seen:
            seen.add(term)
            candidates.append(term)
    return candidates


def get_word_definition(
    word: str,
    *,
    lemma: str | None = None,
    pos: str | None = None,
    cache_path: Path = DEFAULT_DEFINITIONS_CACHE_PATH,
    fetcher: Callable[[str], tuple[str | None, str | None]] | None = None,
    timeout: float = 4.0,
) -> DefinitionResult:
    """Retourne les définitions d'un mot depuis le cache local ou le Wiktionnaire."""
    cleaned_word = word.strip()
    lowered_word = cleaned_word.lower()
    if not lowered_word:
        return DefinitionResult(found=False, word=cleaned_word, lookup_term="")

    cleaned_lemma = (lemma or "").strip()
    target_pos_key = _normalize_pos_key(pos)
    candidate_terms = _build_candidate_terms(cleaned_word, cleaned_lemma, pos)

    fetch_fn = fetcher or (lambda term: _fetch_wiktionary_html(term, timeout=timeout))

    saw_network_error = False
    checked_lexique_fallback = bool(cleaned_lemma)
    idx = 0
    last_term = candidate_terms[0]

    while idx < len(candidate_terms):
        term = candidate_terms[idx]
        idx += 1
        last_term = term

        cached = _read_cache(cache_path, term)
        if cached is not None:
            found, resolved_title, sections, source_url = cached
            if found and sections:
                return DefinitionResult(
                    found=True,
                    word=cleaned_word,
                    lookup_term=term,
                    resolved_title=resolved_title,
                    sections=_sort_sections_by_pos(sections, target_pos_key),
                    source_url=source_url,
                    from_cache=True,
                    offline=False,
                )
        else:
            try:
                resolved_title, html = fetch_fn(term)
            except (OSError, urllib.error.URLError, TimeoutError, ValueError):
                saw_network_error = True
                break

            if resolved_title is None or html is None:
                _write_cache(
                    cache_path,
                    term,
                    found=False,
                    resolved_title=None,
                    sections=[],
                    source_url=None,
                )
            else:
                sections = parse_wiktionary_fr_html(html)
                found = bool(sections)
                source_url = (
                    f"{WIKTIONARY_WIKI_URL}"
                    f"{urllib.parse.quote(resolved_title, safe='')}"
                )
                _write_cache(
                    cache_path,
                    term,
                    found=found,
                    resolved_title=resolved_title,
                    sections=sections,
                    source_url=source_url,
                )
                if found:
                    return DefinitionResult(
                        found=True,
                        word=cleaned_word,
                        lookup_term=term,
                        resolved_title=resolved_title,
                        sections=_sort_sections_by_pos(sections, target_pos_key),
                        source_url=source_url,
                        from_cache=False,
                        offline=False,
                    )

        if not checked_lexique_fallback and idx == len(candidate_terms):
            checked_lexique_fallback = True
            lex_lem = _lookup_lexique_lemma(lowered_word)
            if lex_lem and lex_lem not in candidate_terms:
                candidate_terms.append(lex_lem)

    return DefinitionResult(
        found=False,
        word=cleaned_word,
        lookup_term=last_term,
        offline=saw_network_error,
    )
