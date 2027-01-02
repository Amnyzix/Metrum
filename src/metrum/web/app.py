from pathlib import Path
from typing import Literal

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from metrum.analysis.form import IssueSeverity, format_caesura_message
from metrum.analysis.rhymes import RhymeGender, extract_rhyme_sound
from metrum.core.models import GrammaticalCategory, SyllableMode, Token, Verse
from metrum.core.phonetics import lexique_to_ipa
from metrum.core.prosody import apply_dieresis_to_phon, resolve_token_dieresis_mode
from metrum.pipeline import analyze_poem, enrich_poem
from metrum.rewriting import (
    find_antonyms,
    find_antonyms_for_word,
    find_lexical_field,
    find_lexical_field_for_word,
    find_rhymes,
    find_synonyms,
    find_synonyms_for_word,
    get_word_definition,
)

STATIC_DIR = Path(__file__).resolve().parent / "static"

app = FastAPI(title="metrum")
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


@app.middleware("http")
async def disable_static_cache(request: Request, call_next):
    response = await call_next(request)
    path = request.url.path
    if path == "/" or path.startswith("/static/"):
        response.headers["Cache-Control"] = "no-cache, must-revalidate"
    return response


class AnalyzeRequest(BaseModel):
    text: str
    title: str = ""
    syllable_mode: Literal["metric", "oral"] = "metric"
    tolerant_rhymes: bool = True
    target_form: Literal[
        "libre",
        "haiku",
        "tanka",
        "sonnet",
        "sonnet_libre",
        "quatrains",
        "distiques",
    ] = "libre"
    target_meter: int | Literal["libre", "isometric"] = "libre"
    dieresis_overrides: dict[str, Literal["dieresis", "syneresis"]] = Field(
        default_factory=dict
    )


class SynonymsRequest(BaseModel):
    text: str
    line_number: int
    char_offset: int
    relation: Literal["synonyms", "antonyms", "lexical_field"] = "synonyms"
    syllable_mode: Literal["metric", "oral"] = "metric"
    tolerant_rhymes: bool = True
    target_verse_syllables: int | None = None
    require_same_rhyme: bool = False
    limit: int = 30


class RhymeDictRequest(BaseModel):
    query: str
    text: str | None = None
    line_number: int | None = None
    char_offset: int | None = None
    tolerant_rhymes: bool = True
    quality: Literal["all", "riche", "suffisante", "pauvre"] = "all"
    gender: Literal["all", "feminine", "masculine"] = "all"
    syllables: int | None = None
    syllables_min: int | None = None
    pos: Literal["all", "nom", "adjectif", "verbe", "adverbe"] = "all"
    offset: int = 0
    limit: int = 80


class SynonymSearchRequest(BaseModel):
    query: str
    relation: Literal["synonyms", "antonyms", "lexical_field"] = "synonyms"
    syllables: int | None = None
    syllables_min: int | None = None
    pos: Literal["all", "nom", "adjectif", "verbe", "adverbe"] = "all"
    require_same_rhyme: bool = False
    tolerant_rhymes: bool = True
    limit: int = 50


class DefinitionContextRequest(BaseModel):
    word: str
    text: str | None = None
    line_number: int | None = None
    char_offset: int | None = None


_POS_FR_LABELS: dict[GrammaticalCategory, str] = {
    GrammaticalCategory.ADJ: "adjectif",
    GrammaticalCategory.ADP: "préposition",
    GrammaticalCategory.ADV: "adverbe",
    GrammaticalCategory.AUX: "auxiliaire",
    GrammaticalCategory.CCONJ: "conjonction",
    GrammaticalCategory.DET: "déterminant",
    GrammaticalCategory.INTJ: "interjection",
    GrammaticalCategory.NOUN: "nom",
    GrammaticalCategory.NUM: "numéral",
    GrammaticalCategory.PART: "particule",
    GrammaticalCategory.PRON: "pronom",
    GrammaticalCategory.PROPN: "nom propre",
    GrammaticalCategory.PUNCT: "ponctuation",
    GrammaticalCategory.SCONJ: "conjonction",
    GrammaticalCategory.SYM: "symbole",
    GrammaticalCategory.VERB: "verbe",
    GrammaticalCategory.X: "autre",
}


def _find_token_at_offset(
    raw_line: str, verse: Verse, char_offset: int
) -> tuple[Token, int, int] | None:
    """Repère le token non-ponctuation couvrant ``char_offset`` dans la ligne."""
    leading_spaces = len(raw_line) - len(raw_line.lstrip())
    cursor = 0
    boundary_match: tuple[Token, int, int] | None = None

    for tok in verse.tokens:
        pos = verse.text.find(tok.token, cursor)
        if pos == -1:
            pos = verse.text.lower().find(tok.token.lower(), cursor)
        if pos == -1:
            continue

        start = pos
        end = pos + len(tok.token)
        cursor = end

        if tok.pos == GrammaticalCategory.PUNCT:
            continue

        line_start = leading_spaces + start
        line_end = leading_spaces + end
        if line_start <= char_offset < line_end:
            return tok, line_start, line_end
        if char_offset == line_end and boundary_match is None:
            boundary_match = (tok, line_start, line_end)

    return boundary_match


def _format_token_ipa(
    token: Token,
    *,
    syllable_mode: SyllableMode = SyllableMode.METRIC,
    dieresis_overrides: dict[str, str] | None = None,
) -> str:
    if not token.prononciations:
        return f"[{token.token}?]"
    override_modes: tuple[str, str] | None = None
    if syllable_mode == SyllableMode.METRIC and dieresis_overrides:
        resolved = resolve_token_dieresis_mode(token, dieresis_overrides)
        if resolved is not None and resolved[1] != resolved[2]:
            override_modes = (resolved[1], resolved[2])

    def _conv(phon: str) -> str:
        if override_modes is not None:
            phon = apply_dieresis_to_phon(phon, override_modes[0], override_modes[1])
        return lexique_to_ipa(phon)

    if len(token.prononciations) == 1:
        pron = token.prononciations[0]
        ipa = _conv(pron.phon)
        return f"~{ipa}" if pron.is_estimated else ipa
    return "/".join(_conv(pron.phon) for pron in token.prononciations)


def _format_gender_label(genders: set[RhymeGender]) -> str:
    if genders == {RhymeGender.FEMININE}:
        return "féminine"
    if genders == {RhymeGender.MASCULINE}:
        return "masculine"
    return "mixte (F/M)"


def _top_freq(freq: dict[str, int], limit: int = 10) -> list[dict[str, str | int]]:
    items = sorted(freq.items(), key=lambda pair: (-pair[1], pair[0]))[:limit]
    return [{"word": word, "count": count} for word, count in items]


@app.get("/")
def index() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/api/analyze")
def analyze_endpoint(payload: AnalyzeRequest) -> dict:
    syll_mode_enum = SyllableMode(payload.syllable_mode)
    dieresis_overrides = {
        k.lower(): v for k, v in payload.dieresis_overrides.items()
    }
    analysis = analyze_poem(
        payload.text,
        syllable_mode=syll_mode_enum,
        tolerant_rhymes=payload.tolerant_rhymes,
        target_form=payload.target_form,
        target_meter=payload.target_meter,
        dieresis_overrides=dieresis_overrides,
    )
    rhymes = analysis.rhymes
    form_analysis = analysis.form
    figures_analysis = analysis.figures
    lexical = analysis.lexical
    atmosphere = analysis.atmosphere
    rhyme_by_verse = {vr.verse_index: vr for vr in rhymes.verse_rhymes}

    stanzas_out = []
    syll_idx = 0
    for stanza in analysis.poem.stanzas:
        verses_out = []
        for verse in stanza.verses:
            syll_info = analysis.verse_syllables[syll_idx]
            syll_idx += 1
            vr = rhyme_by_verse.get(verse.index)
            non_punct = [
                tok for tok in verse.tokens if tok.pos != GrammaticalCategory.PUNCT
            ]
            ipa = " ".join(
                _format_token_ipa(
                    tok,
                    syllable_mode=syll_mode_enum,
                    dieresis_overrides=dieresis_overrides,
                )
                for tok in non_punct
            )
            has_ambiguous = any(len(tok.prononciations) > 1 for tok in non_punct)
            verses_out.append(
                {
                    "index": verse.index,
                    "line_number": verse.line_number,
                    "text": verse.text,
                    "nb_syll": syll_info.nb_syll,
                    "nb_unknown": syll_info.nb_unknown,
                    "nb_estimated": syll_info.nb_estimated,
                    "rhyme_label": vr.label if vr is not None else "?",
                    "rhyme_gender": (
                        vr.gender.value
                        if vr is not None and vr.gender is not None
                        else None
                    ),
                    "rhyme_sound_ipa": (
                        lexique_to_ipa(vr.rhyme_sound)
                        if vr is not None and vr.rhyme_sound is not None
                        else None
                    ),
                    "ipa": ipa,
                    "has_ambiguous": has_ambiguous,
                    "has_unknown": syll_info.nb_unknown > 0,
                    "has_estimated": syll_info.nb_estimated > 0,
                }
            )
        stanzas_out.append({"index": stanza.index, "verses": verses_out})

    groups_out = [
        {
            "label": group.label,
            "sound_ipa": lexique_to_ipa(group.sound),
            "verse_indexes": group.verse_indexes,
            "words": group.words,
            "quality": group.quality.value,
            "genders": sorted(g.value for g in group.genders),
            "gender_label": _format_gender_label(group.genders),
            "has_identical_words": group.has_identical_words,
        }
        for group in rhymes.groups
    ]

    error_count = sum(
        1 for issue in form_analysis.issues if issue.severity == IssueSeverity.ERROR
    )
    warning_count = sum(
        1 for issue in form_analysis.issues if issue.severity == IssueSeverity.WARNING
    )

    return {
        "title": payload.title.strip(),
        "syllable_mode": payload.syllable_mode,
        "tolerant_rhymes": payload.tolerant_rhymes,
        "stanzas": stanzas_out,
        "rhymes": {
            "scheme": rhymes.scheme,
            "stanza_schemes": rhymes.stanza_schemes,
            "stanza_patterns": [p.value for p in rhymes.stanza_patterns],
            "groups": groups_out,
        },
        "form": {
            "detected_form_id": form_analysis.detected_form_id,
            "detected_form_label": form_analysis.detected_form_label,
            "detected_meter_label": form_analysis.detected_meter_label,
            "dominant_syllables": form_analysis.dominant_syllables,
            "stanza_structure": form_analysis.stanza_structure,
            "total_verses": form_analysis.total_verses,
            "target_form": form_analysis.target_form,
            "target_form_label": form_analysis.target_form_label,
            "target_meter": form_analysis.target_meter,
            "target_meter_label": form_analysis.target_meter_label,
            "target_rules_summary": form_analysis.target_rules_summary,
            "is_active_target": form_analysis.is_active_target,
            "is_valid": form_analysis.is_valid,
            "error_count": error_count,
            "warning_count": warning_count,
            "expected_syllables_by_line": {
                str(line_no): expected
                for line_no, expected in (
                    form_analysis.expected_syllables_by_line.items()
                )
            },
            "hiatuses": [
                {
                    "verse_index": h.verse_index,
                    "line_number": h.line_number,
                    "left_word": h.left_word,
                    "right_word": h.right_word,
                    "start": h.start,
                    "end": h.end,
                }
                for h in form_analysis.hiatuses
            ],
            "caesuras": [
                {
                    "verse_index": c.verse_index,
                    "line_number": c.line_number,
                    "meter": c.meter,
                    "cut_syllable": c.cut_syllable,
                    "status": c.status,
                    "is_valid": c.is_valid,
                    "word": c.word,
                    "next_word": c.next_word,
                    "cut_char": c.cut_char,
                    "start": c.start,
                    "end": c.end,
                    "message": None if c.is_valid else format_caesura_message(c),
                }
                for c in form_analysis.caesuras
            ],
            "dieresis_candidates": [
                {
                    "verse_index": d.verse_index,
                    "line_number": d.line_number,
                    "token_index": d.token_index,
                    "word": d.word,
                    "cluster": d.cluster,
                    "default_mode": d.default_mode,
                    "active_mode": d.active_mode,
                    "is_overridden": d.is_overridden,
                    "default_syllables": d.default_syllables,
                    "active_syllables": d.active_syllables,
                    "alt_syllables": d.alt_syllables,
                    "start": d.start,
                    "end": d.end,
                }
                for d in form_analysis.dieresis_candidates
            ],
            "issues": [
                {
                    "category": issue.category.value,
                    "severity": issue.severity.value,
                    "message": issue.message,
                    "stanza_index": issue.stanza_index,
                    "verse_index": issue.verse_index,
                    "line_number": issue.line_number,
                    "start": issue.start,
                    "end": issue.end,
                }
                for issue in form_analysis.issues
            ],
        },
        "figures": {
            "total": len(figures_analysis.figures),
            "counts_by_category": figures_analysis.counts_by_category,
            "items": [
                {
                    "figure_type": fig.figure_type,
                    "label": fig.label,
                    "category": fig.category.value,
                    "description": fig.description,
                    "excerpt": fig.excerpt,
                    "verse_indexes": fig.verse_indexes,
                    "line_numbers": fig.line_numbers,
                    "stanza_index": fig.stanza_index,
                    "confidence": fig.confidence,
                    "spans": [
                        {
                            "line_number": sp.line_number,
                            "start": sp.start,
                            "end": sp.end,
                        }
                        for sp in fig.spans
                    ],
                }
                for fig in figures_analysis.figures
            ],
        },
        "lexical": {
            "nb_tokens": lexical.nb_tokens,
            "nb_words": lexical.nb_words,
            "nb_distinct_words": lexical.nb_distinct_words,
            "nb_punctuation": lexical.nb_punctuation,
            "top_words": _top_freq(lexical.word_freq),
            "top_lemmas": _top_freq(lexical.lemma_freq),
            "lexical_fields": [
                {
                    "label": field.label,
                    "lemmas": field.lemmas,
                    "words": field.words,
                    "cohesion": field.cohesion,
                    "verse_indexes": field.verse_indexes,
                    "line_numbers": field.line_numbers,
                    "stanza_indexes": field.stanza_indexes,
                    "spans": [
                        {
                            "line_number": sp.line_number,
                            "start": sp.start,
                            "end": sp.end,
                        }
                        for sp in field.spans
                    ],
                }
                for field in lexical.lexical_fields
            ],
        },
        "atmosphere": {
            "summary": atmosphere.summary,
            "dominant_emotion": atmosphere.dominant_emotion,
            "emotions": [
                {
                    "key": e.key,
                    "label": e.label,
                    "color": e.color,
                    "share": e.share,
                    "score": e.score,
                    "words": e.words,
                    "line_numbers": e.line_numbers,
                    "spans": [
                        {
                            "line_number": sp.line_number,
                            "start": sp.start,
                            "end": sp.end,
                        }
                        for sp in e.spans
                    ],
                }
                for e in atmosphere.emotions
            ],
            "valence_arc": [
                {
                    "label": pt.label,
                    "index": pt.index,
                    "valence": pt.valence,
                    "line_numbers": pt.line_numbers,
                }
                for pt in atmosphere.valence_arc
            ],
            "stanza_progression": [
                {
                    "stanza_index": st.stanza_index,
                    "line_numbers": st.line_numbers,
                    "emotions": st.emotions,
                    "words": st.words,
                    "color": st.color,
                    "spans": [
                        {
                            "line_number": sp.line_number,
                            "start": sp.start,
                            "end": sp.end,
                        }
                        for sp in st.spans
                    ],
                }
                for st in atmosphere.stanza_progression
            ],
            "sound_sense": {
                "status": atmosphere.sound_sense.status,
                "title": atmosphere.sound_sense.title,
                "detail": atmosphere.sound_sense.detail,
            },
            "musicality": {
                "fluidity_balance": atmosphere.musicality.fluidity_balance,
                "vowel_darkness": atmosphere.musicality.vowel_darkness,
                "nasal_density": atmosphere.musicality.nasal_density,
                "nasal_label": atmosphere.musicality.nasal_label,
                "echo_density": atmosphere.musicality.echo_density,
                "fluid_label": atmosphere.musicality.fluid_label,
                "vowel_label": atmosphere.musicality.vowel_label,
                "echo_label": atmosphere.musicality.echo_label,
                "highlights": [
                    {
                        "kind": hl.kind,
                        "label": hl.label,
                        "verse_index": hl.verse_index,
                        "line_number": hl.line_number,
                        "excerpt": hl.excerpt,
                    }
                    for hl in atmosphere.musicality.highlights
                ],
            },
            "breath": {
                "enjambment_ratio": atmosphere.breath.enjambment_ratio,
                "punctuation_rate": atmosphere.breath.punctuation_rate,
                "exclamation_count": atmosphere.breath.exclamation_count,
                "question_count": atmosphere.breath.question_count,
                "ellipsis_count": atmosphere.breath.ellipsis_count,
                "pace_label": atmosphere.breath.pace_label,
                "syllable_profile": atmosphere.breath.syllable_profile,
                "enjambments": [
                    {
                        "from_verse": enj.from_verse,
                        "to_verse": enj.to_verse,
                        "from_line": enj.from_line,
                        "to_line": enj.to_line,
                        "excerpt": enj.excerpt,
                        "spans": [
                            {
                                "line_number": sp.line_number,
                                "start": sp.start,
                                "end": sp.end,
                            }
                            for sp in enj.spans
                        ],
                    }
                    for enj in atmosphere.breath.enjambments
                ],
            },
            "voice": {
                "stance_label": atmosphere.voice.stance_label,
                "first_person": atmosphere.voice.first_person,
                "second_person": atmosphere.voice.second_person,
                "third_person": atmosphere.voice.third_person,
                "dominant_tenses": atmosphere.voice.dominant_tenses,
                "style_label": atmosphere.voice.style_label,
                "verb_ratio": atmosphere.voice.verb_ratio,
                "adj_ratio": atmosphere.voice.adj_ratio,
            },
        },
    }


@app.post("/api/synonyms")
def synonyms_endpoint(payload: SynonymsRequest) -> dict:
    raw_lines = payload.text.split("\n")
    if payload.line_number < 1 or payload.line_number > len(raw_lines):
        return {"found": False, "candidates": []}

    poem, _ = enrich_poem(payload.text)
    verse = next(
        (
            v
            for stanza in poem.stanzas
            for v in stanza.verses
            if v.line_number == payload.line_number
        ),
        None,
    )
    if verse is None:
        return {"found": False, "candidates": []}

    raw_line = raw_lines[payload.line_number - 1]
    located = _find_token_at_offset(raw_line, verse, payload.char_offset)
    if located is None:
        return {"found": False, "candidates": []}

    target_token, replace_start, replace_end = located
    syll_mode = SyllableMode(payload.syllable_mode)

    if payload.relation == "antonyms":
        all_result = find_antonyms(
            verse,
            target_token.index,
            syllable_mode=syll_mode,
            tolerant_rhymes=payload.tolerant_rhymes,
            limit=200,
        )
    elif payload.relation == "lexical_field":
        all_result = find_lexical_field(
            verse,
            target_token.index,
            syllable_mode=syll_mode,
            tolerant_rhymes=payload.tolerant_rhymes,
            limit=200,
        )
    else:
        all_result = find_synonyms(
            verse,
            target_token.index,
            syllable_mode=syll_mode,
            tolerant_rhymes=payload.tolerant_rhymes,
            limit=200,
        )

    available_syllables = sorted(
        {cand.verse_syllables for cand in all_result.candidates}
    )
    has_same_rhyme = any(
        cand.keeps_rhyme is True for cand in all_result.candidates
    )

    original_rhyme_ipa: str | None = None
    if all_result.is_verse_end and target_token.best_prononciation is not None:
        rhyme_sound = extract_rhyme_sound(target_token.best_prononciation.phon)
        if rhyme_sound is not None:
            original_rhyme_ipa = lexique_to_ipa(rhyme_sound)

    filtered = all_result.candidates
    if payload.target_verse_syllables is not None:
        filtered = [
            cand
            for cand in filtered
            if cand.verse_syllables == payload.target_verse_syllables
        ]
    if payload.require_same_rhyme and all_result.is_verse_end:
        filtered = [cand for cand in filtered if cand.keeps_rhyme is True]

    limit = max(0, payload.limit)
    candidates_out = [
        {
            "word": cand.word,
            "lemma": cand.lemma,
            "ipa": cand.ipa,
            "word_syllables": cand.word_syllables,
            "verse_syllables": cand.verse_syllables,
            "delta_syllables": cand.delta_syllables,
            "keeps_rhyme": cand.keeps_rhyme,
            "exact_agreement": cand.exact_agreement,
            "score": cand.score,
        }
        for cand in filtered[:limit]
    ]

    return {
        "found": True,
        "relation": payload.relation,
        "verse_index": all_result.verse_index,
        "line_number": payload.line_number,
        "token_index": all_result.token_index,
        "replace_start": replace_start,
        "replace_end": replace_end,
        "original_word": all_result.original_word,
        "original_lemma": all_result.original_lemma,
        "pos": _POS_FR_LABELS.get(all_result.pos, all_result.pos.name.lower()),
        "original_verse_syllables": all_result.original_verse_syllables,
        "is_verse_end": all_result.is_verse_end,
        "original_rhyme_ipa": original_rhyme_ipa,
        "has_same_rhyme": has_same_rhyme,
        "available_verse_syllables": available_syllables,
        "candidates": candidates_out,
    }


@app.post("/api/synonyms/search")
def synonyms_search_endpoint(payload: SynonymSearchRequest) -> dict:
    if payload.relation == "antonyms":
        result = find_antonyms_for_word(
            payload.query,
            syllables=payload.syllables,
            syllables_min=payload.syllables_min,
            pos=payload.pos,
            require_same_rhyme=payload.require_same_rhyme,
            tolerant_rhymes=payload.tolerant_rhymes,
            limit=payload.limit,
        )
    elif payload.relation == "lexical_field":
        result = find_lexical_field_for_word(
            payload.query,
            syllables=payload.syllables,
            syllables_min=payload.syllables_min,
            pos=payload.pos,
            require_same_rhyme=payload.require_same_rhyme,
            tolerant_rhymes=payload.tolerant_rhymes,
            limit=payload.limit,
        )
    else:
        result = find_synonyms_for_word(
            payload.query,
            syllables=payload.syllables,
            syllables_min=payload.syllables_min,
            pos=payload.pos,
            require_same_rhyme=payload.require_same_rhyme,
            tolerant_rhymes=payload.tolerant_rhymes,
            limit=payload.limit,
        )
    return {
        "found": result.found,
        "relation": payload.relation,
        "query": result.query,
        "resolved_word": result.resolved_word,
        "query_rhyme_ipa": result.query_rhyme_ipa,
        "has_same_rhyme": result.has_same_rhyme,
        "total_matching": result.total_matching,
        "candidates": [
            {
                "word": cand.word,
                "lemma": cand.lemma,
                "pos": cand.pos,
                "ipa": cand.ipa,
                "syllables": cand.syllables,
                "score": cand.score,
                "keeps_rhyme": cand.keeps_rhyme,
            }
            for cand in (result.candidates or [])
        ],
    }


@app.get("/api/definitions")
def definitions_endpoint(
    word: str,
    lemma: str | None = None,
    pos: str | None = None,
) -> dict:
    result = get_word_definition(word, lemma=lemma, pos=pos)
    return {
        "found": result.found,
        "word": result.word,
        "lookup_term": result.lookup_term,
        "resolved_title": result.resolved_title,
        "sections": [
            {
                "pos": sec.pos,
                "pos_key": sec.pos_key,
                "definitions": sec.definitions,
            }
            for sec in (result.sections or [])
        ],
        "source_url": result.source_url,
        "from_cache": result.from_cache,
        "offline": result.offline,
    }


@app.post("/api/definitions")
def definitions_context_endpoint(payload: DefinitionContextRequest) -> dict:
    display_word = payload.word
    lemma: str | None = None
    pos: str | None = None
    ipa: str | None = None

    if (
        payload.text
        and payload.line_number is not None
        and payload.char_offset is not None
    ):
        raw_lines = payload.text.split("\n")
        if 1 <= payload.line_number <= len(raw_lines):
            poem, _ = enrich_poem(payload.text)
            verse = next(
                (
                    v
                    for stanza in poem.stanzas
                    for v in stanza.verses
                    if v.line_number == payload.line_number
                ),
                None,
            )
            if verse is not None:
                located = _find_token_at_offset(
                    raw_lines[payload.line_number - 1],
                    verse,
                    payload.char_offset,
                )
                if located is not None:
                    tok = located[0]
                    display_word = tok.token
                    lemma = tok.lemma
                    pos = _POS_FR_LABELS.get(tok.pos)
                    ipa = _format_token_ipa(tok)

    result = get_word_definition(display_word, lemma=lemma, pos=pos)
    return {
        "found": result.found,
        "word": result.word,
        "lookup_term": result.lookup_term,
        "resolved_title": result.resolved_title,
        "sections": [
            {
                "pos": sec.pos,
                "pos_key": sec.pos_key,
                "definitions": sec.definitions,
            }
            for sec in (result.sections or [])
        ],
        "source_url": result.source_url,
        "from_cache": result.from_cache,
        "offline": result.offline,
        "ipa": ipa,
        "pos": pos,
    }


@app.post("/api/rhymes/search")
def rhyme_dict_endpoint(payload: RhymeDictRequest) -> dict:
    phon_override: str | None = None
    lemma_override: str | None = None

    if (
        payload.text
        and payload.line_number is not None
        and payload.char_offset is not None
    ):
        raw_lines = payload.text.split("\n")
        if 1 <= payload.line_number <= len(raw_lines):
            poem, _ = enrich_poem(payload.text)
            verse = next(
                (
                    v
                    for stanza in poem.stanzas
                    for v in stanza.verses
                    if v.line_number == payload.line_number
                ),
                None,
            )
            if verse is not None:
                located = _find_token_at_offset(
                    raw_lines[payload.line_number - 1],
                    verse,
                    payload.char_offset,
                )
                if located is not None:
                    tok = located[0]
                    if tok.best_prononciation is not None:
                        phon_override = tok.best_prononciation.phon
                    lemma_override = tok.lemma

    result = find_rhymes(
        payload.query,
        phon_override=phon_override,
        lemma_override=lemma_override,
        tolerant=payload.tolerant_rhymes,
        quality=payload.quality,
        gender=payload.gender,
        syllables=payload.syllables,
        syllables_min=payload.syllables_min,
        pos=payload.pos,
        offset=payload.offset,
        limit=payload.limit,
    )
    return {
        "found": result.found,
        "query": result.query,
        "mode": result.mode,
        "resolved_ipa": result.resolved_ipa,
        "rhyme_sound_ipa": result.rhyme_sound_ipa,
        "query_gender": (
            result.query_gender.value if result.query_gender is not None else None
        ),
        "counts_by_quality": result.counts_by_quality or {},
        "total_matching": result.total_matching,
        "filtered_total": result.filtered_total,
        "has_more": result.has_more,
        "candidates": [
            {
                "word": cand.word,
                "lemma": cand.lemma,
                "pos": cand.pos,
                "ipa": cand.ipa,
                "syllables": cand.syllables,
                "gender": cand.gender.value,
                "quality": cand.quality.value,
                "common_phonemes": cand.common_phonemes,
            }
            for cand in (result.candidates or [])
        ],
    }


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="127.0.0.1", port=8000)
