import json
from argparse import Namespace

import pytest

import norsk_lexicon.application.operations.enrichment.frequency as frequency
import norsk_lexicon.application.operations.export.run as export_command_module
import norsk_lexicon.cli.commands.frequency as frequency_module
from norsk_lexicon.application.operations.export.editorial import load_editorial_words
from norsk_lexicon.domain.english.store import EnglishStore
from norsk_lexicon.workspace.settings import K_DEFAULT_EDITORIAL_WORDS_DIR
from tests.application.operations.export.fixtures import build_with_english as build_lemma
from tests.schema7.assertions import get_examples, get_explanations, get_meanings
from tests.source_fixtures import write_published_source

K_IDS_LOCK = K_DEFAULT_EDITORIAL_WORDS_DIR / "ids.lock"
RANKS_HEADER = "rank,entry_id,lemma,pos\n"


@pytest.fixture
def entry():
    return {
        "editorial_id": 1,
        "lemma": "Kina",
        "pos": "NOUN",
        "primary_translation": "China",
        "word_forms": [
            {"word_form": "Kina", "tags_json": ["prop", "Sing"]},
            {"word_form": "Kinas", "tags_json": ["prop", "Sing", "Gen"]},
        ],
        "definitions": [
            {"text": "land i Øst-Asia", "translation": "China, a country in East Asia"}
        ],
    }


def store_path(tmp_path):
    return tmp_path / "english-store"


def write_source(tmp_path, entry, name="kina.json"):
    source = tmp_path / "editorial-words"
    source.mkdir(exist_ok=True)
    write_published_source(source / name, json.dumps(entry), encoding="utf-8")
    import shutil

    from norsk_lexicon.domain.english.store import import_editorial
    from norsk_lexicon.workspace.english_store import write_store

    store_root = store_path(tmp_path)
    shutil.rmtree(store_root, ignore_errors=True)
    cells = {}
    for path in source.glob("*.json"):
        value = json.loads(path.read_text())
        if isinstance(value.get("editorial_id"), int) and value.get("definitions"):
            try:
                cells.update(import_editorial(value))
            except (KeyError, TypeError):
                pass
    write_store(store_root, cells)
    return source


def export_args(tmp_path, source, **changes):
    aliases = tmp_path / "aliases.csv"
    if not aliases.exists():
        aliases.write_text("alias,target,note\n")

    (tmp_path / "articles").mkdir(exist_ok=True)
    from tests.source_fixtures import declare_publication

    declare_publication(tmp_path / "articles")
    values = dict(
        aliases_path=aliases,
        audio_dir=tmp_path / "audio",
        articles_dir=tmp_path / "articles",
        lemma_dir=tmp_path / "lemma",
        editorial_words_dir=source,
        store=store_path(tmp_path),
        dry_run=False,
        force=False,
        limit=None,
    )
    values.update(changes)
    return Namespace(**values)


def write_kina_rank(tmp_path, entry_id="editorial:1"):
    ranks = tmp_path / "ranks.csv"
    ranks.write_text(RANKS_HEADER + f"1097,{entry_id},Kina,NOUN\n")
    return ranks


@pytest.mark.parametrize(
    "field,value",
    [
        ("lemma", " "),
        ("pos", "BAD"),
        ("primary_translation", ""),
        ("word_forms", []),
        ("definitions", []),
        ("definitions", [{"text": "land"}]),
        ("editorial_id", 0),
        ("editorial_id", -1),
        ("editorial_id", True),
        ("editorial_id", 1.0),
        ("editorial_id", "1"),
        ("article_id", 2000000000),
        ("lemma_id", 2000000000),
        ("unexpected", "typo"),
        ("word_forms", [{"word_form": "Kina", "tags_json": "prop"}]),
    ],
)
def test_export_given_invalid_source_expect_no_writes(tmp_path, entry, field, value):
    entry[field] = value
    source = write_source(tmp_path, entry)
    with pytest.raises(ValueError):
        export_command_module.run_export(export_args(tmp_path, source))
    assert not (tmp_path / "lemma").exists()
    assert not (tmp_path / "editorial").exists()


def test_export_given_missing_editorial_id_expect_rejection(tmp_path, entry):
    del entry["editorial_id"]
    source = write_source(tmp_path, entry)
    with pytest.raises(ValueError, match="editorial_id"):
        export_command_module.run_export(export_args(tmp_path, source))


def test_export_given_duplicate_editorial_id_expect_rejection(tmp_path, entry):
    source = write_source(tmp_path, entry)
    entry["lemma"] = entry["word_forms"][0]["word_form"] = "Kína"
    write_source(tmp_path, entry, "kina-2.json")
    with pytest.raises(ValueError, match="duplicate editorial_id 1"):
        export_command_module.run_export(export_args(tmp_path, source))


def test_export_given_source_expect_editorial_dir_and_no_ordbokene_ids(tmp_path, entry):
    source = write_source(tmp_path, entry)
    args = export_args(tmp_path, source)
    export_command_module.run_export(args)
    assert not (tmp_path / "lemma").exists()
    payload = json.loads((tmp_path / "editorial/1.json").read_text())
    upstream = build_lemma({"lemmas": [{"id": 1, "lemma": "test"}]}, 1)
    assert payload.keys() == upstream.keys()
    assert payload["id"] == {"source": "editorial", "value": 1}
    lemma = payload["lemmas"][0]
    assert lemma.keys() == upstream["lemmas"][0].keys()
    assert lemma["source_lemma_id"] is None
    assert [row["word_form"] for row in lemma["paradigms"][0]["rows"]] == ["Kina", "Kinas"]
    assert all("pronunciation" not in row for row in lemma["paradigms"][0]["rows"])
    assert get_examples(get_meanings(payload)[0]) == []


def test_export_given_lemma_pronunciation_and_audio_ignores_embedded_audio(tmp_path, entry):
    ipa = {"ipa": "ˈçiːnɑ", "source": "nb_uttale", "tone": 1, "tone_status": "known"}
    clip = {
        "type": "tts",
        "provider": "google",
        "voice": "v",
        "language_code": "nb-NO",
        "format": "mp3",
        "file": "a.mp3",
        "path": "audio/lemma/google/v/a.mp3",
        "url": "https://media.example/audio/lemma/google/v/a.mp3",
        "text": "Kina",
        "source": "generated",
        "content_sha256": "0" * 64,
    }
    entry["word_forms"][0]["pronunciation"] = [ipa]
    entry["audio"] = [clip]
    source = write_source(tmp_path, entry)
    export_command_module.run_export(export_args(tmp_path, source))
    lemma = json.loads((tmp_path / "editorial/1.json").read_text())["lemmas"][0]
    assert lemma["pronunciation"] == [ipa]
    assert "audio" not in lemma
    assert all("pronunciation" not in row for row in lemma["paradigms"][0]["rows"])


def test_export_given_renamed_file_expect_same_editorial_export(tmp_path, entry):
    source = write_source(tmp_path, entry, "kina.json")
    export_command_module.run_export(export_args(tmp_path, source))
    before = (tmp_path / "editorial/1.json").read_bytes()
    (source / "kina.json").rename(source / "china-the-country.json")
    export_command_module.run_export(export_args(tmp_path, source))
    assert [path.name for path in (tmp_path / "editorial").iterdir()] == ["1.json"]
    assert (tmp_path / "editorial/1.json").read_bytes() == before


def test_frequency_recomputes_editorial_rank_after_reexport(tmp_path, entry):
    source = write_source(tmp_path, entry)
    args = export_args(tmp_path, source)
    export_command_module.run_export(args)
    ranks = write_kina_rank(tmp_path)
    frequency.run(args.lemma_dir, ranks, editorial_dir=tmp_path / "editorial")
    path = tmp_path / "editorial/1.json"
    ranked = path.read_bytes()
    assert json.loads(ranked)["lemmas"][0]["frequency_rank"] == 1097
    args.force = True
    export_command_module.run_export(args)
    assert "frequency_rank" not in json.loads(path.read_bytes())["lemmas"][0]
    frequency.run(args.lemma_dir, ranks, editorial_dir=tmp_path / "editorial")
    assert path.read_bytes() == ranked


def test_frequency_given_unknown_editorial_selection_expect_rejection(tmp_path, entry):
    source = write_source(tmp_path, entry)
    export_command_module.run_export(export_args(tmp_path, source))
    ranks = write_kina_rank(tmp_path, "editorial:2")
    with pytest.raises(ValueError, match="editorial:2 .* is not exported"):
        frequency.run(tmp_path / "lemma", ranks, editorial_dir=tmp_path / "editorial")


@pytest.mark.parametrize(
    "token", ["editorial:0", "editorial:x", "editorial:", "editorial:1:1", "ours:1"]
)
def test_frequency_given_malformed_editorial_selection_expect_rejection(tmp_path, entry, token):
    source = write_source(tmp_path, entry)
    export_command_module.run_export(export_args(tmp_path, source))
    ranks = write_kina_rank(tmp_path, token)
    with pytest.raises(
        ValueError, match="expected article_id:lemma_id or editorial:<editorial_id>"
    ):
        frequency.run(tmp_path / "lemma", ranks, editorial_dir=tmp_path / "editorial")


def test_frequency_given_editorial_word_in_ordbokene_dir_expect_rejection(tmp_path):
    lemma_dir = tmp_path / "lemma"
    lemma_dir.mkdir()
    write_published_source(
        lemma_dir / "1.json",
        json.dumps(
            {
                "schema_version": 7,
                "id": {"source": "editorial", "value": 1},
                "lemmas": [{"lemma": "Kina"}],
            }
        ),
    )
    ranks = write_kina_rank(tmp_path)
    with pytest.raises(ValueError, match="source"):
        frequency.run(lemma_dir, ranks)


def test_export_given_missing_source_directory_expect_rejection(tmp_path):
    with pytest.raises(FileNotFoundError):
        export_command_module.run_export(export_args(tmp_path, tmp_path / "missing"))


def test_export_given_optional_content_expect_round_trip(tmp_path, entry):
    entry["cross_reference"] = {"article_id": 123, "lemma": "telefon"}
    entry["definitions"][0]["examples"] = [{"no": "i Kina", "en": "in China"}]
    pronunciation = {"ipa": "ˈçiːnɑ", "tone": 1, "source": "editorial"}
    entry["word_forms"][0]["pronunciation"] = [pronunciation]
    source = write_source(tmp_path, entry)
    export_command_module.run_export(export_args(tmp_path, source))
    payload = json.loads((tmp_path / "editorial/1.json").read_text())
    assert payload["cross_reference"] == entry["cross_reference"]
    assert [
        {
            "text": e["text"],
            "translation": e["translation"],
            "examples": [{"no": x["text"], "en": x["translation"]} for x in get_examples(d)],
        }
        for d in get_meanings(payload)
        for e in get_explanations(d)
    ] == entry["definitions"]
    assert payload["lemmas"][0]["pronunciation"] == [pronunciation]


def abbreviation(editorial_id, cross_reference):
    return {
        "editorial_id": editorial_id,
        "lemma": "Kin.",
        "pos": "NOUN",
        "primary_translation": "China",
        "word_forms": [{"word_form": "Kin.", "tags_json": ["ABBR"]}],
        "definitions": [{"text": "forkorting for Kina", "translation": "abbreviation for China"}],
        "cross_reference": cross_reference,
    }


def test_export_given_cross_reference_to_editorial_word_expect_editorial_id(tmp_path, entry):
    source = write_source(tmp_path, entry)
    reference = {"editorial_id": 1, "lemma": "Kina"}
    write_source(tmp_path, abbreviation(2, reference), "kin.json")
    export_command_module.run_export(export_args(tmp_path, source))
    assert json.loads((tmp_path / "editorial/2.json").read_text())["cross_reference"] == reference


@pytest.mark.parametrize(
    "reference,error",
    [
        ({"editorial_id": 9, "lemma": "Kina"}, "no Editorial word 9"),
        ({"editorial_id": 1, "lemma": "Kína"}, "'Kína'"),
        ({"editorial_id": 1, "article_id": 5, "lemma": "Kina"}, None),
        ({"lemma": "Kina"}, None),
    ],
)
def test_export_given_bad_cross_reference_expect_rejection(tmp_path, entry, reference, error):
    source = write_source(tmp_path, entry)
    write_source(tmp_path, abbreviation(2, reference), "kin.json")
    with pytest.raises(ValueError, match=error):
        export_command_module.run_export(export_args(tmp_path, source))
    assert not (tmp_path / "editorial").exists()


def test_tracked_editorial_words_given_repository_source_expect_valid():
    assert load_editorial_words(K_DEFAULT_EDITORIAL_WORDS_DIR, store=EnglishStore({}))


def locked_ids():
    return [int(line.split()[0]) for line in K_IDS_LOCK.read_text().splitlines() if line.strip()]


def test_ids_lock_given_tracked_words_expect_every_locked_id_still_exists():
    word_ids = {
        payload["id"]["value"]
        for payload in load_editorial_words(K_DEFAULT_EDITORIAL_WORDS_DIR, store=EnglishStore({}))
    }
    missing = [editorial_id for editorial_id in locked_ids() if editorial_id not in word_ids]
    assert missing == [], "a locked editorial_id was deleted or renumbered; ids are permanent"


def test_ids_lock_given_tracked_words_expect_every_word_locked_once():
    ids = locked_ids()
    assert len(ids) == len(set(ids))
    word_ids = {
        payload["id"]["value"]
        for payload in load_editorial_words(K_DEFAULT_EDITORIAL_WORDS_DIR, store=EnglishStore({}))
    }
    assert word_ids <= set(ids), "add each new editorial_id to data/editorial/words/ids.lock"


@pytest.mark.parametrize(
    "translation",
    [
        "country in East Asia",
        "China",
        "China,",
        "China, ",
        "Chinese, a country",
        "china, a country",
    ],
)
def test_export_given_place_translation_without_english_name_first_expect_rejection(
    tmp_path, entry, translation
):
    entry["definitions"].append({"text": "stat i Asia", "translation": translation})
    source = write_source(tmp_path, entry)
    with pytest.raises(ValueError, match="English name"):
        export_command_module.run_export(export_args(tmp_path, source))
    assert not (tmp_path / "editorial").exists()


def test_export_given_common_noun_translation_expect_no_place_rule(tmp_path, entry):
    entry["word_forms"] = [{"word_form": "Kina", "tags_json": ["Sing"]}]
    entry["definitions"] = [{"text": "porselen", "translation": "porcelain"}]
    source = write_source(tmp_path, entry)
    export_command_module.run_export(export_args(tmp_path, source))
    payload = json.loads((tmp_path / "editorial/1.json").read_text())
    assert get_explanations(get_meanings(payload)[0])[0]["translation"] == "porcelain"


def test_build_given_large_ordbokene_ids_expect_accepted():
    payload = build_lemma({"lemmas": [{"id": 2000000001, "lemma": "ny"}]}, 2000000000)
    assert payload["id"]["value"] == 2000000000


def test_export_given_dry_run_expect_validation_without_writes(tmp_path, entry):
    source = write_source(tmp_path, entry)
    export_command_module.run_export(export_args(tmp_path, source, dry_run=True))
    assert not (tmp_path / "editorial").exists()
    entry["editorial_id"] = 0
    (source / "kina.json").write_text(json.dumps(entry))
    with pytest.raises(ValueError):
        export_command_module.run_export(export_args(tmp_path, source, dry_run=True))


def test_frequency_command_given_default_dirs_expect_editorial_export_ranked(tmp_path, entry):
    source = write_source(tmp_path, entry)
    export_command_module.run_export(export_args(tmp_path, source))
    ranks = write_kina_rank(tmp_path)
    args = Namespace(
        lemma_dir=tmp_path / "lemma",
        ranks_csv=ranks,
        report=None,
        dry_run=False,
    )
    frequency_module.cmd_frequency(args)
    assert (
        json.loads((tmp_path / "editorial/1.json").read_text())["lemmas"][0]["frequency_rank"]
        == 1097
    )


@pytest.mark.parametrize("dry_run", [False, True])
@pytest.mark.parametrize(
    "collision",
    [
        "same-outputs",
        "source-output",
        "lemma-source",
        "editorial-under-lemma",
        "lemma-under-editorial",
        "source-under-lemma",
        "output-under-source",
        "symlink",
    ],
)
def test_export_given_overlapping_directories_expect_rejection_without_writes(
    tmp_path, entry, dry_run, collision
):
    source = write_source(tmp_path, entry, "1.json")
    lemma, editorial = tmp_path / "lemma", tmp_path / "editorial"
    if collision == "same-outputs":
        editorial = lemma
    elif collision == "source-output":
        editorial = source
    elif collision == "lemma-source":
        lemma = source
    elif collision == "editorial-under-lemma":
        editorial = lemma / "editorial"
    elif collision == "lemma-under-editorial":
        lemma = editorial / "lemma"
    elif collision == "source-under-lemma":
        lemma = source.parent
    elif collision == "output-under-source":
        editorial = source / "export"
    else:
        editorial.symlink_to(lemma, target_is_directory=True)
    lemma.mkdir(parents=True, exist_ok=True)
    if lemma != source:
        (lemma / "1.json").write_text(
            '{"schema_version": 7, "id": {"source": "ordbokene", "value": 1}, "lemmas": []}'
        )
    args = export_args(
        tmp_path, source, lemma_dir=lemma, editorial_export_dir=editorial, dry_run=dry_run
    )
    before = {
        str(path.relative_to(tmp_path)): path.read_bytes()
        for path in tmp_path.rglob("*")
        if path.is_file()
    }
    with pytest.raises(ValueError, match="overlap"):
        export_command_module.run_export(args)
    assert {
        str(path.relative_to(tmp_path)): path.read_bytes()
        for path in tmp_path.rglob("*")
        if path.is_file()
    } == before


def test_export_editorial_audio_survives_a_tone_change(tmp_path, entry):
    entry["word_forms"][0]["pronunciation"] = [
        {"ipa": "kina", "source": "nb_uttale", "tone_status": "known", "tone": 1}
    ]
    source = write_source(tmp_path, entry)
    audio = tmp_path / "audio"
    audio.mkdir()
    manifest = {
        "provider": "google",
        "voice": "nb-NO-Chirp3-HD-Aoede",
        "language_code": "nb-NO",
        "items": [
            {
                "text": "Kina",
                "tone_status": "known",
                "tone": 1,
                "file": "kina.mp3",
                "path": "audio/kina.mp3",
                "url": "https://example.test/kina.mp3",
            }
        ],
    }
    from norsk_lexicon.application.operations.enrichment.audio import save_manifest

    save_manifest(audio / "manifest-google-nb-NO-Chirp3-HD-Aoede", manifest)
    args = export_args(tmp_path, source)
    export_command_module.run_export(args)
    result = json.loads((tmp_path / "editorial/1.json").read_text())["lemmas"][0]
    assert result["audio"]["lemma"][0]["file"] == "kina.mp3"
    entry["word_forms"][0]["pronunciation"][0]["tone"] = 2
    write_source(tmp_path, entry)
    export_command_module.run_export(args)
    result = json.loads((tmp_path / "editorial/1.json").read_text())["lemmas"][0]
    assert result["audio"]["lemma"][0]["file"] == "kina.mp3"
    assert result["audio"]["lemma"][0]["tone_verified"] is False
