import urllib.error

from metrum.rewriting.definitions import (
    get_word_definition,
    parse_wiktionary_fr_html,
)

MODERN_WIKTIONARY_HTML = """
<div class="mw-parser-output">
  <div class="mw-heading mw-heading2">
    <h2 id="Français">Français</h2>
    <span class="mw-editsection">[<a href="#">modifier</a>]</span>
  </div>
  <div class="mw-heading mw-heading3">
    <h3 id="Étymologie">Étymologie</h3>
  </div>
  <p>Du latin <i>umbra</i>.</p>
  <div class="mw-heading mw-heading3">
    <h3 id="Nom_commun">Nom commun 1</h3>
  </div>
  <ol>
    <li><i>(Poétique)</i> Zone obscure créée par <i>l’</i><a>absence</a> de lumière.
      <ul><li><i>Une grande ombre couvre le vallon.</i></li></ul>
    </li>
    <li>Silhouette ou figure indistincte<sup><a href="#cite_note-1">[1]</a></sup>.
      <dl><dd>Exemple imbriqué à ignorer.</dd></dl>
    </li>
  </ol>
  <div class="mw-heading mw-heading3">
    <h3 id="Adjectif">Adjectif</h3>
  </div>
  <ol>
    <li><i>(Rare)</i> Qui est plongé dans l'obscurité.</li>
  </ol>
  <div class="mw-heading mw-heading3">
    <h3 id="Synonymes">Synonymes</h3>
  </div>
  <ul><li>pénombre</li></ul>
  <div class="mw-heading mw-heading2">
    <h2 id="Anglais">Anglais</h2>
  </div>
  <div class="mw-heading mw-heading3">
    <h3 id="Nom_commun_2">Nom commun</h3>
  </div>
  <ol><li>Définition anglaise à ignorer.</li></ol>
</div>
"""

LEGACY_WIKTIONARY_HTML = """
<div class="mw-parser-output">
  <h2><span class="mw-headline" id="Français">Français</span>
    <span class="mw-editsection">[modifier le wikicode]</span>
  </h2>
  <h4><span class="mw-headline" id="Verbe">Verbe</span></h4>
  <ol>
    <li><i>(Littéraire)</i> Protéger, mettre à l’abri<span
      class="reference">[1]</span>.</li>
  </ol>
</div>
"""

INFLECTED_ONLY_HTML = """
<div class="mw-parser-output">
  <h2 id="Français">Français</h2>
  <h3 id="Forme_de_verbe">Forme de verbe</h3>
  <ol>
    <li><i>Première personne du singulier de l’imparfait de</i> abriter.</li>
  </ol>
</div>
"""


def test_parse_modern_wiktionary_html():
    sections = parse_wiktionary_fr_html(MODERN_WIKTIONARY_HTML)
    assert [sec.pos_key for sec in sections] == ["nom", "adjectif"]
    assert sections[0].pos == "Nom commun"
    assert sections[0].definitions == [
        "(Poétique) Zone obscure créée par l’absence de lumière.",
        "Silhouette ou figure indistincte.",
    ]
    assert sections[1].pos == "Adjectif"
    assert sections[1].definitions == ["(Rare) Qui est plongé dans l'obscurité."]


def test_parse_legacy_and_h4_wiktionary_html():
    sections = parse_wiktionary_fr_html(LEGACY_WIKTIONARY_HTML)
    assert len(sections) == 1
    assert sections[0].pos == "Verbe"
    assert sections[0].pos_key == "verbe"
    assert sections[0].definitions == ["(Littéraire) Protéger, mettre à l’abri."]


def test_parse_inflected_form_fallback():
    sections = parse_wiktionary_fr_html(INFLECTED_ONLY_HTML)
    assert len(sections) == 1
    assert sections[0].pos == "Forme de verbe"
    assert sections[0].pos_key == "autre"
    assert "abriter" in sections[0].definitions[0]


def test_get_word_definition_lemma_priority_pos_sort_and_cache(tmp_path):
    cache_path = tmp_path / "definitions_cache.sqlite"
    calls: list[str] = []

    def fake_fetcher(term: str):
        calls.append(term)
        if term == "ombre":
            return "ombre", MODERN_WIKTIONARY_HTML
        return None, None

    first = get_word_definition(
        "ombres",
        lemma="ombre",
        pos="adjectif",
        cache_path=cache_path,
        fetcher=fake_fetcher,
    )
    assert first.found is True
    assert first.from_cache is False
    assert first.offline is False
    assert first.lookup_term == "ombre"
    assert first.source_url == "https://fr.wiktionary.org/wiki/ombre"
    assert [sec.pos_key for sec in (first.sections or [])] == ["adjectif", "nom"]
    assert calls == ["ombre"]

    second = get_word_definition(
        "ombres",
        lemma="ombre",
        pos="nom",
        cache_path=cache_path,
        fetcher=fake_fetcher,
    )
    assert second.found is True
    assert second.from_cache is True
    assert [sec.pos_key for sec in (second.sections or [])] == ["nom", "adjectif"]
    assert calls == ["ombre"]


def test_get_word_definition_falls_back_to_word_when_lemma_missing(tmp_path):
    cache_path = tmp_path / "definitions_cache.sqlite"
    calls: list[str] = []

    def fake_fetcher(term: str):
        calls.append(term)
        if term == "abritais":
            return "abritais", INFLECTED_ONLY_HTML
        return None, None

    res = get_word_definition(
        "abritais",
        lemma="abriter_absent",
        pos="verbe",
        cache_path=cache_path,
        fetcher=fake_fetcher,
    )
    assert res.found is True
    assert res.lookup_term == "abritais"
    assert calls == ["abriter_absent", "abritais"]


def test_get_word_definition_network_error_not_cached(tmp_path):
    cache_path = tmp_path / "definitions_cache.sqlite"
    attempts = 0

    def flaky_fetcher(term: str):
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            raise urllib.error.URLError("offline")
        return term, LEGACY_WIKTIONARY_HTML

    first = get_word_definition(
        "abriter", cache_path=cache_path, fetcher=flaky_fetcher
    )
    assert first.found is False
    assert first.offline is True

    second = get_word_definition(
        "abriter", cache_path=cache_path, fetcher=flaky_fetcher
    )
    assert second.found is True
    assert second.offline is False
    assert second.from_cache is False
    assert attempts == 2


def test_parse_proper_noun_prenom_and_nom_de_famille():
    html = """
    <div class="mw-parser-output">
      <h2 id="Français">Français</h2>
      <h3 id="Prénom">Prénom</h3>
      <ol><li>Prénom féminin d’origine grecque.</li></ol>
      <h3 id="Nom_de_famille">Nom de famille</h3>
      <ol><li>Nom de famille français.</li></ol>
    </div>
    """
    sections = parse_wiktionary_fr_html(html)
    assert [sec.pos for sec in sections] == ["Prénom", "Nom de famille"]
    assert all(sec.pos_key == "nom" for sec in sections)


def test_get_word_definition_case_variants_for_proper_nouns(tmp_path):
    cache_path = tmp_path / "definitions_cache.sqlite"
    neptune_html = """
    <div class="mw-parser-output">
      <h2 id="Français">Français</h2>
      <h3 id="Nom_propre">Nom propre</h3>
      <ol><li>Dieu romain de la mer et des eaux.</li></ol>
    </div>
    """
    calls: list[str] = []

    def fake_fetcher(term: str):
        calls.append(term)
        if term == "Neptune":
            return "Neptune", neptune_html
        if term == "sombre":
            return "sombre", MODERN_WIKTIONARY_HTML
        return None, None

    # Nom propre étiqueté PROPN : essaie "Neptune" en premier.
    res_propn = get_word_definition(
        "Neptune",
        lemma="Neptune",
        pos="nom propre",
        cache_path=cache_path,
        fetcher=fake_fetcher,
    )
    assert res_propn.found is True
    assert res_propn.lookup_term == "Neptune"
    assert res_propn.resolved_title == "Neptune"
    assert calls == ["Neptune"]

    # Minuscule sans pos : essaie "neptune", puis retombe sur "Neptune".
    calls.clear()
    res_lower = get_word_definition(
        "neptune",
        cache_path=cache_path,
        fetcher=fake_fetcher,
    )
    assert res_lower.found is True
    assert res_lower.lookup_term == "Neptune"
    assert res_lower.from_cache is True
    assert calls == ["neptune"]

    # Mot commun capitalisé en début de vers : essaie "sombre" en premier (1 appel).
    calls.clear()
    res_common = get_word_definition(
        "Sombre",
        lemma="sombre",
        pos="adjectif",
        cache_path=cache_path,
        fetcher=fake_fetcher,
    )
    assert res_common.found is True
    assert res_common.lookup_term == "sombre"
    assert calls == ["sombre"]
