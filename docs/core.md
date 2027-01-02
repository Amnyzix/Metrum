# Socle (`metrum.core`)

Le package `src/metrum/core/` transforme un texte brut en un objet `Poem` entièrement structuré, étiqueté syntaxiquement, phonétisé en notation interne Lexique puis API, scanné syllabiquement et exploitable vectoriellement.

## Pipeline du socle

```mermaid
flowchart LR
    RAW["Texte brut"] --> PARSE["parser.py (PoemParser.parse)"]
    PARSE --> TOK["tokenizer.py (Stanza FR)"]
    TOK --> PHON["phonetics.py (Lexique383)"]
    PHON --> PROS["prosody.py (METRIC / ORAL)"]
    TOK --> SEM["semantics.py (Embeddings Stanza)"]
```

## 1. Découpage structurel (`parser.py`)

- `PoemParser.parse(text)` découpe le texte en **strophes** (blocs séparés par une ou plusieurs lignes vides) et en **vers**.
- Chaque `Verse` conserve son `index` (1, 2, 3…) **et** son `line_number` réel dans l'éditeur (incluant les lignes vides), ce qui garantit un alignement exact des badges de marge, des API et des sauts vers une ligne fautive.

## 2. Tokenisation contextuelle et syntaxe (`tokenizer.py`)

- `tokenize_poem(poem)` **rejoint le poème entier** (séparateurs `\n` entre vers et `\n\n` entre strophes) et passe Stanza **en une seule fois** (`processors="tokenize,pos,lemma,depparse"`).
- Passer le poème entier permet au modèle de lever les ambiguïtés contextuelles (ex. *« les fils de laine »* vs *« les fils du roi »*).
- Les tokens sont réaffectés à chaque `Verse` via leur `start_char`.
- **Contractions françaises** (`du`, `au`, `aux`, `des`) : la forme de surface est conservée comme `token` et `lemma` afin que la phonétique et le comptage syllabique reflètent bien le mot contracté.
- Chaque `Token` stocke également `sent_id`, `word_id`, `head_id` et `deprel` (utilisés par l'analyse des figures de style).
- `get_stanza_pretrain()` expose directement les embeddings pré-entraînés déjà chargés en mémoire par le processeur `pos` de Stanza (zéro mémoire dupliquée).

## 3. Phonétique et API (`phonetics.py`)

- Interroge `Lexique383` (via `pylexique`) de façon paresseuse (`get_lexique()`).
- **Élisions explicites** : gère les clitiques élidés courants (`c'`, `j'`, `m'`, `qu'`, etc., `nb_syll=0`).
- **Filtrage contextuel des homographes** :
  1. Filtre les entrées `Lexique383` par correspondance **UPOS** (`LEXIQUE_TO_UPOS`).
  2. Filtre par **lemme** (issu de Stanza).
  3. Affine par les traits morphologiques (`feats` Stanza : nombre/personne).
  4. Trie les candidats restants par fréquence littéraire (`freqlivres`).
- **Notation interne → API standard** : `Lexique383` utilise des codes ASCII compacts (ex. `n8i`, `l§g`, `E`). `lexique_to_ipa()` convertit cette notation en API Unicode standard :
  - `8` → `ɥ`, `§` → `ɔ̃`, `@` → `ɑ̃`, `5` → `ɛ̃`, `1` → `œ̃`
  - `E` → `ɛ`, `O` → `ɔ`, `2` → `ø`, `9` → `œ`, `°` → `ə`
  - `R` → `ʁ`, `S` → `ʃ`, `Z` → `ʒ`, `N` → `ɲ`, `G` → `ŋ`
- **Fallback graphème → phonème (`g2p.py`)** : lorsqu'un mot (nom propre, archaïsme, néologisme ou mot composé) est absent de `Lexique383`, `estimate_prononciation()` applique un jeu de règles françaises ordonnées produisant directement la notation interne `Lexique383` et une syllabation phonétique. Les prononciations obtenues sont marquées `is_estimated=True` (affichées avec un préfixe `~` dans le calque API et une bordure en pointillés sur la pastille syllabique) afin de rester clairement distinguées des entrées de dictionnaire. Les chaînes sans voyelle orthographique ou non alphabétiques (`12345`, `###`, `zzzqxx`) restent non résolues.

## 4. Prosodie et comptage syllabique (`prosody.py`)

`count_verse_syllables(verse, mode)` retourne un `VerseSyllables` (`nb_syll`, `nb_unknown`, `token_syllables`) selon deux conventions :

| Mode | Règle sur le « e » caduc final (`-e`, `-es`, `-ent`) | Cas d'usage |
| :--- | :--- | :--- |
| **`METRIC`** *(défaut)* | Prononcé (+1 syllabe) devant une **consonne** ou un **`h` aspiré** (`NON_ELIDING_LEMMAS`) ; élidé devant une **voyelle** / semi-voyelle et en **fin de vers**. | Versification classique (alexandrin, décasyllabe…) |
| **`ORAL`** | Suit directement le `nb_syll` de `Lexique383` (sans forcer la prononciation des « e » muets devant consonne). | Diction parlée courante |

La liste `NON_ELIDING_LEMMAS` protège les `h` aspirés et mots non élidants (`haine`, `harpe`, `héros`, `huit`, `onze`, `oui`, `ouate`, etc.).

En mode `METRIC`, `detect_verse_hiatus(verse, mode, raw_line)` repère également les **hiatus** classiques (rencontre d'une voyelle orale finale — ou de la conjonction `et` — avec une initiale vocalique non aspirée), avec leurs offsets exacts dans la ligne.

Toujours en mode `METRIC`, `analyze_verse_caesura(verse, verse_syllables, mode, raw_line)` vérifie la **césure classique** des alexandrins (**6 // 6**) et des décasyllabes (**4 // 6**) sans mot inconnu, et distingue `valid`, `mid_word` (coupe en milieu de mot), `e_muet_at_cut` (`e` muet non élidé à la coupe), `e_muet_post_cut` (`e` muet débordant après la coupe) et `proclitic` (mot-outil atone non suivi de ponctuation).

`detect_verse_dieresis(...)` et `resolve_token_dieresis_mode(...)` repèrent les groupes vocaliques ambigus (`passion`, `nuage`, `lion`, `ciel`, `cruel`, `louer`, `crier`…) où `Lexique383` fige une seule prononciation, et appliquent les choix auteur `dieresis_overrides` (`"dieresis"` / `"syneresis"`) au comptage syllabique, à la césure et à la transcription API (`apply_dieresis_to_phon`).

## 5. Moteur sémantique léger (`semantics.py`)

Utilisé pour les pistes sémantiques de l'onglet **Figures** sans dépendance externe :

- Charge la matrice d'embeddings pré-entraînés de Stanza (**250 000 mots × 100 dimensions**, `float32`), normalisée L2 pour un calcul par produit scalaire.
- Construit des centroïdes sémantiques à partir de `data/semantic_seeds_fr.json` :
  - **8 axes polaires** (`polar_axes`) pour détecter les oxymores étendus (ex. *claire et douce obscurité*).
  - **Animacité 3 classes** (`human_seeds`, `animal_seeds`, `inanim_seeds`).
  - **Verbes et adjectifs humains** (`human_verb_seeds`, `phys_verb_seeds`, `human_adj_seeds`).
  - **Parties du corps humain** (`human_body_parts`) pour repérer des personnifications corporelles.
