# Architecture globale

`metrum` est organisé en un package Python unique (`src/metrum/`) structuré en **quatre couches** clairement séparées : `core`, `analysis`, `rewriting` et `web`, orchestrées par une façade légère (`pipeline.py`).

## Arborescence

```text
src/metrum/
├── __init__.py
├── __main__.py              # Point d'entrée uvicorn (127.0.0.1:8000)
├── paths.py                 # Chemins centralisés vers data/
├── pipeline.py              # Façade d'analyse (enrich_poem, analyze_poem)
├── core/                    # Socle NLP, phonétique, prosodie, vecteurs
│   ├── models.py            # Poem, Stanza, Verse, Token, Prononciation, VerseSyllables
│   ├── parser.py            # Découpage texte -> strophes / vers (avec line_number)
│   ├── tokenizer.py         # Pipeline Stanza français + depparse + pretrain embeddings
│   ├── phonetics.py         # Résolution Lexique383 et conversion vers l'API
│   ├── prosody.py           # Comptage syllabique METRIC / ORAL
│   └── semantics.py         # Axes polaires, animacité, métaphores (vecteurs Stanza)
├── analysis/                # Analyse en lecture seule
│   ├── lexical.py           # Comptages globaux et fréquences mots/lemmes
│   ├── rhymes.py            # Schéma, genre, richesse, tolérance des rimes
│   ├── form/
│   │   ├── models.py        # FormSpec, FormIssue, FormAnalysis
│   │   ├── specs.py         # Règles formelles (haïku, tanka, sonnet, quatrains…)
│   │   └── analyzer.py      # Détection automatique + validation d'objectif
│   └── figures/
│       ├── models.py        # FigureCategory, StyleFigure, FiguresAnalysis
│       ├── syntax.py        # Index de dépendances Stanza par strophe
│       ├── repetition.py    # Anaphore, épiphore, anadiplose, chiasme, énumération…
│       ├── sound.py         # Allitérations et assonances
│       ├── imagery.py       # Comparaisons, antithèses, oxymores, personnifications, métaphores
│       └── analyzer.py      # Orchestrateur des 4 détecteurs
├── rewriting/               # Outils d'édition et de recherche
│   ├── models.py            # Candidats synonymes, rimes et définitions
│   ├── thesaurus.py         # Parseur MyThes (data/thes_fr.dat)
│   ├── inflection.py        # Accord morphologique (Stanza feats × Lexique383 infover)
│   ├── synonyms.py          # Recherche contextuelle (simulation de vers) et libre
│   ├── rhyme_dict.py        # Index inversé Lexique383 (mot / suffixe / API)
│   └── definitions.py       # Client Wiktionnaire FR + parseur HTML + cache SQLite
└── web/
    ├── app.py               # Endpoints FastAPI
    └── static/
        ├── index.html
        ├── styles.css
        └── app.js
```

## Flux de données global

```mermaid
flowchart LR
    UI["Interface Web (app.js)"] --> API["FastAPI (web/app.py)"]
    API --> PIPE["Façade (pipeline.py)"]
    API --> REW["Réécriture (rewriting/)"]

    PIPE --> CORE["Socle (core/)"]
    PIPE --> ANA["Analyse (analysis/)"]

    CORE --> STANZA["Stanza FR + Embeddings"]
    CORE --> LEX["Lexique383 (pylexique)"]
    ANA --> CORE
    ANA --> ANT["data/antonyms_fr.dat"]
    ANA --> SEEDS["data/semantic_seeds_fr.json"]

    REW --> CORE
    REW --> THES["data/thes_fr.dat"]
    REW --> CACHE["data/definitions_cache.sqlite"]
    CACHE --> WIKT["fr.wiktionary.org API"]
```

## Façade d'analyse (`pipeline.py`)

`src/metrum/pipeline.py` évite de relancer inutilement Stanza et `Lexique383` :

- **`enrich_poem(source_text)`** (`@lru_cache(maxsize=32)`) :
  1. `PoemParser.parse(source_text)`
  2. `tokenize_poem(poem)` (inclut `depparse`)
  3. `enrich_poem_phonetics(poem)`
  4. `analyze_lexical(all_tokens)`
- **`analyze_poem(source_text, syllable_mode, tolerant_rhymes, target_form, target_meter)`** :
  Réutilise le résultat en cache de `enrich_poem` et ne recalcule que les étapes dépendant des options choisies par l'utilisateur (`count_verse_syllables`, `analyze_rhymes`, `analyze_form`, `analyze_figures`).

Ainsi, basculer entre **Métrique / Oral**, **Tolérantes / Strictes** ou changer l'**objectif de forme** est quasi instantané tant que le texte n'a pas changé.

## Stratégie de chargement paresseux et cache

| Composant | Mécanisme | Effet |
| :--- | :--- | :--- |
| `tokenizer.get_nlp()` | `@lru_cache(maxsize=1)` | Charge Stanza uniquement à la première analyse |
| `phonetics.get_lexique()` | `@lru_cache(maxsize=1)` | Charge `Lexique383` au premier besoin |
| `semantics._load_embedding_space()` | `@lru_cache(maxsize=1)` | Normalise L2 les vecteurs déjà chargés par Stanza |
| `thesaurus.load_thesaurus()` | Cache mémoire | Lit `data/thes_fr.dat` une seule fois |
| `rhyme_dict._get_rhyme_index()` | `@lru_cache` | Construit l'index inversé au premier appel (~5 s) |
| `definitions.get_word_definition()` | Cache SQLite persistant | Stocke les définitions Wiktionnaire dans `data/definitions_cache.sqlite` |
| `pipeline.enrich_poem()` | `@lru_cache(maxsize=32)` | Évite de re-tokeniser le même poème quand les options changent |

## Ressources externes (`src/metrum/paths.py`)

| Constante | Fichier | Utilisé par |
| :--- | :--- | :--- |
| `DEFAULT_THESAURUS_PATH` | `data/thes_fr.dat` | `rewriting.thesaurus` / `synonyms` |
| `DEFAULT_ANTONYMS_PATH` | `data/antonyms_fr.dat` | `analysis.figures.imagery` |
| `DEFAULT_SEMANTIC_SEEDS_PATH` | `data/semantic_seeds_fr.json` | `core.semantics` |
| `DEFAULT_DEFINITIONS_CACHE_PATH` | `data/definitions_cache.sqlite` | `rewriting.definitions` |

## Modèles de données principaux

| Couche | Fichier | Dataclasses clés |
| :--- | :--- | :--- |
| `core` | `core/models.py` | `Prononciation`, `Token`, `Verse`, `Stanza`, `Poem`, `VerseSyllables` |
| `pipeline` | `pipeline.py` | `PoemAnalysis` |
| `analysis` | `analysis/lexical.py` | `LexicalAnalysis` |
| `analysis` | `analysis/rhymes.py` | `VerseRhyme`, `RhymeGroup`, `RhymeAnalysis` |
| `analysis` | `analysis/form/models.py` | `FormSpec`, `FormIssue`, `FormAnalysis` |
| `analysis` | `analysis/figures/models.py` | `StyleFigure`, `FiguresAnalysis` |
| `rewriting` | `rewriting/models.py` | `SynonymCandidate`, `SynonymSearchResult`, `WordSynonymCandidate`, `WordSynonymSearchResult`, `RhymeCandidate`, `RhymeSearchResult`, `DefinitionSection`, `DefinitionResult` |
