import os

from norsk_lexicon.formats.paths import K_REPO_ROOT, editorial_file

K_DEFAULT_EDITORIAL_WORDS_DIR = K_REPO_ROOT / "data" / "editorial" / "words"
K_DEFAULT_ALIASES_PATH = K_REPO_ROOT / "data" / "editorial" / "aliases.csv"
K_DEFAULT_DEFINITION_ORDER_PATH = editorial_file("definition-order.csv")

K_DEFAULT_ARTICLES_DIR = K_REPO_ROOT / "data" / "articles"
K_DEFAULT_LEMMA_DIR = K_REPO_ROOT / "data" / "export" / "lemma"
K_DEFAULT_AUDIO_DIR = K_REPO_ROOT / "data" / "export" / "audio"
K_DEFAULT_RANKS_CSV = K_REPO_ROOT / "data" / "frequency" / "ranks.csv"
K_REQUEST_TIMEOUT = 60


K_DEFAULT_WORKERS = os.cpu_count() or 1

K_DEFAULT_NETWORK_WORKERS = 8
