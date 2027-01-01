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
