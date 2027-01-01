"""Moteur sémantique léger basé sur les embeddings pré-entraînés de Stanza.

Réutilise directement les vecteurs français déjà chargés par Stanza
(250 000 mots × 100 dimensions, 100 % local, aucune dépendance externe en plus)
pour fournir des indices sémantiques explicables :

1. **Axes sémantiques polaires** (``lumière/obscurité``, ``chaud/froid``,
   ``douceur/violence``, etc.) afin de repérer des oxymores et antithèses au-delà
   d'une liste figée d'antonymes.
2. **Inanimé vs humain/animal** pour les noms, **action humaine** pour les
   verbes et **trait humain** pour les adjectifs afin de repérer les
   personnifications lorsqu'ils sont reliés syntaxiquement (``depparse``).
3. **Domaine artefact vs nature/abstrait/matière** pour détecter certaines
   métaphores de forme ``N de N`` (ex. *manteau de brume*).
"""

from __future__ import annotations

from functools import lru_cache

import numpy as np

from models import GrammaticalCategory, Token
from tokenizer import get_stanza_pretrain

POLAR_AXES: dict[str, tuple[tuple[str, ...], tuple[str, ...]]] = {
    "lumière/obscurité": (
        (
            "lumière",
            "clair",
            "claire",
            "clarté",
            "lumineux",
            "brillant",
            "soleil",
            "étincelant",
            "radieux",
            "éclat",
        ),
        (
            "obscurité",
            "obscur",
            "obscure",
            "sombre",
            "ombre",
            "ténèbres",
            "noir",
            "noire",
            "nuit",
            "opaque",
        ),
    ),
    "chaud/froid": (
        (
            "chaud",
            "chaude",
            "chaleur",
            "feu",
            "flamme",
            "brûlant",
            "brûlante",
            "ardent",
            "braise",
            "torride",
        ),
        (
            "froid",
            "froide",
            "froidure",
            "glace",
            "glacé",
            "glacée",
            "gel",
            "gelé",
            "givre",
            "neige",
        ),
    ),
    "douceur/violence": (
        (
            "doux",
            "douce",
            "douceur",
            "tendre",
            "calme",
            "paisible",
            "serein",
            "clément",
            "suave",
        ),
        (
            "cruel",
            "cruelle",
            "violent",
            "violente",
            "brutal",
            "féroce",
            "amer",
            "amère",
            "âpre",
            "agonie",
            "douleur",
            "supplice",
        ),
    ),
    "joie/tristesse": (
        (
            "joie",
            "joyeux",
            "heureux",
            "bonheur",
            "rire",
            "sourire",
            "allégresse",
            "gai",
            "plaisir",
        ),
        (
            "tristesse",
            "triste",
            "peine",
            "chagrin",
            "douleur",
            "larme",
            "pleurer",
            "mélancolie",
            "désespoir",
            "malheur",
            "souffrance",
        ),
    ),
    "bruit/silence": (
        (
            "bruit",
            "cri",
            "crier",
            "hurler",
            "hurlant",
            "tumulte",
            "fracas",
            "tapage",
            "clameur",
            "assourdissant",
            "sonore",
        ),
        (
            "silence",
            "silencieux",
            "silencieuse",
            "muet",
            "muette",
            "taciturne",
            "inaudible",
            "sourd",
        ),
    ),
    "vie/mort": (
        (
            "vie",
            "vivant",
            "vivante",
            "vivre",
            "naître",
            "naissance",
            "vital",
            "exister",
        ),
        (
            "mort",
            "morte",
            "mourir",
            "trépas",
            "cadavre",
            "défunt",
            "funèbre",
            "agonie",
            "néant",
        ),
    ),
    "grandeur/petitesse": (
        ("grand", "vaste", "immense", "géant", "infini", "énorme", "colossal"),
        ("petit", "étroit", "minuscule", "infime", "exigu", "menu", "chétif"),
    ),
    "éternité/éphémère": (
        (
            "éternel",
            "éternelle",
            "éternité",
            "immortel",
            "toujours",
            "perpétuel",
            "infini",
        ),
        ("éphémère", "fugace", "passager", "bref", "instant", "mortel", "jamais"),
    ),
}

HUMAN_SEEDS: tuple[str, ...] = (
    "homme",
    "femme",
    "enfant",
    "garçon",
    "fille",
    "père",
    "mère",
    "roi",
    "reine",
    "poète",
    "ami",
    "amant",
    "voyageur",
    "vieillard",
    "soldat",
    "héros",
    "personne",
    "peuple",
    "gens",
)

ANIMAL_SEEDS: tuple[str, ...] = (
    "animal",
    "bête",
    "oiseau",
    "chien",
    "chat",
    "loup",
    "cheval",
    "lion",
    "aigle",
    "corbeau",
    "serpent",
    "poisson",
    "papillon",
    "abeille",
    "cerf",
    "renard",
    "cygne",
    "hirondelle",
    "mouton",
    "vache",
)

INANIM_SEEDS: tuple[str, ...] = (
    "ville",
    "maison",
    "pierre",
    "mur",
    "rue",
    "montagne",
    "mer",
    "océan",
    "forêt",
    "arbre",
    "fleur",
    "ciel",
    "vent",
    "nuage",
    "brume",
    "pluie",
    "nuit",
    "jour",
    "soleil",
    "lune",
    "étoile",
    "temps",
    "silence",
    "ombre",
    "hiver",
    "automne",
    "rivière",
    "fleuve",
    "horloge",
    "navire",
)

HUMAN_VERB_SEEDS: tuple[str, ...] = (
    "dormir",
    "endormir",
    "rêver",
    "pleurer",
    "rire",
    "sourire",
    "parler",
    "murmurer",
    "chuchoter",
    "chanter",
    "crier",
    "gémir",
    "soupirer",
    "penser",
    "souvenir",
    "oublier",
    "aimer",
    "haïr",
    "espérer",
    "craindre",
    "veiller",
    "écouter",
    "regarder",
    "observer",
    "marcher",
    "danser",
    "embrasser",
    "attendre",
    "mentir",
    "pardonner",
    "souffrir",
)

PHYS_VERB_SEEDS: tuple[str, ...] = (
    "tomber",
    "couler",
    "briller",
    "luire",
    "exister",
    "être",
    "avoir",
    "devenir",
    "rester",
    "passer",
    "durer",
    "contenir",
    "former",
    "apparaître",
    "disparaître",
    "changer",
    "augmenter",
    "diminuer",
    "flotter",
    "glisser",
    "tourner",
    "monter",
    "descendre",
    "ouvrir",
    "fermer",
)

HUMAN_ADJ_SEEDS: tuple[str, ...] = (
    "triste",
    "joyeux",
    "heureux",
    "jaloux",
    "cruel",
    "tendre",
    "aveugle",
    "muet",
    "sourd",
    "amoureux",
    "pensif",
    "rêveur",
    "furieux",
    "colérique",
    "orgueilleux",
    "fidèle",
    "solitaire",
    "inquiet",
    "mélancolique",
    "souffrant",
    "endormi",
    "éveillé",
    "vivant",
)

PHYS_ADJ_SEEDS: tuple[str, ...] = (
    "grand",
    "petit",
    "long",
    "court",
    "large",
    "étroit",
    "haut",
    "bas",
    "lourd",
    "léger",
    "rouge",
    "bleu",
    "vert",
    "blanc",
    "noir",
    "vieux",
    "neuf",
    "froid",
    "chaud",
    "humide",
    "sec",
    "profond",
    "vaste",
    "sombre",
    "clair",
    "confus",
    "frais",
    "doux",
    "dur",
)

ARTEFACT_SEEDS: tuple[str, ...] = (
    "manteau",
    "robe",
    "voile",
    "rideau",
    "couronne",
    "miroir",
    "prison",
    "cage",
    "chaîne",
    "pont",
    "navire",
    "berceau",
    "tombeau",
    "linceul",
    "armure",
    "bouclier",
    "trône",
    "palais",
    "temple",
    "cathédrale",
    "flèche",
    "épée",
    "poignard",
    "fardeau",
    "collier",
    "tapis",
    "drap",
    "masque",
    "vitrail",
)

NATURE_ABS_SEEDS: tuple[str, ...] = (
    "brume",
    "brouillard",
    "nuit",
    "ombre",
    "lumière",
    "silence",
    "douleur",
    "tristesse",
    "joie",
    "rêve",
    "oubli",
    "temps",
    "vent",
    "pluie",
    "neige",
    "flamme",
    "cendre",
    "solitude",
    "mélancolie",
    "espoir",
    "angoisse",
    "peur",
    "amour",
    "haine",
    "mort",
    "vie",
    "éternité",
    "souvenir",
    "larme",
    "symbole",
)

MATERIAL_SEEDS: tuple[str, ...] = (
    "bois",
    "pierre",
    "fer",
    "or",
    "argent",
    "marbre",
    "verre",
    "laine",
    "soie",
    "coton",
    "cuir",
    "métal",
    "bronze",
    "acier",
    "terre",
    "brique",
    "papier",
    "eau",
    "vin",
    "lait",
    "sable",
    "neige",
)

HUMAN_BODY_PARTS: frozenset[str] = frozenset(
    {
        "épaule",
        "visage",
        "front",
        "bouche",
        "lèvre",
        "main",
        "bras",
        "cœur",
        "coeur",
        "souffle",
        "voix",
        "regard",
        "œil",
        "oeil",
        "pied",
        "genou",
        "doigt",
        "âme",
    }
)


@lru_cache(maxsize=1)
def _load_embedding_space() -> tuple[np.ndarray, dict[str, int]]:
    """Charge et normalise L2 la matrice d'embeddings pré-entraînés de Stanza."""
    pretrain = get_stanza_pretrain()
    emb = pretrain.emb.detach().cpu().numpy().astype(np.float32)
    norms = np.linalg.norm(emb, axis=1, keepdims=True)
    norms[norms == 0] = 1.0
    emb_norm = emb / norms
    word_to_id: dict[str, int] = pretrain.vocab._unit2id
    return emb_norm, word_to_id


def _word_vector(word: str) -> np.ndarray | None:
    emb_norm, word_to_id = _load_embedding_space()
    idx = word_to_id.get(word.lower())
    if idx is None:
        return None
    return emb_norm[idx]


def _build_centroid(words: tuple[str, ...]) -> np.ndarray:
    vecs = [v for w in words if (v := _word_vector(w)) is not None]
    centroid = np.mean(vecs, axis=0)
    norm = float(np.linalg.norm(centroid))
    if norm > 0:
        centroid = centroid / norm
    return centroid


@lru_cache(maxsize=1)
def _get_polar_centroids() -> dict[str, tuple[np.ndarray, np.ndarray]]:
    return {
        name: (_build_centroid(pos_words), _build_centroid(neg_words))
        for name, (pos_words, neg_words) in POLAR_AXES.items()
    }


@lru_cache(maxsize=1)
def _get_animacy_centroids() -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    return (
        _build_centroid(HUMAN_SEEDS),
        _build_centroid(ANIMAL_SEEDS),
        _build_centroid(INANIM_SEEDS),
    )


@lru_cache(maxsize=1)
def _get_verb_centroids() -> tuple[np.ndarray, np.ndarray]:
    return _build_centroid(HUMAN_VERB_SEEDS), _build_centroid(PHYS_VERB_SEEDS)


@lru_cache(maxsize=1)
def _get_adj_centroids() -> tuple[np.ndarray, np.ndarray]:
    return _build_centroid(HUMAN_ADJ_SEEDS), _build_centroid(PHYS_ADJ_SEEDS)


@lru_cache(maxsize=1)
def _get_metaphor_centroids() -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    return (
        _build_centroid(ARTEFACT_SEEDS),
        _build_centroid(NATURE_ABS_SEEDS),
        _build_centroid(MATERIAL_SEEDS),
    )


def token_vector(tok: Token) -> np.ndarray | None:
    """Retourne le vecteur L2-normalisé d'un token (surface ou lemme)."""
    candidates: list[str] = []
    if tok.pos == GrammaticalCategory.VERB:
        if tok.lemma:
            candidates.append(tok.lemma)
        candidates.append(tok.token)
    else:
        candidates.append(tok.token)
        if tok.lemma and tok.lemma.lower() != tok.token.lower():
            candidates.append(tok.lemma)

    for word in candidates:
        vec = _word_vector(word)
        if vec is not None:
            return vec
    return None


def check_polar_opposition(
    tok_a: Token,
    tok_b: Token,
    *,
    min_strength: float = 0.12,
    min_relevance: float = 0.62,
) -> tuple[str, float] | None:
    """Vérifie si deux tokens s'opposent nettement sur un même axe polaire.

    Retourne ``(nom_axe, force)`` ou ``None``.
    """
    vec_a = token_vector(tok_a)
    vec_b = token_vector(tok_b)
    if vec_a is None or vec_b is None:
        return None

    best: tuple[str, float] | None = None
    for axis_name, (pos_c, neg_c) in _get_polar_centroids().items():
        sp_a, sn_a = float(vec_a @ pos_c), float(vec_a @ neg_c)
        sp_b, sn_b = float(vec_b @ pos_c), float(vec_b @ neg_c)
        margin_a = sp_a - sn_a
        margin_b = sp_b - sn_b

        if margin_a * margin_b >= 0:
            continue

        strength = min(abs(margin_a), abs(margin_b))
        relevance = min(max(sp_a, sn_a), max(sp_b, sn_b))
        if strength >= min_strength and relevance >= min_relevance:
            if best is None or strength > best[1]:
                best = (axis_name, round(strength, 3))

    return best


def is_inanimate_noun(tok: Token) -> bool:
    """Indique si un nom relève nettement de l'inanimé (ni humain ni animal)."""
    if tok.pos != GrammaticalCategory.NOUN:
        return False
    vec = token_vector(tok)
    if vec is None:
        return False
    human_c, animal_c, inanim_c = _get_animacy_centroids()
    sim_human = float(vec @ human_c)
    sim_animal = float(vec @ animal_c)
    sim_inanim = float(vec @ inanim_c)
    return sim_inanim >= 0.50 and (sim_inanim - max(sim_human, sim_animal)) >= 0.08


def is_human_action_verb(tok: Token) -> bool:
    """Indique si un verbe évoque typiquement une action humaine/consciente."""
    if tok.pos != GrammaticalCategory.VERB:
        return False
    vec = token_vector(tok)
    if vec is None:
        return False
    human_vc, phys_vc = _get_verb_centroids()
    sim_human = float(vec @ human_vc)
    sim_phys = float(vec @ phys_vc)
    return sim_human >= 0.55 and (sim_human - sim_phys) >= 0.08


def is_human_trait_adj(tok: Token) -> bool:
    """Indique si un adjectif qualifie typiquement un état ou caractère humain."""
    if tok.pos != GrammaticalCategory.ADJ:
        return False
    vec = token_vector(tok)
    if vec is None:
        return False
    human_ac, phys_ac = _get_adj_centroids()
    sim_human = float(vec @ human_ac)
    sim_phys = float(vec @ phys_ac)
    return sim_human >= 0.65 and (sim_human - sim_phys) >= 0.16


def is_metaphoric_n_de_n(head_noun: Token, mod_noun: Token) -> bool:
    """Repère un transfert métaphorique ``N_artefact de N_nature/abstrait``."""
    if (
        head_noun.pos != GrammaticalCategory.NOUN
        or mod_noun.pos != GrammaticalCategory.NOUN
    ):
        return False
    vec_h = token_vector(head_noun)
    vec_m = token_vector(mod_noun)
    if vec_h is None or vec_m is None:
        return False
    art_c, nat_c, mat_c = _get_metaphor_centroids()
    head_art = float(vec_h @ art_c)
    head_nat = float(vec_h @ nat_c)
    mod_nat = float(vec_m @ nat_c)
    mod_mat = float(vec_m @ mat_c)
    return (
        head_art >= 0.58
        and head_art > head_nat
        and mod_nat >= 0.60
        and (mod_nat - mod_mat) >= 0.12
    )
