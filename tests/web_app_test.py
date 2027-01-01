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
    assert "metrum" in response.text
    assert "/static/app.js" in response.text
    assert "editor-scroll" in response.text
    assert "editor-grid" in response.text
    assert "gutter-content" in response.text
    assert "backdrop-content" in response.text
    assert "margin-content" in response.text
    assert 'data-tab="rhymes"' in response.text
    assert 'data-tab="form"' in response.text
    assert 'data-tab="figures"' in response.text
    assert 'data-tab="lexical"' in response.text
    assert 'data-tab="synonyms"' not in response.text
    assert "form-card" in response.text
    assert "figures-card" in response.text
    assert "figures-list" in response.text
    assert "target-form-select" in response.text
    assert "target-meter-select" in response.text
    assert "context-menu" in response.text
    assert "synonyms-panel" in response.text
    assert "synonyms-back-btn" in response.text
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
