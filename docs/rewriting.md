# Modules de réécriture (`metrum.rewriting`)

Les outils de réécriture sont volontairement **séparés des onglets d'analyse** dans l'interface : ils s'ouvrent via les boutons **Synonymes** / **Rimes** en haut à droite ou via le **menu contextuel** (clic droit sur un mot dans l'éditeur).

![Menu contextuel au clic droit sur un mot](images/05-context-menu.png)

---

## 1. Synonymes (`thesaurus.py`, `inflection.py`, `synonyms.py`)

### Mode contextuel (`find_synonyms`)

![Panneau des synonymes contextuels avec filtre syllabique et rime](images/06-synonyms-context.png)

```mermaid
flowchart LR
    CLK["Clic droit (ligne, offset)"] --> LOC["locate_target (token + fin de vers ?)"]
    LOC --> THES["thesaurus.py (extraction MyThes thes_fr.dat)"]
    THES --> INFL["inflection.py (resolve_target_infover + accord)"]
    INFL --> SIM["simulate_in_verse (élisions + rime recalculées)"]
    SIM --> SCORE["Filtrage + scoring (score_candidate)"]
```

1. **Localisation** (`locate_target`) : identifie le token visé et détermine s'il porte la rime du vers (`is_verse_end`).
2. **Thésaurus** (`thesaurus.py`) : lit `data/thes_fr.dat` (format MyThes UTF-8), parse les catégories grammaticales entre parenthèses (`parse_pos_header`) et conserve le meilleur rang et le nombre d'occurrences de sens par synonyme.
3. **Accord morphologique** (`inflection.py`) :
   - Traduit les traits Stanza (`Mood`, `Tense`, `Person`, `Number`, `VerbForm`, `Voice`) en étiquettes `infover` de `Lexique383` (`resolve_target_infover`), en recoupant avec la forme de surface pour corriger certaines erreurs d'étiquetage (ex. imparfait vs présent) et gérer les formes syncrétiques.
   - Rejette les verbes sans conjugaison exacte plutôt que de retomber sur une mauvaise personne/temps.
   - Préserve la majuscule initiale du mot remplacé.
4. **Simulation dans le vers** (`simulate_in_verse`) : remplace le token dans une copie du `Verse` et rappelle `count_verse_syllables` (mode `METRIC` ou `ORAL`) afin de prendre en compte les **élisions** et `h` aspirés induits par le candidat. Vérifie aussi si la rime est conservée en fin de vers.
5. **Scoring** (`score_candidate`) : combine accord exact (`+3.0`), même genre (`+0.8`), rang dans le thésaurus, multi-sens (`+0.5` par sens additionnel), fréquence littéraire (`0.6 * log1p(freq)`) et conservation de la rime (`+1.5`).

### Mode libre (`find_synonyms_for_word`)

![Recherche libre de synonymes avec conservation de la rime](images/07-synonyms-free.png)

- Permet d'explorer un mot ou une forme fléchie hors contexte (sans simulation de vers).
- Résout le son de rime du mot cherché via `Lexique383` (forme exacte puis entrée du thésaurus la plus fréquente).
- Filtre par **syllabes**, **nature** (`nom`, `adjectif`, `verbe`, `adverbe`) et **conservation de la rime** (`require_same_rhyme`, bonus `+1.5` au score et badge `rime`).

### Antonymes et champ lexical (`lexical_tools.py`)

Un sélecteur 3 modes (**Synonymes** | **Antonymes** | **Champ lexical**) partage le même panneau en mode libre et en mode contextuel (accord + simulation de vers + conservation de la rime) :

- **Antonymes (hybride en 4 paliers)** :
  1. Antonymes directs dans `data/antonyms_fr.dat` (poétiques, non typés) et `data/antonyms_wikt_fr.dat` (Wiktionnaire/Kaikki, typés `mot_a|mot_b|pos`, chargés paresseusement avec repli gracieux s'ils sont absents) ;
  2. Dérivation morphologique locale (`morphology.py`) bidirectionnelle par préfixes privatifs/négatifs (`in-/im-/il-/ir-`, `dés-`, `mal-`, `mé-/més-`, `non-`, `anti-`) validée contre `Lexique383` à même catégorie grammaticale avec garde-fous anti-faux-amis ;
  3. Expansion contrôlée via `thes_fr.dat` (synonymes des antonymes directs/morphologiques, ou antonymes des top synonymes), **filtrée par catégorie grammaticale compatible** et par **cohérence vectorielle** (cosinus centré Stanza avec la requête et le pivot) pour éliminer les dérives par polysémie à 2 sauts ;
  4. Projection sur les axes polaires (`polar_axes` de `semantic_seeds_fr.json`, seuils stricts) **uniquement en filet de secours** si aucun palier lexical/morphologique n'a retourné de résultat.
- **Champ lexical (vecteurs Stanza × `Lexique383`)** : plus proches voisins cosinus sur la sous-matrice des lemmes lexicaux de `Lexique383`, en excluant les antonymes directs.

---

## 2. Dictionnaire de rimes (`rhyme_dict.py`)

![Dictionnaire de rimes avec filtres et pagination progressive](images/08-rhyme-dict.png)

### Pipeline

```mermaid
flowchart LR
    Q["Requête utilisateur"] --> MODE{"Détection du mode"}
    MODE -->|"[waʁ], /ɔ̃/"| IPA["Mode API (ipa_to_lexique)"]
    MODE -->|"-oir, -tion"| SUF["Mode suffixe orthographique"]
    MODE -->|"chanson, fils"| WORD["Mode mot (Lexique383 ou contexte Stanza)"]
    IPA --> IDX["Index inversé Lexique383"]
    SUF --> IDX
    WORD --> IDX
    IDX --> RANK["Tri : richesse -> phonèmes communs -> fréquence"]
    RANK --> PAGE["Filtres + pagination (offset / limit / has_more)"]
```

- **Index inversé (`_get_rhyme_index`)** : construit paresseusement une seule fois sur `Lexique383`, en excluant les mots-outils proclitiques impropres en fin de vers (`ART`, `PRE`, `CON`, `PRO:per`, `AUX`, etc.).
- **Désambiguïsation contextuelle** : lancé depuis le clic droit (*Rimes*), l'endpoint transmet aussi le contexte (`text`, `line_number`, `char_offset`) pour forcer la bonne prononciation d'homographes (ex. *fils* = laine vs enfant).
- **Classement & filtres** : résultats ordonnés **riches → suffisantes → pauvres**, filtrables par **qualité**, **genre** (`F`/`M`), **syllabes** (`1`, `2`, `3`, `4+`), **nature** et **tolérance**.
- **Pagination** : renvoie `total_matching`, `filtered_total` et `has_more` pour un défilement infini progressif (tranches de 80) avec bouton *Charger plus*.

---

## 3. Définitions au survol et dans l'éditeur (`definitions.py`)

![Popover de définition Wiktionnaire affiché au survol d'un mot](images/09-definition-popover.png)

Disponible à la fois **au survol** dans les listes (rimes, synonymes libres et contextuels) via `GET /api/definitions`, et **au clic droit → *Définition*** sur n'importe quel mot du poème (popover épinglé avec bouton `×` et désambiguïsation contextuelle Stanza) via `POST /api/definitions`.

### Pipeline

```mermaid
flowchart LR
    HOV["Survol d'un mot (300 ms / 180 ms)"] --> UI_CACHE["Cache mémoire navigateur"]
    UI_CACHE -->|Absent| API["GET /api/definitions"]
    API --> SQL["Cache SQLite (definitions_cache.sqlite)"]
    SQL -->|Absent / expiré| WIKT["API fr.wiktionary.org/w/api.php"]
    WIKT --> PARSE["parse_wiktionary_fr_html (HTMLParser stdlib)"]
    PARSE --> SQL
    SQL --> SORT["Tri par nature attendue (pos)"]
    SORT --> POP["Popover #def-popover"]
```

- **Sans dépendance externe** : parseur `HTMLParser` (stdlib) compatible avec l'ancien (`<span class="mw-headline">`) et le nouveau balisage MediaWiki (`h2`, `h3`, `h4`).
- **Extraction propre** : isole uniquement la section **Français**, ignore les sections non-définitions (`Étymologie`, `Synonymes`, `Traductions`…), les exemples imbriqués (`<ul>`, `<dl>`), les notes (`<sup>`) et les boutons d'édition (`mw-editsection`). Retombe sur *Forme de…* si aucune nature primaire n'est trouvée.
- **Stratégie de recherche** : privilégie le `lemma` fourni, puis retombe sur la forme de surface (et sur `Lexique383` si aucun lemme n'a été passé). Les sections retournées sont triées pour afficher en premier la nature attendue.
- **Cache SQLite (`data/definitions_cache.sqlite`)** :
  - Entrées trouvées (`found=1`) : conservées indéfiniment.
  - Absences (`found=0`) : TTL de **7 jours**.
  - **Erreurs réseau / hors-ligne** : jamais mises en cache (renvoie `offline=True`).
