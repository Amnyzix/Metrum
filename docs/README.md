# Documentation de metrum

Cette documentation décrit l'architecture actuelle du package `src/metrum/`, les pipelines de chaque module et le fonctionnement de l'interface web.

## Plan de la documentation

| Document | Contenu |
| :--- | :--- |
| [architecture.md](architecture.md) | Arborescence, flux global, façade `pipeline.py`, chargement paresseux, ressources `data/` et modèles de données |
| [core.md](core.md) | Socle `metrum.core` : parser, tokenisation Stanza (`depparse`), phonétique `Lexique383` → API, prosodie et embeddings |
| [analysis.md](analysis.md) | Pipelines `metrum.analysis` : rimes, forme & métrique, figures de style et lexique |
| [rewriting.md](rewriting.md) | Pipelines `metrum.rewriting` : synonymes contextuels/libres, dictionnaire de rimes et définitions Wiktionnaire |
| [web-api.md](web-api.md) | Interface web (éditeur synchronisé, onglets, popover) et référence des endpoints FastAPI |

## Aperçu rapide

| Analyse (rimes) | Validation de forme |
| :---: | :---: |
| ![Schéma des rimes](images/01-overview-rhymes.png) | ![Validation de forme](images/02-form-validation.png) |

| Figures de style | Dictionnaire de rimes & définition au survol |
| :---: | :---: |
| ![Figures de style](images/03-figures-style.png) | ![Définition au survol](images/09-definition-popover.png) |
