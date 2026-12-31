import json

import pytest

from norsk_lexicon.workspace.pronunciation_overlay import (
    K_OVERLAY_SHARDS,
    apply_overlay,
    collect_rows,
    load_overlay,
    overlay_root,
    read_source_article,
    write_overlay,
)


def raw_article():
    return {
        "article_id": 7,
        "body": {"definitions": []},
        "lemmas": [
            {
                "lemma": "hund",
                "paradigm_info": [{"inflection": [{"word_form": "hund"}, {"word_form": "hunden"}]}],
            }
        ],
    }


def enriched_article():
    data = raw_article()
    lemma = data["lemmas"][0]
    lemma["pronunciation"] = [{"ipa": "hʉn", "tone": 1}]
    lemma["paradigm_info"][0]["inflection"][0]["pronunciation"] = [{"ipa": "hʉn", "tone": 1}]
    lemma["paradigm_info"][0]["inflection"][1]["pronunciation"] = []
    return data


def test_overlay_root_given_articles_dir_expect_sibling_folder(tmp_path):
    assert overlay_root(tmp_path / "articles") == tmp_path / "pronunciation"


def test_rows_given_enriched_article_expect_every_pronunciation_with_its_form():
    rows = collect_rows(7, enriched_article())
    assert rows == [
        [
            7,
            "/lemmas/0/paradigm_info/0/inflection/0/pronunciation",
            "hund",
            [{"ipa": "hʉn", "tone": 1}],
        ],
        [7, "/lemmas/0/paradigm_info/0/inflection/1/pronunciation", "hunden", []],
        [7, "/lemmas/0/pronunciation", "hund", [{"ipa": "hʉn", "tone": 1}]],
    ]


def test_write_then_apply_given_raw_article_expect_enriched_article(tmp_path):
    articles = tmp_path / "articles"
    write_overlay(articles, {7: collect_rows(7, enriched_article())})
    assert apply_overlay(7, raw_article(), load_overlay(articles)) == enriched_article()


def test_apply_given_changed_word_form_expect_that_row_ignored(tmp_path):
    articles = tmp_path / "articles"
    write_overlay(articles, {7: collect_rows(7, enriched_article())})
    changed = raw_article()
    changed["lemmas"][0]["paradigm_info"][0]["inflection"][1]["word_form"] = "hundar"
    result = apply_overlay(7, changed, load_overlay(articles))
    assert "pronunciation" not in result["lemmas"][0]["paradigm_info"][0]["inflection"][1]
    assert result["lemmas"][0]["paradigm_info"][0]["inflection"][0]["pronunciation"]


def test_apply_given_missing_path_expect_row_ignored(tmp_path):
    articles = tmp_path / "articles"
    write_overlay(articles, {7: collect_rows(7, enriched_article())})
    shorter = raw_article()
    shorter["lemmas"][0]["paradigm_info"][0]["inflection"].pop()
    result = apply_overlay(7, shorter, load_overlay(articles))
    assert len(result["lemmas"][0]["paradigm_info"][0]["inflection"]) == 1


def test_apply_given_input_expect_input_not_mutated(tmp_path):
    articles = tmp_path / "articles"
    write_overlay(articles, {7: collect_rows(7, enriched_article())})
    raw = raw_article()
    apply_overlay(7, raw, load_overlay(articles))
    assert raw == raw_article()


def test_write_given_rows_expect_fixed_sorted_shards_and_replace_per_article(tmp_path):
    articles = tmp_path / "articles"
    write_overlay(articles, {7: collect_rows(7, enriched_article()), 135: [[135, "/p", None, []]]})
    root = overlay_root(articles)
    assert sorted(p.name for p in root.glob("*.jsonl")) == [
        f"{i:02x}.jsonl" for i in range(K_OVERLAY_SHARDS)
    ]
    write_overlay(articles, {7: [[7, "/lemmas/0/pronunciation", "hund", []]]})
    overlay = load_overlay(articles)
    assert overlay[7] == {"/lemmas/0/pronunciation": ("hund", [])}
    assert overlay[135] == {"/p": (None, [])}
    shard = (root / f"{7:02x}.jsonl").read_text().splitlines()
    assert [json.loads(line)[0] for line in shard] == [7, 135]


def test_read_source_article_given_overlay_expect_enriched_and_file_unchanged(tmp_path):
    articles = tmp_path / "articles"
    articles.mkdir()
    path = articles / "7.json"
    path.write_text(json.dumps(raw_article()))
    before = path.read_bytes()
    write_overlay(articles, {7: collect_rows(7, enriched_article())})
    assert read_source_article(path) == enriched_article()
    assert path.read_bytes() == before


def parent_with_inline_child():
    data = enriched_article()
    data["body"]["definitions"] = [
        {
            "type_": "definition",
            "elements": [
                {
                    "type_": "sub_article",
                    "article_id": 70,
                    "lemmas": ["hundevakt"],
                    "article": {
                        "article_id": 70,
                        "lemmas": [{"lemma": "hundevakt", "pronunciation": [{"ipa": "x"}]}],
                        "body": {"definitions": []},
                    },
                }
            ],
        }
    ]
    return data


def strip_pronunciation(value):
    if isinstance(value, dict):
        return {k: strip_pronunciation(v) for k, v in value.items() if k != "pronunciation"}
    if isinstance(value, list):
        return [strip_pronunciation(v) for v in value]
    return value


def test_readers_given_raw_plus_overlay_expect_same_as_enriched_in_place(tmp_path):
    from norsk_lexicon.domain.source.io import iter_exploded
    from norsk_lexicon.domain.source.source import build_source_lookup
    from tests.source_fixtures import declare_publication

    enriched = parent_with_inline_child()
    in_place = tmp_path / "in_place" / "articles"
    in_place.mkdir(parents=True)
    (in_place / "7.json").write_text(json.dumps(enriched))
    declare_publication(in_place)
    overlaid = tmp_path / "overlaid" / "articles"
    overlaid.mkdir(parents=True)
    (overlaid / "7.json").write_text(json.dumps(strip_pronunciation(enriched)))
    declare_publication(overlaid)
    write_overlay(
        overlaid,
        {aid: collect_rows(aid, data) for aid, data in iter_exploded(in_place)},
    )
    assert list(iter_exploded(overlaid)) == list(iter_exploded(in_place))
    assert build_source_lookup(overlaid)(7) == build_source_lookup(in_place)(7)


def test_pronounce_gaps_given_filled_lemma_expect_overlay_written_and_article_unchanged(
    tmp_path, monkeypatch
):
    from norsk_lexicon.application.operations.enrichment import (
        expression_pronunciation,
        pronunciation,
    )
    from tests.source_fixtures import PRODUCTIVE_BODY, declare_publication

    articles = tmp_path / "articles"
    articles.mkdir()
    raw = {
        "article_id": 9,
        "body": PRODUCTIVE_BODY,
        "lemmas": [{"lemma": "god dag", "paradigm_info": []}],
    }
    (articles / "9.json").write_text(json.dumps(raw))
    declare_publication(articles)
    before = (articles / "9.json").read_bytes()
    words = tmp_path / "words"
    words.mkdir()
    monkeypatch.setattr(pronunciation, "load_worker_lexica", lambda *a: None)
    monkeypatch.setattr(
        expression_pronunciation,
        "build_resolver_table",
        lambda *a: {
            token: pronunciation.PronEntry(None, token, 1, "nb_uttale") for token in ("god", "dag")
        },
    )
    expression_pronunciation.run(articles, words, tmp_path, tmp_path)
    assert (articles / "9.json").read_bytes() == before
    assert read_source_article(articles / "9.json")["lemmas"][0]["pronunciation"]


def test_pronounce_gaps_given_failure_midway_expect_finished_batches_kept(tmp_path, monkeypatch):
    from norsk_lexicon.application.operations.enrichment import (
        expression_pronunciation,
        pronunciation,
    )
    from tests.source_fixtures import PRODUCTIVE_BODY, declare_publication

    articles = tmp_path / "articles"
    articles.mkdir()
    for article_id in (1, 2):
        raw = {
            "article_id": article_id,
            "body": PRODUCTIVE_BODY,
            "lemmas": [{"lemma": "god dag", "paradigm_info": []}],
        }
        (articles / f"{article_id}.json").write_text(json.dumps(raw))
    declare_publication(articles)
    (tmp_path / "words").mkdir()
    monkeypatch.setattr(pronunciation, "load_worker_lexica", lambda *a: None)
    monkeypatch.setattr(pronunciation, "K_OVERLAY_BATCH", 1)
    monkeypatch.setattr(
        expression_pronunciation,
        "build_resolver_table",
        lambda *a: {t: pronunciation.PronEntry(None, t, 1, "nb_uttale") for t in ("god", "dag")},
    )
    real_fill = expression_pronunciation.fill_lemmas
    calls = 0

    def fail_second(*args, **kwargs):
        nonlocal calls
        calls += 1
        if calls == 2:
            raise KeyboardInterrupt
        return real_fill(*args, **kwargs)

    monkeypatch.setattr(expression_pronunciation, "fill_lemmas", fail_second)
    with pytest.raises(KeyboardInterrupt):
        expression_pronunciation.run(articles, tmp_path / "words", tmp_path, tmp_path)
    assert read_source_article(articles / "1.json")["lemmas"][0]["pronunciation"]


def test_source_lookup_given_pickled_for_worker_expect_overlay_left_out_and_still_applied(
    tmp_path,
):
    import pickle

    from norsk_lexicon.domain.source.io import iter_exploded
    from norsk_lexicon.domain.source.pronunciation_overlay import invalidate
    from norsk_lexicon.domain.source.source import build_source_lookup
    from tests.source_fixtures import declare_publication

    enriched = parent_with_inline_child()
    articles = tmp_path / "articles"
    articles.mkdir()
    (articles / "7.json").write_text(json.dumps(enriched))
    declare_publication(articles)
    rows = {aid: collect_rows(aid, data) for aid, data in iter_exploded(articles)}
    expected = build_source_lookup(articles)(7)
    (articles / "7.json").write_text(json.dumps(strip_pronunciation(enriched)))
    write_overlay(articles, rows)

    payload = pickle.dumps(build_source_lookup(articles))
    invalidate(articles)

    assert "hʉn".encode() not in payload
    assert pickle.loads(payload)(7) == expected


def test_source_lookup_without_overlay_revalidation_is_instance_local_and_picklable(tmp_path):
    import pickle

    from norsk_lexicon.domain.source.source import SourceLookup
    from tests.source_fixtures import declare_publication

    articles = tmp_path / "articles"
    articles.mkdir()
    raw = raw_article()
    (articles / "7.json").write_text(json.dumps(raw))
    declare_publication(articles)

    first = SourceLookup(articles, {}, admitted_ids=frozenset({7}), revalidate_overlay=False)
    cached = first(7)
    cached["lemmas"][0]["lemma"] = "cached"
    assert first(7)["lemmas"][0]["lemma"] == "cached"
    write_overlay(articles, {7: collect_rows(7, enriched_article())})
    assert "pronunciation" not in first(7)["lemmas"][0]
    payload = pickle.dumps(first)
    assert b"cached" not in payload
    assert "hʉn".encode() not in payload

    fresh = SourceLookup(articles, {}, admitted_ids=frozenset({7}), revalidate_overlay=False)
    assert fresh(7)["lemmas"][0]["pronunciation"] == [{"ipa": "hʉn", "tone": 1}]
