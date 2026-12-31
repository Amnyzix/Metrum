from functools import lru_cache
from parser import PoemParser
from pathlib import Path
from typing import Literal

from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from lexical_analyzer import analyze
from models import (
    GrammaticalCategory,
    LexicalAnalysis,
    Poem,
    RhymeGender,
    SyllableMode,
    Token,
)
from phonetic_engine import enrich_poem_phonetics, lexique_to_ipa
from prosody import count_verse_syllables
from rhyme_analyzer import analyze_rhymes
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
    for stanza in poem.stanzas:
        verses_out = []
        for verse in stanza.verses:
            syll_info = count_verse_syllables(verse, mode=syll_mode)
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
        "lexical": {
            "nb_tokens": lexical.nb_tokens,
            "nb_words": lexical.nb_words,
            "nb_distinct_words": lexical.nb_distinct_words,
            "nb_punctuation": lexical.nb_punctuation,
            "top_words": _top_freq(lexical.word_freq),
            "top_lemmas": _top_freq(lexical.lemma_freq),
        },
    }


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="127.0.0.1", port=8000)
