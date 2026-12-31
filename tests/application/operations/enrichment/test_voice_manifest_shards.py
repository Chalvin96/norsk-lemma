import json

from norsk_lexicon.application.operations.enrichment.audio import (
    K_MANIFEST_SHARDS,
    load_manifest,
    manifest_path,
    save_manifest,
)


def item(n):
    return {
        "text": f"ord{n}",
        "file": f"{n:04x}.mp3",
        "path": f"audio/lemma/google/v/{n:04x}.mp3",
        "url": f"https://media.example/audio/lemma/google/v/{n:04x}.mp3",
        "article_ids": [n],
        "source_lemma_ids": [],
        "pronunciation_source": "nb_uttale",
        "tone_status": "known",
        "tone": 1,
        "content_sha256": "0" * 64,
        "extra_field": {"kept": True},
    }


def manifest(count):
    return {
        "provider": "google",
        "voice": "v",
        "language_code": "nb-NO",
        "format": "mp3",
        "items": [item(n) for n in range(count)],
    }


def by_path(value):
    return {**value, "items": sorted(value["items"], key=lambda i: i["path"])}


def test_manifest_path_given_voice_expect_sharded_manifest_directory(tmp_path):
    assert manifest_path(tmp_path, "v") == tmp_path / "manifest-google-v"


def test_save_then_load_given_items_expect_same_manifest_without_losing_fields(tmp_path):
    target = manifest_path(tmp_path, "v")
    save_manifest(target, manifest(300))
    assert target.is_dir()
    assert by_path(load_manifest(target)) == by_path(manifest(300))


def test_save_given_items_expect_fixed_sorted_shards_and_identical_bytes_on_rewrite(tmp_path):
    target = manifest_path(tmp_path, "v")
    save_manifest(target, manifest(300))
    shards = sorted(p.name for p in target.glob("*.jsonl"))
    assert shards == [f"{i:02x}.jsonl" for i in range(K_MANIFEST_SHARDS)]
    for shard in target.glob("*.jsonl"):
        paths = [json.loads(line)["path"] for line in shard.read_text().splitlines()]
        assert paths == sorted(paths)
    before = {p.name: p.read_bytes() for p in target.iterdir()}
    reversed_manifest = {**manifest(300), "items": manifest(300)["items"][::-1]}
    save_manifest(target, reversed_manifest)
    assert before == {p.name: p.read_bytes() for p in target.iterdir()}


def test_load_given_nothing_expect_empty(tmp_path):
    assert load_manifest(manifest_path(tmp_path, "v")) == {}


def test_save_given_crash_midway_expect_previous_manifest_kept(tmp_path, monkeypatch):
    from norsk_lexicon.application.operations.enrichment import audio

    target = manifest_path(tmp_path, "v")
    save_manifest(target, manifest(10))
    real = audio.write_text_atomically
    calls = 0

    def crash(path, text):
        nonlocal calls
        calls += 1
        if calls == 5:
            raise KeyboardInterrupt
        return real(path, text)

    monkeypatch.setattr(audio, "write_text_atomically", crash)
    try:
        save_manifest(target, manifest(300))
    except KeyboardInterrupt:
        pass
    assert by_path(load_manifest(target)) == by_path(manifest(10))
    assert sorted(p.name for p in tmp_path.iterdir()) == ["manifest-google-v"]


def test_load_given_crash_between_swap_renames_expect_previous_manifest(tmp_path):
    target = manifest_path(tmp_path, "v")
    save_manifest(target, manifest(10))
    target.rename(target.with_name(f".{target.name}.old"))
    assert by_path(load_manifest(target)) == by_path(manifest(10))


def test_save_then_load_given_unicode_line_separators_expect_round_trip(tmp_path):
    value = manifest(2)
    value["items"][0]["text"] = "a b c\x85d"
    target = manifest_path(tmp_path, "v")
    save_manifest(target, value)
    assert by_path(load_manifest(target)) == by_path(value)
