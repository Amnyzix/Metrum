from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = PROJECT_ROOT / "data"

DEFAULT_THESAURUS_PATH = DATA_DIR / "thes_fr.dat"
DEFAULT_ANTONYMS_PATH = DATA_DIR / "antonyms_fr.dat"
DEFAULT_WIKTIONARY_ANTONYMS_PATH = DATA_DIR / "antonyms_wikt_fr.dat"
DEFAULT_SEMANTIC_SEEDS_PATH = DATA_DIR / "semantic_seeds_fr.json"
DEFAULT_DEFINITIONS_CACHE_PATH = DATA_DIR / "definitions_cache.sqlite"
