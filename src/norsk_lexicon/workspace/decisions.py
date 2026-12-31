"""Project local panel audit records into store cells."""

import json
from dataclasses import dataclass, replace

from norsk_lexicon.domain.english.occurrences import Occurrence
from norsk_lexicon.domain.english.rendering import build_english_segments
from norsk_lexicon.domain.english.store import English
from norsk_lexicon.domain.english.view import hash_freshness
from norsk_lexicon.workspace.english_store import merge_store


def build_cells(record):
    cells = {}
    for id_, row in record["values"].items():
        key = Occurrence(*json.loads(id_))
        fingerprint = hash_freshness(
            row["packet_hash"],
            row["dependencies"],
            row["prompt_version"],
            row["schema_version"],
        )
        value = English(
            row["text"],
            "generated",
            fingerprint,
            tuple(tuple(s) for s in row["spans"]),
            row["headword"],
            row["reason"] if row["text"] is None else None,
        )
        if value.text is not None:
            segments = build_english_segments(value, row["qualifiers"])
            value = replace(
                value,
                segments=tuple(
                    json.dumps(s, ensure_ascii=False, separators=(",", ":")) for s in segments
                ),
            )
        cells[key] = value
    return cells


@dataclass(frozen=True)
class SavedDecisions:
    """The newest attempt per occurrence, and the newest one that produced English."""

    latest: dict[Occurrence, English]
    accepted: dict[Occurrence, English]


def merge_audit_decisions(root, record, *, replay_path=None, ids=None):
    if replay_path is not None:
        restore_cells(root, load_saved_decisions(replay_path.parent, set(record["values"])))
        return
    if ids is not None:
        record = {
            **record,
            "values": {key: value for key, value in record["values"].items() if key in ids},
        }
    cells = build_cells(record)
    if cells:
        merge_store(root, cells)


def restore_cells(root, saved):
    """Merge saved attempts as the live runs did.

    An undecided attempt never erased earlier English, so where the store has none the
    last accepted text returns, with the fingerprint it was accepted under.
    """
    if not saved.latest:
        return

    def fill_missing(store):
        return {
            key: saved.accepted.get(key, value)
            if value.text is None and (key not in store.cells or store.cells[key].text is None)
            else value
            for key, value in saved.latest.items()
        }

    merge_store(root, saved.latest, build_cells=fill_missing)


def load_saved_decisions(directory, ids):
    records = [(json.loads(path.read_text()), path.name) for path in directory.glob("*.json")]
    rows = [
        (row.get("sequence", record["sequence"]), index, id_, record, row)
        for index, (record, _name) in enumerate(
            sorted(records, key=lambda item: (item[0]["sequence"], item[1]))
        )
        for id_, row in record["values"].items()
        if id_ in ids
    ]
    latest, accepted = {}, {}
    for _sequence, _index, id_, record, row in sorted(rows, key=lambda item: item[:3]):
        cells = build_cells({**record, "values": {id_: row}})
        latest.update(cells)
        if row["text"] is not None:
            accepted.update(cells)
    return SavedDecisions(latest, accepted)
