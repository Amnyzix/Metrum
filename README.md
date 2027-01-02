# metrum

Atelier d'écriture et d'analyse de poésie française avec interface web locale (FastAPI + HTML/CSS/JS) et backend NLP Python.

![Interface metrum — Vue principale et schéma des rimes](docs/images/01-overview-rhymes.png)

## Fonctionnalités

**Analyse (5 onglets à droite)**
- **Rimes** : schéma par strophe (`suivies`, `croisées`, `embrassées`, `monorimes`, `libre`), genre (`féminine` / `masculine`), richesse (`pauvre` / `suffisante` / `riche`), mode tolérant ou strict, surlignage interactif.
- **Forme & métrique** : détection automatique du mètre et de la structure strophique, validation optionnelle d'objectifs (`haïku`, `tanka`, `sonnet`, `sonnet libre`, `quatrains`, `distiques`, mètre fixe ou isométrique), hiatus, césures (`6 // 6`, `4 // 6`) et bascule diérèse / synérèse.
- **Figures de style** : détections exactes (répétitions, constructions, sonorités, comparaisons, antithèses) et pistes sémantiques vectorielles (`piste` : oxymores polaires, personnifications, métaphores `N de N`, champs lexicaux saillants).
- **Lexique** : comptages globaux (`tokens`, `mots`, `distincts`, `ponctuation`), champs lexicaux ouverts et palmarès mots/lemmes.
- **Atmosphère** : lecture sensible V1.5 (émotions et progression par strophe, accord son & sens, musicalité phonétique avec vers marqués, souffle/enjambements, voix et temps).

**Réécriture (outils séparés des onglets d'analyse)**
- **Synonymes contextuels** (clic droit → *Synonymes*) : accord morphologique croisant Stanza et `Lexique383`, simulation du vers entier (élisions et rime recalculées), filtrage par nombre de syllabes et conservation de la rime.
- **Synonymes libres** (bouton *Synonymes* en haut à droite) : recherche par mot/lemme avec filtres nature, syllabes et conservation de la rime.
- **Dictionnaire de rimes** (bouton *Rimes* ou clic droit → *Rimes*) : recherche par mot, suffixe (`-oir`, `-tion`) ou API (`[waʁ]`), triées *riches → suffisantes → pauvres*, avec pagination progressive.
- **Définitions au survol** : popover alimenté par le Wiktionnaire français avec cache SQLite local persistant.

**Éditeur**
- Transcription phonétique **API** alignée sous chaque vers (activable/désactivable).
- Comptage syllabique **Métrique** (poésie classique, « e » muet) ou **Oral**.

---

## Installation

### Prérequis

- Python **3.11+**

### Environnement virtuel et dépendances

```bash
python3 -m venv .venv
.venv/bin/pip install -e .
```

Dépendances Python installées : `fastapi`, `uvicorn`, `pydantic`, `numpy`, `stanza`, `pylexique`.

---

## Fichiers de données et ressources à télécharger

Le dossier `data/` est ignoré par Git (voir [`.gitignore`](.gitignore)). Voici l'état des ressources nécessaires :

| Ressource | Emplacement | Obligatoire | Comment l'obtenir |
| :--- | :--- | :--- | :--- |
| **Modèles Stanza français** (`tokenize, pos, lemma, depparse` + embeddings) | `~/.stanza_resources/` (géré par Stanza) | Oui | `.venv/bin/python -c "import stanza; stanza.download('fr')"` |
| **Lexique383** (phonétique, syllabes, lemmes, fréquences, rimes) | Embarqué dans `pylexique` | Oui | Automatique via `pip install -e .` |
| **Thésaurus français MyThes** | `data/thes_fr.dat` | Oui pour les synonymes | Télécharger `thes_fr.dat` (UTF-8, issu du projet Dicollecte / LibreOffice MyThes FR) et le placer dans `data/` |
| **Paires d'antonymes poétiques** | `data/antonyms_fr.dat` | Recommandé (antithèses / oxymores lexicaux) | Fichier UTF-8 au format `mot_a|mot_b` (une paire par ligne, `#` pour les commentaires) |
| **Antonymes Wiktionnaire (Kaikki)** | `data/antonyms_wikt_fr.dat` | Recommandé (réécriture **Antonymes**) | Télécharger [`fr-extract.jsonl.gz`](https://kaikki.org/dictionary/downloads/fr/fr-extract.jsonl.gz) dans `data/`, puis exécuter `.venv/bin/python scripts/extract_wiktionary_antonyms.py` (le `.gz` peut être supprimé ensuite) |
| **Seeds sémantiques vectoriels** | `data/semantic_seeds_fr.json` | Recommandé (pistes sémantiques des figures) | Fichier JSON définissant `polar_axes`, `human_seeds`, `animal_seeds`, `inanim_seeds`, `human_verb_seeds`, `phys_verb_seeds`, `human_adj_seeds`, `human_body_parts`, etc. |
| **Cache des définitions** | `data/definitions_cache.sqlite` | Automatique | Créé et rempli automatiquement au premier survol d'un mot (requêtes vers `fr.wiktionary.org/w/api.php`) |

Téléchargement des modèles Stanza et extraction des antonymes Wiktionnaire (optionnel mais recommandé) :

```bash
.venv/bin/python -c "import stanza; stanza.download('fr')"

# Une fois data/fr-extract.jsonl.gz téléchargé depuis Kaikki.org :
.venv/bin/python scripts/extract_wiktionary_antonyms.py
```

---

## Démarrage du serveur

### Mode développement (rechargement automatique)

```bash
.venv/bin/uvicorn metrum.web.app:app --app-dir src --reload
```

### Lancement direct

```bash
PYTHONPATH=src .venv/bin/python -m metrum
```

Puis ouvrez **http://127.0.0.1:8000** dans votre navigateur.

> **Note de performance** : Stanza et `Lexique383` sont chargés paresseusement (*lazy loading*). Le démarrage du serveur est immédiat ; seule la première analyse prend quelques secondes (et le premier appel au dictionnaire de rimes construit l'index inversé en ~5 s).

---

## Tests et qualité

```bash
# Suite de tests
.venv/bin/pytest

# Vérification statique Python (hors lignes longues préexistantes de tests/poem_parser_test.py)
.venv/bin/ruff check src/ tests/definitions_test.py tests/web_app_test.py tests/synonym_engine_test.py tests/rhyme_dict_test.py

# Vérification syntaxique JS
node --check src/metrum/web/static/app.js
```

---

## Documentation

La documentation détaillée (découpée par module, avec schémas Mermaid et captures d'écran) se trouve dans [`docs/`](docs/README.md) :

- [docs/README.md](docs/README.md) — Sommaire et aperçu visuel
- [docs/architecture.md](docs/architecture.md) — Architecture globale, arborescence, cache et modèles de données
- [docs/core.md](docs/core.md) — Socle NLP, phonétique, prosodie et moteur sémantique (`metrum.core`)
- [docs/analysis.md](docs/analysis.md) — Pipelines d'analyse : rimes, forme, figures de style et lexique (`metrum.analysis`)
- [docs/rewriting.md](docs/rewriting.md) — Pipelines de réécriture : synonymes, dictionnaire de rimes et définitions (`metrum.rewriting`)
- [docs/web-api.md](docs/web-api.md) — Interface web et référence des endpoints FastAPI (`metrum.web`)
