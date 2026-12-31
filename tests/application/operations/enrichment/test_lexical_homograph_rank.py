import pytest

from norsk_lexicon.application.operations.enrichment import pronunciation

HEADER = "wordform,pos,feats,wordform_id,update_info,nofabet,ipa,sampa\n"
ROWS = [
    ("en", "NN", "N1", "'eː.ən"),
    ("en", "PN", "N2", "ən"),
    ("ned", "PM|person|FIR", "N3", "'nɛd"),
    ("ned", "PP", "N4", "'neː"),
    ("hos", "NN", "N5", "'huːs"),
    ("hos", "PP", "N6", "'hʊs"),
    ("sko", "NN", "N7", "'skuː"),
    ("sko", "PM|person|SUR", "N8", "'skoː"),
]


@pytest.fixture
def lexicon(tmp_path):
    path = tmp_path / "lex.csv"
    path.write_text(HEADER + "".join(f"{w},{p},,{i},,,{ipa},\n" for w, p, i, ipa in ROWS))
    indexes = (pronunciation.primary_index, pronunciation.fallback_index)
    for index in indexes:
        index.clear()
    pronunciation.fallback_ranks.clear()
    pronunciation.load_leksika(path)
    yield
    for index in indexes:
        index.clear()


def ipa(word, pos=None):
    return pronunciation.resolve_lexical(word, pos).ipa


def norm(raw):
    return pronunciation.normalize_leksika_ipa(raw)


def test_without_pos_closed_class_rows_rank_before_nouns_and_names(lexicon):
    assert ipa("en") == norm("ən")
    assert ipa("ned") == norm("'neː")
    assert ipa("hos") == norm("'hʊs")


def test_open_class_ranks_before_proper_names_and_file_order_is_kept(lexicon):
    assert ipa("sko") == norm("'skuː")


def test_a_pos_miss_uses_the_same_ranking(lexicon):
    assert ipa("en", "JJ") == norm("ən")


def test_a_matched_pos_is_unchanged(lexicon):
    assert ipa("en", "NN") == norm("'eː.ən")
    assert ipa("hos", "NN") == norm("'huːs")
