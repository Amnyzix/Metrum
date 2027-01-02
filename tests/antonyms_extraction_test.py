import gzip
import importlib.util
import json
from pathlib import Path

from metrum.core.parser import PoemParser
from metrum.core.phonetics import enrich_poem_phonetics
from metrum.core.tokenizer import tokenize_poem
from metrum.rewriting import (
    find_antonyms,
    find_antonyms_for_word,
    find_morphological_antonyms,
)

_SCRIPT_PATH = (
    Path(__file__).resolve().parents[1] / "scripts" / "extract_wiktionary_antonyms.py"
)


def _load_extractor():
    spec = importlib.util.spec_from_file_location(
        "extract_wiktionary_antonyms", _SCRIPT_PATH
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _build_verse(text: str):
    poem = PoemParser.parse(text)
    tokenize_poem(poem)
    enrich_poem_phonetics(poem)
    return poem.stanzas[0].verses[0]


def test_extract_wiktionary_antonyms_and_reload(tmp_path: Path):
    extractor = _load_extractor()
    dump_path = tmp_path / "fr-extract.jsonl.gz"
    out_path = tmp_path / "antonyms_wikt_fr.dat"

    records = [
        {
            "word": "accepter",
            "lang_code": "fr",
            "pos": "verb",
            "antonyms": [{"word": "refuser"}, {"word": "ne pas vouloir"}],
            "senses": [{"antonyms": [{"word": "rejeter"}]}],
        },
        {
            "word": "refuser",
            "lang_code": "fr",
            "pos": "verb",
            "senses": [{"antonyms": [{"word": "accepter"}]}],
        },
        {
            "word": "seul",
            "lang_code": "fr",
            "pos": "adj",
            "senses": [{"antonyms": [{"word": "accompagné"}]}],
        },
        {
            "word": "cher",
            "lang_code": "fr",
            "pos": "adj",
            "senses": [
                {"antonyms": [{"word": "abordable"}, {"word": "inexistantxyz"}]}
            ],
        },
        {
            "word": "good",
            "lang_code": "en",
            "pos": "adj",
            "antonyms": [{"word": "bad"}],
        },
    ]
    with gzip.open(dump_path, "wt", encoding="utf-8") as fh:
        for rec in records:
            fh.write(json.dumps(rec, ensure_ascii=False) + "\n")

    stats = extractor.extract_wiktionary_antonyms(dump_path, out_path, progress_every=0)
    assert stats["fr_entries"] == 4
    assert stats["unique_pairs"] == 4

    lines = [
        line
        for line in out_path.read_text(encoding="utf-8").splitlines()
        if line and not line.startswith("#")
    ]
    assert lines == [
        "abordable|cher|adjectif",
        "accepter|refuser|verbe",
        "accepter|rejeter|verbe",
        "accompagné|seul|adjectif",
    ]

    # Recharge directement dans find_antonyms_for_word
    res_acc = find_antonyms_for_word(
        "accepter", pos="verbe", wikt_antonyms_path=out_path, limit=15
    )
    assert res_acc.found is True
    assert {"refuser", "rejeter"}.issubset(
        {c.word.lower() for c in (res_acc.candidates or [])}
    )

    res_seul = find_antonyms_for_word(
        "seul", pos="adjectif", wikt_antonyms_path=out_path, limit=15
    )
    assert "accompagné" in {c.word.lower() for c in (res_seul.candidates or [])}

    res_cher = find_antonyms_for_word(
        "cher", pos="adjectif", wikt_antonyms_path=out_path, limit=15
    )
    assert "abordable" in {c.word.lower() for c in (res_cher.candidates or [])}

    # Mode contextuel avec POS filtré
    verse = _build_verse("Je veux accepter ton offre")
    ctx = find_antonyms(verse, token_index=3, wikt_antonyms_path=out_path, limit=15)
    assert {"refuser", "rejeter"}.issubset({c.word.lower() for c in ctx.candidates})


def test_morphological_antonyms_bidirectional_and_no_false_friends():
    expected_pairs = [
        ("possible", "impossible", "adjectif"),
        ("légal", "illégal", "adjectif"),
        ("réel", "irréel", "adjectif"),
        ("visible", "invisible", "adjectif"),
        ("espoir", "désespoir", "nom"),
        ("ordre", "désordre", "nom"),
        ("habiller", "déshabiller", "verbe"),
        ("heureux", "malheureux", "adjectif"),
        ("content", "mécontent", "adjectif"),
        ("aventure", "mésaventure", "nom"),
    ]
    for a, b, pos in expected_pairs:
        hits_a = find_morphological_antonyms(a, pos_filter=pos)
        hits_b = find_morphological_antonyms(b, pos_filter=pos)
        assert (b, pos) in hits_a, f"{a} -> {b} ({pos}) manquant: {hits_a}"
        assert (a, pos) in hits_b, f"{b} -> {a} ({pos}) manquant: {hits_b}"

    blocked_pairs = [
        ("former", "informer"),
        ("flammable", "inflammable"),
        ("pression", "impression"),
        ("meuble", "immeuble"),
        ("ange", "mésange"),
        ("nager", "ménager"),
        ("astre", "désastre"),
    ]
    for a, b in blocked_pairs:
        hits_a = {w for w, _ in find_morphological_antonyms(a)}
        hits_b = {w for w, _ in find_morphological_antonyms(b)}
        assert b not in hits_a, f"Faux ami {a} -> {b}"
        assert a not in hits_b, f"Faux ami {b} -> {a}"


def test_find_antonyms_integration_without_wikt_file(tmp_path: Path):
    missing_wikt = tmp_path / "absent.dat"

    for word, expected in (
        ("possible", "impossible"),
        ("impossible", "possible"),
        ("espoir", "désespoir"),
        ("heureux", "malheureux"),
    ):
        res = find_antonyms_for_word(
            word, wikt_antonyms_path=missing_wikt, limit=15
        )
        assert res.found is True
        assert expected in {c.word.lower() for c in (res.candidates or [])}

    facile = find_antonyms_for_word(
        "facile", pos="adjectif", wikt_antonyms_path=missing_wikt, limit=15
    )
    facile_words = {c.word.lower() for c in (facile.candidates or [])}
    assert "immense" not in facile_words
    assert "énorme" not in facile_words

    vieux = find_antonyms_for_word(
        "vieux", pos="adjectif", wikt_antonyms_path=missing_wikt, limit=15
    )
    vieux_words = {c.word.lower() for c in (vieux.candidates or [])}
    assert "garçon" not in vieux_words
    assert "page" not in vieux_words


def test_antonyms_no_polysemy_drift_on_two_hop_expansions(tmp_path: Path):
    wikt_path = tmp_path / "mini_wikt.dat"
    wikt_path.write_text(
        "\n".join(
            [
                "cher|donné|adjectif",
                "cher|économique|adjectif",
                "lent|rapide|adjectif",
                "long|rapide|adjectif",
                "aisé|difficile|adjectif",
                "aisé|compliqué|adjectif",
                "dégueulasse|propre|adjectif",
                "propre|sale|adjectif",
                "distinct|flou|adjectif",
                "distinct|indistinct|adjectif",
                "général|particulier|adjectif",
                "privé|public|adjectif",
            ]
        )
        + "\n",
        encoding="utf-8",
    )

    seul = find_antonyms_for_word(
        "seul", pos="adjectif", wikt_antonyms_path=wikt_path, limit=20
    )
    seul_words = {c.word.lower() for c in (seul.candidates or [])}
    assert not (
        seul_words & {"sale", "dégueulasse", "flou", "indistinct", "général", "public"}
    )

    cher = find_antonyms_for_word(
        "cher", pos="adjectif", wikt_antonyms_path=wikt_path, limit=20
    )
    cher_words = {c.word.lower() for c in (cher.candidates or [])}
    assert {"économique", "donné"}.issubset(cher_words)
    assert not (cher_words & {"entendu", "accepté", "conclu", "cédé"})

    rapide = find_antonyms_for_word(
        "rapide", pos="adjectif", wikt_antonyms_path=wikt_path, limit=20
    )
    rapide_words = {c.word.lower() for c in (rapide.candidates or [])}
    assert {"lent", "long"}.issubset(rapide_words)
    assert not (rapide_words & {"grand", "mince", "gauche", "fin"})

    facile = find_antonyms_for_word(
        "facile", pos="adjectif", wikt_antonyms_path=wikt_path, limit=20
    )
    facile_words = {c.word.lower() for c in (facile.candidates or [])}
    assert {"difficile", "compliqué"}.issubset(facile_words)
    assert not (facile_words & {"abominable", "sévère"})
