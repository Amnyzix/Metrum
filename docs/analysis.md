# Modules d'analyse (`metrum.analysis`)

Les quatre sous-modules d'analyse fonctionnent **en lecture seule** sur le `Poem` déjà enrichi par `metrum.core`.

---

## 1. Rimes (`analysis/rhymes.py`)

![Onglet Rimes avec surlignage verrouillé sur le groupe A](images/01-overview-rhymes.png)

### Pipeline

```mermaid
flowchart LR
    V["Dernier mot (non-PUNCT) de chaque vers"] --> EXT["extract_rhyme_sound (voyelle tonique -> fin)"]
    EXT --> NORM["normalize_rhyme_sound (tolérant ou strict)"]
    NORM --> GRP["Regroupement A, B, C… (orphelins '-')"]
    GRP --> QUAL["Richesse (pauvre / suffisante / riche) + genre (F/M)"]
    QUAL --> PAT["Schéma par strophe (suivies, croisées, embrassées…)"]
```

- **Extraction** : part de la dernière voyelle tonique (`LEXIQUE_VOWELS - {"°"}`) jusqu'à la fin de la chaîne phonétique Lexique.
- **Tolérance (`tolerant=True` par défaut)** : neutralise les oppositions de timbre proches via `_TOLERANT_VOWEL_MAP` : `E ↔ e` (`è/é`), `O ↔ o` (`o/ô`), `9 ↔ 2` (`œ/ø`), `1 ↔ 5` (`œ̃/ɛ̃`). En mode strict (`tolerant=False`), la correspondance phonétique doit être exacte.
- **Genre (`RhymeGender`)** : rime **féminine** si le mot se termine par un `e` muet (`-e`, `-es`, `-ent` non élidé hors mots masculins comme `les`/`des`), sinon **masculine**.
- **Richesse (`RhymeQuality`)** : mesurée par le suffixe phonétique commun (`pauvre` = 1 phonème, `suffisante` = 2 phonèmes, `riche` ≥ 3 phonèmes). Les mots identiques sont signalés (`has_identical_words`).
- **Schémas de strophe (`StanzaRhymePattern`)** : `suivies` (`AABB`), `croisées` (`ABAB`), `embrassées` (`ABBA`), `monorimes` (`AAAA`), ou `libre`.

---

## 2. Forme & métrique (`analysis/form/`)

![Onglet Forme validant un objectif Sonnet classique (12 syllabes)](images/02-form-validation.png)

### Pipeline

```mermaid
flowchart LR
    IN["Poem + RhymeAnalysis + VerseSyllables"] --> DET["Détection auto (mètre dominant + structure strophique)"]
    DET --> CHECK{"Objectif actif ? (target_form / target_meter)"}
    CHECK -->|Non| FREE["Mode libre (aucune erreur)"]
    CHECK -->|Oui| VAL["Validation specs.py : structure, mètre, schéma de rimes, alternance F/M"]
    VAL --> OUT["FormAnalysis (issues + expected_syllables_by_line)"]
```

- **`specs.py`** définit les règles poétiques (`FORM_SPECS`) et noms de mètres (`METER_NAMES`, 1 à 12 syllabes) :
  - `libre` : aucune contrainte imposée.
  - `haiku` : 1 strophe de 3 vers en **5–7–5**.
  - `tanka` : 5 vers (1 strophe ou 3+2) en **5–7–5–7–7**.
  - `sonnet` : 4 strophes (**4–4–3–3**), quatrains `ABBA ABBA`, tercets `CCD EDE` (français) ou `CCD EED` (italien), vérification d'alternance de genre.
  - `sonnet_libre` : 4 strophes (**4–4–3–3**, 14 vers) rimées sans imposer les schémas classiques.
  - `quatrains` : strophes de 4 vers à rimes régulières (`ABAB`, `ABBA`, `AABB` ou `AAAA`).
  - `distiques` : strophes de 2 vers rimant ensemble (`AA`, `BB`…).
- **Mètres cibles** : `libre`, `isometric` (tous les vers sur le mètre dominant) ou un entier explicite (12, 10, 8, 7, 6…).
- **Sévérité & éditeur** : chaque `FormIssue` est classée `error` ou `warning` et peut porter un `line_number` cliquable (ainsi que `start`/`end`) qui fait défiler l'éditeur. En mode versification classique (`METRIC`), les **hiatus** et les **césures** (alexandrins `6 // 6`, décasyllabes `4 // 6`) détectés par `core/prosody.py` sont exposés dans `hiatuses` et `caesuras` (y compris en forme libre) et signalés en avertissement (`warning`, hors `haiku`/`tanka`). L'éditeur matérialise discrètement l'hémistiche par une double barre inclinée (`//`) dans un calque miroir synchronisé (ambre si la coupe est fautive, avec soulignement léger du mot concerné). Les mots portant un groupe vocalique ambigu (**diérèse / synérèse**) sont exposés dans `dieresis_candidates` et soulignés en pointillés : l'auteur peut basculer la scansion d'un mot via le **clic droit** ou la section *Diérèse / synérèse* de l'onglet *Forme* (`dieresis_overrides`), ce qui met immédiatement à jour les syllabes, l'API et la césure. `expected_syllables_by_line` colore en alerte les pastilles syllabiques de la marge qui ne correspondent pas au mètre attendu.

---

## 3. Figures de style (`analysis/figures/`)

![Onglet Figures mêlant détections exactes et pistes sémantiques](images/03-figures-style.png)

### Pipeline

`analyze_figures(poem, tolerant=True, use_semantics=True)` orchestre **quatre détecteurs** :

```mermaid
flowchart TD
    P["Poem enrichi (tokens + deprel + phonétique)"] --> REP["repetition.py"]
    P --> SND["sound.py"]
    P --> SYN["syntax.py (build_stanza_dep_index)"]
    SYN --> IMG["imagery.py"]
    P --> SEM["core/semantics.py (vecteurs Stanza)"]
    SEM --> IMG
    REP --> SORT["Tri par vers + comptage par catégorie"]
    SND --> SORT
    IMG --> SORT
```

| Catégorie | Module | Figures détectées | Niveau de confiance |
| :--- | :--- | :--- | :--- |
| **Construction (`repetition`)** | `repetition.py` | Anaphore, épiphore, anadiplose, épanadiplose, chiasme, parallélisme, énumération | Exact (`certain`) |
| **Sonorités (`sound`)** | `sound.py` | Allitérations (consonnes) et assonances (voyelles) ancrées sur des **lemmes lexicaux** pour limiter le bruit des mots-outils | Exact (`certain`) |
| **Images (`imagery`)** | `imagery.py` | Comparaison (`simile`), antithèse et oxymore lexicaux via `data/antonyms_fr.dat` (correspondance sur lemmes uniquement) | Exact (`certain`) |
| **Images (`imagery`)** | `imagery.py` + `semantics.py` | Oxymore sur axes polaires, personnification (sujet inanimé + verbe/adjectif humain ou partie du corps), métaphore `N de N`, champ lexical saillant (isotopie ≥ 3 termes dont ≥ 2 noms, affinité ≥ 0,48 et cohésion interne ≥ 0,24) | Vectoriel (`semantic`, badge **`piste`**) |

Dans l'interface, les pistes sémantiques portent un badge discret `piste` en pointillés afin de rester clairement distinguées des détections par règles exactes. Survoler ou cliquer une figure surligne la ligne en teinte douce **et met précisément en évidence les mots (ou graphèmes sonores pour allitérations/assonances) porteurs de la figure** grâce aux `FigureSpan(line_number, start, end)` projetés dans un calque miroir synchronisé.

---

## 4. Lexique (`analysis/lexical.py`)

![Onglet Lexique et palmarès des mots et lemmes](images/04-lexical.png)

`analyze(tokens)` parcourt l'ensemble des tokens du poème pour produire :
- `nb_tokens` (mots + ponctuation),
- `nb_words`,
- `nb_distinct_words` (insensible à la casse),
- `nb_punctuation`,
- `word_freq` et `lemma_freq` (utilisés pour les barres *Top mots* et *Top lemmes*),
- `lexical_fields` : **champs lexicaux ouverts** extraits par projection radiale sur les noms-concepts dominants de `Lexique383` (sans liste de thèmes figée), combinant embeddings Stanza centrés (anti-anisotropie), pont sémantique via `data/thes_fr.dat`, exclusion des antonymes et contrôle de cohésion interne paire-à-paire (`pairwise_cohesion`). Chaque groupe inclut ses `spans` pour le surlignage interactif dans l'éditeur.

---

## 5. Atmosphère & musicalité (`analysis/atmosphere.py`)

Onglet de **lecture sensible V1.5**, 100 % local, traçable et interprétable (aucune note arbitraire sur 100) :
- **Émotions & progression par strophe** : 10 registres poétiques (`Mélancolie`, `Nostalgie`, `Tendresse`, `Passion`, `Joie`, `Espoir`, `Sérénité`, `Émerveillement`, `Angoisse`, `Révolte`) alimentés par `emotion_seeds` de `data/semantic_seeds_fr.json` et les vecteurs Stanza centrés (sans mots-décors génériques, réservés aux champs lexicaux), avec prise en compte des **négations syntaxiques** (`ne… pas/plus/jamais`, `sans`, `ni`, y compris `xcomp`). Survoler une émotion surligne ses mots porteurs dans l'éditeur. S'il y a au moins 2 strophes, une **progression émotionnelle par strophe** remplace toute courbe abstraite.
- **Musicalité & accord son/sens** : à partir des phonèmes `Lexique383`, calcule la balance **fluide ↔ percussif** (`l, m, n, v, z, ʒ` vs occlusives `p, t, k, b, d, g`), la couleur vocalique **clair ↔ grave**, la **densité nasale** (repère *peu nasal / modéré / très résonant*, moy. français ~15 %) et la **densité d'échos**. Un encart **Accord son & sens** explique si la matière sonore renforce ou contraste avec l'émotion dominante, et signale les **vers les plus marqués** (fluide, percussif, nasal) au survol/clic.
- **Souffle & enjambements** : détecte les enjambements entre vers consécutifs sans ponctuation de pause (`depparse` `sent_id` et mots de liaison) et compte `!`, `?`, `…`.
- **Voix & mouvement** : posture d'énonciation (`je → tu`, `je`, `tu / vous`, `nous`, `il / elle`), temps verbaux dominants (`feats` Stanza) et équilibre verbes / adjectifs.
