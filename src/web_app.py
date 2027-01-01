from functools import lru_cache
from parser import PoemParser
from pathlib import Path
from typing import Literal

from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from figures_analyzer import analyze_figures
from form_analyzer import analyze_form
from lexical_analyzer import analyze
from models import (
    GrammaticalCategory,
    IssueSeverity,
    LexicalAnalysis,
    Poem,
    RhymeGender,
    SyllableMode,
    Token,
    Verse,
)
from phonetic_engine import enrich_poem_phonetics, lexique_to_ipa
from prosody import count_verse_syllables
from rhyme_analyzer import analyze_rhymes, extract_rhyme_sound
from synonym_engine import find_synonyms
from tokenizer import tokenize_poem

BASE_DIR = Path(__file__).resolve().parent
STATIC_DIR = BASE_DIR / "web" / "static"

app = FastAPI(title="metrum")
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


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


class SynonymsRequest(BaseModel):
    text: str
    line_number: int
    char_offset: int
    syllable_mode: Literal["metric", "oral"] = "metric"
    tolerant_rhymes: bool = True
    target_verse_syllables: int | None = None
    require_same_rhyme: bool = False
    limit: int = 30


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


@lru_cache(maxsize=32)
def _analyze_enriched_poem(source_text: str) -> tuple[Poem, LexicalAnalysis]:
    poem = PoemParser.parse(source_text)
    tokenize_poem(poem)
    enrich_poem_phonetics(poem)
    all_tokens = [
        token
        for stanza in poem.stanzas
        for verse in stanza.verses
        for token in verse.tokens
    ]
    lexical = analyze(all_tokens)
    return poem, lexical


def _format_token_ipa(token: Token) -> str:
    if not token.prononciations:
        return f"[{token.token}?]"
    if len(token.prononciations) == 1:
        return lexique_to_ipa(token.prononciations[0].phon)
    return "/".join(lexique_to_ipa(pron.phon) for pron in token.prononciations)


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
    poem, lexical = _analyze_enriched_poem(payload.text)
    syll_mode = SyllableMode(payload.syllable_mode)
    rhymes = analyze_rhymes(poem, tolerant=payload.tolerant_rhymes)
    rhyme_by_verse = {vr.verse_index: vr for vr in rhymes.verse_rhymes}

    stanzas_out = []
    verse_syllables_list = []
    for stanza in poem.stanzas:
        verses_out = []
        for verse in stanza.verses:
            syll_info = count_verse_syllables(verse, mode=syll_mode)
            verse_syllables_list.append(syll_info)
            vr = rhyme_by_verse.get(verse.index)
            non_punct = [
                tok for tok in verse.tokens if tok.pos != GrammaticalCategory.PUNCT
            ]
            ipa = " ".join(_format_token_ipa(tok) for tok in non_punct)
            has_ambiguous = any(len(tok.prononciations) > 1 for tok in non_punct)
            verses_out.append(
                {
                    "index": verse.index,
                    "line_number": verse.line_number,
                    "text": verse.text,
                    "nb_syll": syll_info.nb_syll,
                    "nb_unknown": syll_info.nb_unknown,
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

    form_analysis = analyze_form(
        poem,
        rhymes,
        verse_syllables_list,
        target_form=payload.target_form,
        target_meter=payload.target_meter,
    )
    figures_analysis = analyze_figures(poem, tolerant=payload.tolerant_rhymes)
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
            "issues": [
                {
                    "category": issue.category.value,
                    "severity": issue.severity.value,
                    "message": issue.message,
                    "stanza_index": issue.stanza_index,
                    "verse_index": issue.verse_index,
                    "line_number": issue.line_number,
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
        },
    }


@app.post("/api/synonyms")
def synonyms_endpoint(payload: SynonymsRequest) -> dict:
    raw_lines = payload.text.split("\n")
    if payload.line_number < 1 or payload.line_number > len(raw_lines):
        return {"found": False, "candidates": []}

    poem, _ = _analyze_enriched_poem(payload.text)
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


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="127.0.0.1", port=8000)
