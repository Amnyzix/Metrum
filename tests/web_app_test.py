from fastapi.testclient import TestClient

from metrum.web.app import app

client = TestClient(app)

CORRESPONDANCES = (
    "La Nature est un temple où de vivants piliers\n"
    "Laissent parfois sortir de confuses paroles ;\n"
    "L'homme y passe à travers des forêts de symboles\n"
    "Qui l'observent avec des regards familiers."
)


def test_health_endpoint():
    response = client.get("/api/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_index_serves_html():
    response = client.get("/")
    assert response.status_code == 200
    assert "no-cache" in response.headers.get("cache-control", "")
    assert "metrum" in response.text
    assert "/static/app.js" in response.text
    static_js = client.get("/static/app.js")
    assert static_js.status_code == 200
    assert "no-cache" in static_js.headers.get("cache-control", "")
    assert "editor-scroll" in response.text
    assert "editor-grid" in response.text
    assert "gutter-content" in response.text
    assert "backdrop-content" in response.text
    assert "margin-content" in response.text
    assert 'data-tab="rhymes"' in response.text
    assert 'data-tab="form"' in response.text
    assert 'data-tab="figures"' in response.text
    assert 'data-tab="lexical"' in response.text
    assert 'data-tab="atmosphere"' in response.text
    assert "atmosphere-card" in response.text
    assert 'data-tab="synonyms"' not in response.text
    assert 'data-tab="rhyme-dict"' not in response.text
    assert "rewrite-menu-btn" in response.text
    assert "rewrite-popover" in response.text
    assert "settings-btn" in response.text
    assert "settings-popover" in response.text
    assert "toggle-ipa" in response.text
    assert "open-synonyms-btn" in response.text
    assert "open-antonyms-btn" in response.text
    assert "open-lexical-field-btn" in response.text
    assert "open-rhyme-dict-btn" in response.text
    assert "Synonymes" in response.text
    assert "Antonymes" in response.text
    assert "Champ lexical" in response.text
    assert "Rimes" in response.text
    assert "Rimeur" not in response.text
    assert "Synonymes…" not in response.text
    assert "Trouver des rimes" not in response.text
    assert "ctx-synonyms-btn" in response.text
    assert "ctx-antonyms-btn" in response.text
    assert "ctx-lexical-field-btn" in response.text
    assert "ctx-rhymes-btn" in response.text
    assert "ctx-definition-btn" in response.text
    assert "rhyme-dict-panel" in response.text
    assert "rhyme-dict-input" in response.text
    assert "form-card" in response.text
    assert "figures-card" in response.text
    assert "figures-list" in response.text
    assert "target-form-select" in response.text
    assert "target-meter-select" in response.text
    assert "context-menu" in response.text
    assert "synonyms-panel" in response.text
    assert "synonyms-back-btn" in response.text
    assert "syn-free-rhyme-filter" in response.text
    assert "syn-relation-switch" not in response.text
    assert "lex-fields-list" in response.text
    assert "def-popover" in response.text
    assert "Syllabes" in response.text
    assert "Rimes" in response.text
    assert "status-text" not in response.text
    assert "ipa-card" not in response.text
    assert "samples-btn" not in response.text


def test_analyze_empty_text():
    response = client.post("/api/analyze", json={"text": ""})
    assert response.status_code == 200
    data = response.json()
    assert data["stanzas"] == []
    assert data["rhymes"]["scheme"] == ""
    assert data["rhymes"]["groups"] == []
    assert data["lexical"]["nb_tokens"] == 0


def test_analyze_metric_vs_oral_and_line_numbers():
    poem = "Les feuilles tombent\nLa nuit est longue\n\nUne farandole"
    res_metric = client.post(
        "/api/analyze",
        json={"text": poem, "syllable_mode": "metric"},
    )
    res_oral = client.post(
        "/api/analyze",
        json={"text": poem, "syllable_mode": "oral"},
    )
    assert res_metric.status_code == 200
    assert res_oral.status_code == 200

    data_m = res_metric.json()
    data_o = res_oral.json()

    # Check exact line numbers across blank line
    assert [v["line_number"] for v in data_m["stanzas"][0]["verses"]] == [1, 2]
    assert [v["line_number"] for v in data_m["stanzas"][1]["verses"]] == [4]

    # Metric vs oral syllable difference on "Les feuilles tombent" (4 vs 3)
    assert data_m["stanzas"][0]["verses"][0]["nb_syll"] == 4
    assert data_o["stanzas"][0]["verses"][0]["nb_syll"] == 3


def test_analyze_correspondances_rhymes_and_lexical():
    response = client.post(
        "/api/analyze",
        json={
            "text": CORRESPONDANCES,
            "title": "Correspondances",
            "syllable_mode": "metric",
            "tolerant_rhymes": True,
        },
    )
    assert response.status_code == 200
    data = response.json()
    assert data["title"] == "Correspondances"
    assert data["rhymes"]["scheme"] == "ABBA"
    assert data["rhymes"]["stanza_patterns"] == ["embrassées"]
    assert all(v["nb_syll"] == 12 for v in data["stanzas"][0]["verses"])
    assert data["lexical"]["nb_tokens"] > 0
    assert data["lexical"]["top_words"]


def test_analyze_tolerant_vs_strict_rhymes():
    poem = "Une farandole\nUn petit rôle"
    res_tol = client.post(
        "/api/analyze",
        json={"text": poem, "tolerant_rhymes": True},
    )
    res_strict = client.post(
        "/api/analyze",
        json={"text": poem, "tolerant_rhymes": False},
    )
    assert res_tol.status_code == 200
    assert res_strict.status_code == 200
    assert res_tol.json()["rhymes"]["scheme"] == "AA"
    assert res_strict.json()["rhymes"]["scheme"] == "--"


def test_synonyms_endpoint_with_syllable_filter():
    verse = "Une sombre forêt où la nuit se repose"
    res_all = client.post(
        "/api/synonyms",
        json={
            "text": verse,
            "line_number": 1,
            "char_offset": 5,
            "syllable_mode": "metric",
        },
    )
    assert res_all.status_code == 200
    data_all = res_all.json()
    assert data_all["found"] is True
    assert data_all["original_word"] == "sombre"
    assert data_all["replace_start"] == 4
    assert data_all["replace_end"] == 10
    assert data_all["original_verse_syllables"] == 12
    assert data_all["is_verse_end"] is False
    assert data_all["pos"] == "adjectif"
    assert 12 in data_all["available_verse_syllables"]
    assert data_all["candidates"]

    res_12 = client.post(
        "/api/synonyms",
        json={
            "text": verse,
            "line_number": 1,
            "char_offset": 5,
            "syllable_mode": "metric",
            "target_verse_syllables": 12,
        },
    )
    assert res_12.status_code == 200
    data_12 = res_12.json()
    assert data_12["found"] is True
    assert data_12["candidates"]
    assert all(cand["verse_syllables"] == 12 for cand in data_12["candidates"])


def test_synonyms_endpoint_verse_end_and_missing_line():
    poem = "Une sombre forêt où la nuit se repose\nEt le calme descend."
    res_end = client.post(
        "/api/synonyms",
        json={
            "text": poem,
            "line_number": 1,
            "char_offset": 35,
            "syllable_mode": "metric",
            "tolerant_rhymes": True,
        },
    )
    assert res_end.status_code == 200
    data_end = res_end.json()
    assert data_end["found"] is True
    assert data_end["original_word"] == "repose"
    assert data_end["is_verse_end"] is True
    assert data_end["original_rhyme_ipa"] is not None
    assert isinstance(data_end["has_same_rhyme"], bool)

    res_same_rhyme = client.post(
        "/api/synonyms",
        json={
            "text": poem,
            "line_number": 1,
            "char_offset": 35,
            "syllable_mode": "metric",
            "require_same_rhyme": True,
        },
    )
    assert res_same_rhyme.status_code == 200
    data_same = res_same_rhyme.json()
    assert data_same["found"] is True
    assert all(cand["keeps_rhyme"] is True for cand in data_same["candidates"])

    res_missing = client.post(
        "/api/synonyms",
        json={"text": poem, "line_number": 99, "char_offset": 0},
    )
    assert res_missing.status_code == 200
    assert res_missing.json() == {"found": False, "candidates": []}

    res_blank = client.post(
        "/api/synonyms",
        json={"text": f"{poem}\n\nEncore un vers", "line_number": 3, "char_offset": 0},
    )
    assert res_blank.status_code == 200
    assert res_blank.json() == {"found": False, "candidates": []}


def test_analyze_with_target_form_and_meter():
    res = client.post(
        "/api/analyze",
        json={
            "text": CORRESPONDANCES,
            "syllable_mode": "metric",
            "target_form": "sonnet",
            "target_meter": 12,
        },
    )
    assert res.status_code == 200
    form = res.json()["form"]
    assert form["detected_form_id"] == "quatrains"
    assert form["target_form"] == "sonnet"
    assert form["target_meter"] == 12
    assert form["is_active_target"] is True
    assert form["is_valid"] is False
    assert form["error_count"] >= 1
    assert any(issue["category"] == "structure" for issue in form["issues"])
    assert form["expected_syllables_by_line"] == {"1": 12, "2": 12, "3": 12, "4": 12}

    res_quatrain = client.post(
        "/api/analyze",
        json={
            "text": CORRESPONDANCES,
            "syllable_mode": "metric",
            "target_form": "quatrains",
            "target_meter": 12,
        },
    )
    assert res_quatrain.status_code == 200
    q_form = res_quatrain.json()["form"]
    assert q_form["is_valid"] is True
    assert q_form["error_count"] == 0


def test_analyze_includes_figures_of_style():
    poem = (
        "Vaste comme la nuit et comme la clarté,\n"
        "Comme l'ambre, le musc, le benjoin et l'encens."
    )
    res = client.post("/api/analyze", json={"text": poem})
    assert res.status_code == 200
    figures = res.json()["figures"]
    assert figures["total"] >= 3
    assert set(figures["counts_by_category"]) == {"sound", "repetition", "imagery"}
    types = {item["figure_type"] for item in figures["items"]}
    assert {"simile", "antithesis", "enumeration"}.issubset(types)
    for item in figures["items"]:
        assert isinstance(item["spans"], list) and item["spans"]
        for sp in item["spans"]:
            assert {"line_number", "start", "end"} == set(sp.keys())
            assert sp["end"] > sp["start"]


def test_rhyme_dict_endpoint_word_suffix_and_filters():
    res_word = client.post(
        "/api/rhymes/search",
        json={"query": "chanson", "quality": "riche", "limit": 20},
    )
    assert res_word.status_code == 200
    data = res_word.json()
    assert data["found"] is True
    assert data["mode"] == "word"
    assert data["rhyme_sound_ipa"] == "ɔ̃"
    assert data["candidates"]
    assert all(c["quality"] == "riche" for c in data["candidates"])

    res_suffix = client.post(
        "/api/rhymes/search",
        json={"query": "-oir", "syllables": 1, "limit": 20},
    )
    assert res_suffix.status_code == 200
    s_data = res_suffix.json()
    assert s_data["found"] is True
    assert s_data["mode"] == "suffix"
    assert s_data["resolved_ipa"] == "waʁ"
    assert s_data["candidates"]
    assert all(c["syllables"] == 1 for c in s_data["candidates"])

    res_ctx = client.post(
        "/api/rhymes/search",
        json={
            "query": "fils",
            "text": "Les fils de laine tombent",
            "line_number": 1,
            "char_offset": 5,
            "limit": 10,
        },
    )
    assert res_ctx.status_code == 200
    assert res_ctx.json()["found"] is True

    page1 = client.post(
        "/api/rhymes/search",
        json={"query": "chanson", "offset": 0, "limit": 20},
    ).json()
    page2 = client.post(
        "/api/rhymes/search",
        json={"query": "chanson", "offset": 20, "limit": 20},
    ).json()
    assert page1["has_more"] is True
    assert page1["filtered_total"] == page2["filtered_total"]
    w1 = {c["word"].lower() for c in page1["candidates"]}
    w2 = {c["word"].lower() for c in page2["candidates"]}
    assert w1.isdisjoint(w2)


def test_synonyms_search_free_endpoint():
    res = client.post(
        "/api/synonyms/search",
        json={"query": "lumière", "pos": "nom", "limit": 20},
    )
    assert res.status_code == 200
    data = res.json()
    assert data["found"] is True
    assert data["query_rhyme_ipa"] is not None
    assert isinstance(data["has_same_rhyme"], bool)
    assert data["total_matching"] >= len(data["candidates"]) > 0
    assert all(c["pos"] == "nom" for c in data["candidates"])

    res_rhyme = client.post(
        "/api/synonyms/search",
        json={
            "query": "douleur",
            "require_same_rhyme": True,
            "tolerant_rhymes": True,
            "limit": 20,
        },
    )
    assert res_rhyme.status_code == 200
    r_data = res_rhyme.json()
    assert r_data["found"] is True
    assert r_data["has_same_rhyme"] is True
    assert r_data["candidates"]
    assert all(c["keeps_rhyme"] is True for c in r_data["candidates"])


def test_definitions_endpoint(monkeypatch):
    from metrum.rewriting.models import DefinitionResult, DefinitionSection

    def fake_get_definition(word: str, *, lemma=None, pos=None):
        return DefinitionResult(
            found=True,
            word=word,
            lookup_term=lemma or word,
            resolved_title=lemma or word,
            sections=[
                DefinitionSection(
                    pos="Verbe",
                    pos_key="verbe",
                    definitions=["Mettre à l'abri."],
                )
            ],
            source_url="https://fr.wiktionary.org/wiki/abriter",
            from_cache=True,
            offline=False,
        )

    monkeypatch.setattr("metrum.web.app.get_word_definition", fake_get_definition)
    res = client.get(
        "/api/definitions",
        params={"word": "abritais", "lemma": "abriter", "pos": "verbe"},
    )
    assert res.status_code == 200
    data = res.json()
    assert data["found"] is True
    assert data["word"] == "abritais"
    assert data["lookup_term"] == "abriter"
    assert data["from_cache"] is True
    assert data["offline"] is False
    assert data["source_url"] == "https://fr.wiktionary.org/wiki/abriter"
    assert data["sections"] == [
        {"pos": "Verbe", "pos_key": "verbe", "definitions": ["Mettre à l'abri."]}
    ]


def test_analyze_estimates_out_of_lexicon_words():
    poem = (
        "Où l'amour triomphe\n"
        "Où fleurissent les étoiles du romphes"
    )
    res = client.post("/api/analyze", json={"text": poem, "syllable_mode": "metric"})
    assert res.status_code == 200
    data = res.json()
    verses = data["stanzas"][0]["verses"]
    assert verses[0]["nb_unknown"] == 0
    assert verses[1]["nb_unknown"] == 0
    assert verses[1]["nb_estimated"] >= 1
    assert verses[1]["has_estimated"] is True
    assert "~" in verses[1]["ipa"]
    assert "[romphes?]" not in verses[1]["ipa"]
    assert data["rhymes"]["scheme"] == "AA"


def test_definitions_context_endpoint(monkeypatch):
    from metrum.rewriting.models import DefinitionResult, DefinitionSection

    captured: list[tuple[str, str | None, str | None]] = []

    def fake_get_definition(word: str, *, lemma=None, pos=None):
        captured.append((word, lemma, pos))
        return DefinitionResult(
            found=True,
            word=word,
            lookup_term=lemma or word,
            resolved_title=lemma or word,
            sections=[
                DefinitionSection(
                    pos="Nom commun",
                    pos_key="nom",
                    definitions=["Brin long et fin."],
                )
            ],
            source_url="https://fr.wiktionary.org/wiki/fil",
            from_cache=False,
            offline=False,
        )

    monkeypatch.setattr("metrum.web.app.get_word_definition", fake_get_definition)

    res_ctx = client.post(
        "/api/definitions",
        json={
            "word": "chantaient",
            "text": "Les oiseaux chantaient doucement.",
            "line_number": 1,
            "char_offset": 14,
        },
    )
    assert res_ctx.status_code == 200
    data_ctx = res_ctx.json()
    assert captured[-1] == ("chantaient", "chanter", "verbe")
    assert data_ctx["ipa"] == "ʃɑ̃tɛ"
    assert data_ctx["pos"] == "verbe"
    assert data_ctx["lookup_term"] == "chanter"

    res_plain = client.post("/api/definitions", json={"word": "sombre"})
    assert res_plain.status_code == 200
    data_plain = res_plain.json()
    assert captured[-1] == ("sombre", None, None)
    assert data_plain["ipa"] is None
    assert data_plain["pos"] is None


def test_analyze_detects_hiatus_in_metric_mode_only():
    poem = "Tu as vu le jour"
    res_metric = client.post(
        "/api/analyze",
        json={"text": poem, "syllable_mode": "metric", "target_meter": 5},
    )
    res_oral = client.post(
        "/api/analyze",
        json={"text": poem, "syllable_mode": "oral", "target_meter": 5},
    )
    assert res_metric.status_code == 200
    assert res_oral.status_code == 200

    form_m = res_metric.json()["form"]
    form_o = res_oral.json()["form"]
    assert len(form_m["hiatuses"]) == 1
    h = form_m["hiatuses"][0]
    assert poem[h["start"] : h["end"]] == "Tu as"
    assert any(
        i["category"] == "hiatus" and i["severity"] == "warning"
        for i in form_m["issues"]
    )
    assert form_o["hiatuses"] == []
    assert not any(i["category"] == "hiatus" for i in form_o["issues"])


def test_analyze_lexical_fields_and_relation_endpoints():
    poem = (
        "Le violon pleure une douce mélodie,\n"
        "La harpe répond en accords argentés,\n"
        "Les notes s'envolent en symphonie\n"
        "Sur un rythme lent de chants enchantés."
    )
    res = client.post("/api/analyze", json={"text": poem})
    assert res.status_code == 200
    fields = res.json()["lexical"]["lexical_fields"]
    assert fields
    assert isinstance(fields[0]["spans"], list) and fields[0]["spans"]

    ant = client.post(
        "/api/synonyms/search",
        json={"query": "lumière", "relation": "antonyms", "pos": "nom", "limit": 15},
    )
    assert ant.status_code == 200
    ant_data = ant.json()
    assert ant_data["found"] is True
    assert ant_data["relation"] == "antonyms"
    assert {c["word"].lower() for c in ant_data["candidates"]} & {
        "ombre",
        "obscurité",
        "nuit",
    }

    lf = client.post(
        "/api/synonyms/search",
        json={"query": "mer", "relation": "lexical_field", "pos": "nom", "limit": 15},
    )
    assert lf.status_code == 200
    lf_data = lf.json()
    assert lf_data["found"] is True
    assert lf_data["relation"] == "lexical_field"
    assert {c["word"].lower() for c in lf_data["candidates"]} & {
        "océan",
        "vague",
        "navire",
        "rivage",
        "marée",
        "plage",
    }

    ctx_ant = client.post(
        "/api/synonyms",
        json={
            "text": "Dans la lumière du matin",
            "line_number": 1,
            "char_offset": 9,
            "relation": "antonyms",
        },
    )
    assert ctx_ant.status_code == 200
    ctx_data = ctx_ant.json()
    assert ctx_data["found"] is True
    assert ctx_data["relation"] == "antonyms"
    assert ctx_data["candidates"]

    ctx_lf = client.post(
        "/api/synonyms",
        json={
            "text": "La mer chante doucement",
            "line_number": 1,
            "char_offset": 4,
            "relation": "lexical_field",
        },
    )
    assert ctx_lf.status_code == 200
    ctx_lf_data = ctx_lf.json()
    assert ctx_lf_data["found"] is True
    assert ctx_lf_data["relation"] == "lexical_field"
    assert ctx_lf_data["candidates"]


def test_analyze_includes_caesuras_and_warnings():
    poem = (
        "La Nature est un temple où de vivants piliers\n"
        "Il regarde la merveilleuse aurore d'or\n"
        "Sur le vieux pont de bois chante le vent"
    )
    res_metric = client.post(
        "/api/analyze",
        json={"text": poem, "syllable_mode": "metric", "target_meter": 12},
    )
    res_oral = client.post(
        "/api/analyze",
        json={"text": poem, "syllable_mode": "oral", "target_meter": 12},
    )
    assert res_metric.status_code == 200
    assert res_oral.status_code == 200

    form_m = res_metric.json()["form"]
    form_o = res_oral.json()["form"]
    caesuras = form_m["caesuras"]
    assert len(caesuras) == 3
    assert caesuras[0]["meter"] == 12 and caesuras[0]["is_valid"] is True
    assert caesuras[1]["meter"] == 12 and caesuras[1]["status"] == "mid_word"
    assert caesuras[1]["message"] is not None
    assert caesuras[2]["meter"] == 10 and caesuras[2]["is_valid"] is True
    assert any(
        i["category"] == "caesura" and i["severity"] == "warning"
        for i in form_m["issues"]
    )
    assert form_o["caesuras"] == []


def test_analyze_dieresis_candidates_and_override():
    poem = "Dans une passion qui dévore mon âme"
    res_def = client.post(
        "/api/analyze",
        json={"text": poem, "syllable_mode": "metric", "target_meter": 12},
    )
    assert res_def.status_code == 200
    d_def = res_def.json()
    v_def = d_def["stanzas"][0]["verses"][0]
    assert v_def["nb_syll"] == 11
    assert "pasjɔ̃" in v_def["ipa"]
    cands = d_def["form"]["dieresis_candidates"]
    assert len(cands) == 1
    assert cands[0]["word"] == "passion"
    assert cands[0]["default_mode"] == "syneresis"
    assert cands[0]["active_mode"] == "syneresis"
    assert cands[0]["default_syllables"] == 2
    assert cands[0]["alt_syllables"] == 3

    res_ov = client.post(
        "/api/analyze",
        json={
            "text": poem,
            "syllable_mode": "metric",
            "target_meter": 12,
            "dieresis_overrides": {"passion": "dieresis"},
        },
    )
    assert res_ov.status_code == 200
    d_ov = res_ov.json()
    v_ov = d_ov["stanzas"][0]["verses"][0]
    assert v_ov["nb_syll"] == 12
    assert "pasiɔ̃" in v_ov["ipa"]
    assert d_ov["form"]["dieresis_candidates"][0]["is_overridden"] is True
    assert d_ov["form"]["caesuras"][0]["is_valid"] is True
    assert d_ov["form"]["caesuras"][0]["word"] == "passion"


def test_analyze_includes_atmosphere_block():
    poem = (
        "Demain, dès l'aube, à l'heure où blanchit la campagne,\n"
        "Je partirai. Vois-tu, je sais que tu m'attends.\n\n"
        "Seul, inconnu, le dos courbé, les mains croisées,\n"
        "Triste, et le jour pour moi sera comme la nuit."
    )
    res = client.post("/api/analyze", json={"text": poem})
    assert res.status_code == 200
    atmo = res.json()["atmosphere"]
    assert atmo["summary"]
    assert atmo["voice"]["stance_label"] == "Intime (je → tu)"
    assert len(atmo["valence_arc"]) == 2
    assert len(atmo["stanza_progression"]) == 2
    assert atmo["sound_sense"]["status"] in ("aligned", "contrast", "neutral")
    assert atmo["sound_sense"]["detail"]
    assert atmo["musicality"]["nasal_label"] in (
        "Peu nasal",
        "Modéré",
        "Très résonant",
    )
    assert len(atmo["breath"]["syllable_profile"]) == 4
    assert "fluidity_balance" in atmo["musicality"]
