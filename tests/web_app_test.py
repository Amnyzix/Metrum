from fastapi.testclient import TestClient

from web_app import app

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
    assert 'data-tab="lexical"' in response.text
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
