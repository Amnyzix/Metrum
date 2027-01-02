# Interface web & API (`metrum.web`)

## Interface utilisateur (`src/metrum/web/static/`)

- **Esthétique** : thème clair inspiré de Verso (`--bg`, `--card`, `--border`) avec des **encres sourdes** distinctes pour les groupes de rimes (`A` ardoise, `B` brique douce, `C` sauge, `D` ocre doux, `E` prune grise, `F` pétrole sourd, `G` terre d'ombre).
- **Éditeur synchronisé** (`index.html`, `styles.css`, `app.js`) :
  - Conteneur de défilement natif unique (`#editor-scroll`) contenant une grille 3 colonnes : numéros de ligne (`#gutter-content`), éditeur superposé au calque API aligné sous chaque vers (`#backdrop-content` + `#poem-input`), et marge syllabes/rimes (`#margin-content`).
  - L'ensemble défile de façon parfaitement solidaire horizontalement et verticalement, sans décalage ni rebond.
- **Séparation analyse / réécriture** :
  - Colonne droite par défaut : 4 onglets d'analyse (**Rimes**, **Forme**, **Figures**, **Lexique**).
  - Outils de réécriture indépendants : boutons **Synonymes** et **Rimes** dans l'en-tête, menu contextuel clic droit (**Synonymes** / **Rimes**), et popover de définition **#def-popover** au survol des candidats (rimes, synonymes libres et synonymes contextuels).

---

## Référence des endpoints FastAPI (`src/metrum/web/app.py`)

### `GET /`
Sert l'application web (`static/index.html`).

### `GET /api/health`
Retourne `{"status": "ok"}`.

### `POST /api/analyze`
Exécute `pipeline.analyze_poem(...)` et renvoie toutes les métriques d'analyse.

- **Corps JSON** :
  - `text` *(str)* : poème brut
  - `title` *(str, optionnel)* : titre du poème
  - `syllable_mode` : `"metric"` *(défaut)* | `"oral"`
  - `tolerant_rhymes` *(bool, défaut `true`)*
  - `target_form` : `"libre"` | `"haiku"` | `"tanka"` | `"sonnet"` | `"sonnet_libre"` | `"quatrains"` | `"distiques"`
  - `target_meter` : `"libre"` | `"isometric"` | entier (`12`, `10`, `8`, …)
- **Réponse JSON** : `stanzas` (avec `line_number`, `nb_syll`, `ipa`, `rhyme_label`, `rhyme_gender`), `rhymes` (`scheme`, `stanza_schemes`, `stanza_patterns`, `groups`), `form` (`detected_*`, `is_valid`, `error_count`, `warning_count`, `expected_syllables_by_line`, `hiatuses`, `issues`), `figures` (`total`, `counts_by_category`, `items`), `lexical` (`nb_*`, `top_words`, `top_lemmas`, `lexical_fields`).

### `POST /api/synonyms`
Recherche **contextuelle** pour un mot cliqué dans le poème (accord + simulation du vers).

- **Corps JSON** : `text`, `line_number`, `char_offset`, `relation` (`"synonyms"` | `"antonyms"` | `"lexical_field"`), `syllable_mode`, `tolerant_rhymes`, `target_verse_syllables` *(optionnel)*, `require_same_rhyme` *(bool)*, `limit` *(défaut `30`)*.
- **Réponse JSON** : `found`, `relation`, `original_word`, `original_lemma`, `pos`, `replace_start`, `replace_end`, `original_verse_syllables`, `is_verse_end`, `original_rhyme_ipa`, `has_same_rhyme`, `available_verse_syllables`, `candidates` (`word`, `lemma`, `ipa`, `word_syllables`, `verse_syllables`, `delta_syllables`, `keeps_rhyme`, `exact_agreement`, `score`).

### `POST /api/synonyms/search`
Recherche **libre** hors contexte.

- **Corps JSON** : `query`, `relation` (`"synonyms"` | `"antonyms"` | `"lexical_field"`), `syllables` *(optionnel)*, `syllables_min` *(optionnel)*, `pos` (`"all"` | `"nom"` | `"adjectif"` | `"verbe"` | `"adverbe"`), `require_same_rhyme` *(bool)*, `tolerant_rhymes` *(bool)*, `limit` *(défaut `50`)*.
- **Réponse JSON** : `found`, `relation`, `query`, `resolved_word`, `query_rhyme_ipa`, `has_same_rhyme`, `total_matching`, `candidates` (`word`, `lemma`, `pos`, `ipa`, `syllables`, `score`, `keeps_rhyme`).

### `POST /api/rhymes/search`
Interroge le dictionnaire de rimes (`Lexique383`).

- **Corps JSON** : `query` (mot, suffixe `-oir`/`-tion` ou API `[waʁ]`), `text` / `line_number` / `char_offset` *(optionnels, pour lever les homographes)*, `tolerant_rhymes`, `quality` (`"all"` | `"riche"` | `"suffisante"` | `"pauvre"`), `gender` (`"all"` | `"feminine"` | `"masculine"`), `syllables`, `syllables_min`, `pos`, `offset` *(défaut `0`)*, `limit` *(défaut `80`)*.
- **Réponse JSON** : `found`, `query`, `mode` (`"word"` | `"suffix"` | `"ipa"`), `resolved_ipa`, `rhyme_sound_ipa`, `query_gender`, `counts_by_quality`, `total_matching`, `filtered_total`, `has_more`, `candidates`.

### `GET /api/definitions`
Récupère les définitions françaises d'un mot (cache SQLite + Wiktionnaire FR).

- **Query params** : `word` *(obligatoire)*, `lemma` *(optionnel)*, `pos` *(optionnel)*.
- **Réponse JSON** : `found`, `word`, `lookup_term`, `resolved_title`, `sections` (`pos`, `pos_key`, `definitions`), `source_url`, `from_cache`, `offline`.

### `POST /api/definitions`
Version **contextuelle** utilisée par le clic droit *Définition* dans l'éditeur (désambiguïse le lemme, la nature et la prononciation API grâce à Stanza).

- **Corps JSON** : `word`, `text` / `line_number` / `char_offset` *(optionnels)*.
- **Réponse JSON** : mêmes champs que `GET /api/definitions`, enrichis de `ipa` et `pos`.
